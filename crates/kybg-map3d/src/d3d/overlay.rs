use super::{tactical::Tactical, *};
use map3d_core::{Point, TrackBuffer};

pub(super) type Pair = [[f32; 4]; 2];
const STRIDE: usize = size_of::<Pair>();
const MARKER_RADIUS_PX: f32 = 10.;

pub(super) fn pair(points: [Point; 2], kind: f32) -> Pair {
    points.map(|[x, y, z]| [x, y, z, kind])
}

pub(super) struct Stream {
    buffer: ID3D11Buffer,
    input: ID3D11ShaderResourceView,
    capacity: usize,
}

impl Stream {
    fn new(gpu: &Device, capacity: usize) -> Win<Self> {
        let spec = D3D11_BUFFER_DESC {
            ByteWidth: (capacity * STRIDE) as u32,
            BindFlags: D3D11_BIND_SHADER_RESOURCE.0 as u32,
            ..Default::default()
        };
        let mut buffer = None;
        unsafe { gpu.raw.CreateBuffer(&spec, None, Some(&mut buffer))? };
        let buffer = required(buffer)?;
        let layout = (DXGI_FORMAT_R32G32B32A32_FLOAT, (capacity * 2) as u32);
        let input = mesh::view(gpu, &buffer, layout)?;
        Ok(Self {
            buffer,
            input,
            capacity,
        })
    }

    pub(super) fn write(&self, gpu: &Device, update: (usize, &[Pair])) {
        let (first, values) = update;
        if values.is_empty() {
            return;
        }
        assert!(first + values.len() <= self.capacity);
        let range = D3D11_BOX {
            left: (first * STRIDE) as u32,
            right: ((first + values.len()) * STRIDE) as u32,
            bottom: 1,
            back: 1,
            ..Default::default()
        };
        // SAFETY: the destination range is in bytes and exactly matches the pair slice.
        unsafe {
            gpu.ctx
                .UpdateSubresource(&self.buffer, 0, Some(&range), values.as_ptr().cast(), 0, 0)
        };
    }

    fn lines(&self, gpu: &Device, range: (usize, usize)) {
        let (first, count) = range;
        if count == 0 {
            return;
        }
        unsafe {
            gpu.ctx
                .VSSetShaderResources(3, Some(&[Some(self.input.clone())]));
            gpu.ctx.Draw((count * 2) as u32, (first * 2) as u32);
        }
    }

    fn dots(&self, gpu: &Device, range: (usize, usize)) {
        let (first_pair, count) = range;
        if count == 0 {
            return;
        }
        unsafe {
            gpu.ctx
                .VSSetShaderResources(3, Some(&[Some(self.input.clone())]));
            gpu.ctx.Draw((count * 3) as u32, (first_pair * 3) as u32);
        }
    }
}

#[derive(Default)]
pub struct Overlay {
    history: Option<Stream>,
    markers: Option<Stream>,
    tactical: Tactical,
    revision: u64,
    markers_rev: u64,
    track_epoch: u64,
    uploaded: usize,
}

fn capacity(count: usize) -> usize {
    if count == 0 {
        0
    } else {
        count.next_power_of_two()
    }
}

pub(super) fn resize(gpu: &Device, stream: &mut Option<Stream>, count: usize) -> Win<bool> {
    let desired = capacity(count);
    let current = stream.as_ref().map_or(0, |s| s.capacity);
    if desired == current || (desired < current && desired.saturating_mul(4) > current) {
        return Ok(false);
    }
    *stream = (desired > 0)
        .then(|| Stream::new(gpu, desired))
        .transpose()?;
    Ok(true)
}

impl Overlay {
    pub fn bytes(tracks: &TrackBuffer, overlay: &KybgOverlay) -> Api<u64> {
        let n = capacity(tracks.edges().len())
            + capacity(tracks.markers().len())
            + capacity(tactical::pair_count(overlay));
        if n > u32::MAX as usize / STRIDE {
            return Err(KYBG_BUDGET);
        }
        Ok((n * STRIDE) as u64)
    }

    fn update_tracks(&mut self, gpu: &Device, state: &crate::state::State) -> Win<()> {
        let tracks = &state.tracks;
        let epoch_reset = self.track_epoch != state.track_epoch;
        self.track_epoch = state.track_epoch;
        let edges = tracks.edges();
        if resize(gpu, &mut self.history, edges.len())?
            || self.revision != tracks.revision()
            || epoch_reset
            || edges.len() < self.uploaded
        {
            self.uploaded = 0;
            self.revision = tracks.revision();
        }
        if let Some(history) = &self.history
            && self.uploaded < edges.len()
        {
            let delta: Vec<_> = edges[self.uploaded..]
                .iter()
                .map(|e| pair(e.points, f32::from(e.kind)))
                .collect();
            history.write(gpu, (self.uploaded, &delta));
            self.uploaded = edges.len();
        }
        let markers_resized = resize(gpu, &mut self.markers, tracks.markers().len())?;
        if markers_resized || epoch_reset || self.markers_rev != tracks.markers_revision() {
            if let Some(stream) = &self.markers {
                let pairs: Vec<_> = tracks
                    .markers()
                    .iter()
                    .map(|m| pair([m.start, m.position], f32::from(m.kind)))
                    .collect();
                stream.write(gpu, (0, &pairs));
            }
            self.markers_rev = tracks.markers_revision();
        }
        Ok(())
    }

    pub fn draw(&mut self, gpu: &Device, state: &crate::state::State) -> Win<()> {
        let tracks = &state.tracks;
        self.update_tracks(gpu, state)?;
        self.tactical.update(gpu, &state.overlay)?;
        let mut constants = mesh::draw_constants(
            state.camera.as_ref().unwrap(),
            [0.; 3],
            mesh::DrawEnv::default(),
        );
        constants[32..34].copy_from_slice(&state.size.map(|s| MARKER_RADIUS_PX / s as f32));
        gpu.uniform(&constants);
        gpu.vertex_pixel(&gpu.shaders.trail, &gpu.shaders.line);
        unsafe {
            gpu.ctx
                .IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_LINELIST);
        }
        let (first, window) = tracks.edges_window(state.overlay.trail_window_us);
        if let Some(lines) = &self.history {
            lines.lines(gpu, (first, window.len()));
        }
        if let Some(live) = &self.markers {
            live.lines(gpu, (0, tracks.markers().len()));
        }
        if let Some(tactical) = &self.tactical.stream {
            tactical.lines(gpu, (0, self.tactical.count));
        }
        gpu.vertex_pixel(&gpu.shaders.marker, &gpu.shaders.dot);
        unsafe {
            gpu.ctx
                .IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        }
        if let Some(live) = &self.markers {
            live.dots(gpu, (0, tracks.markers().len()));
        }
        if let (Some(tactical), Some(pair_idx)) = (&self.tactical.stream, self.tactical.los_pair) {
            tactical.dots(gpu, (pair_idx, 1));
        }
        Ok(())
    }
}
