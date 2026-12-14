use super::*;
use map3d_core::{Point, TrackBuffer};
use std::f32::consts::TAU;

type Pair = [[f32; 4]; 2];
const STRIDE: usize = size_of::<Pair>();
const BLUE_RING_HEIGHTS: [f32; 3] = [-10., 2., 22.];
const SAFE_RING_HEIGHTS: [f32; 2] = [1.5, 8.];
const RING_SEGS: usize = 96;
const BLUE_RIB_COUNT: usize = 24;
const BLUE_RIB_BOTTOM: f32 = -25.;
const BLUE_RIB_TOP: f32 = 42.;
const KIND_BLUE_ZONE: f32 = 3.;
const KIND_SAFE_ZONE: f32 = 4.;
const KIND_LOS_CLEAR: f32 = 5.;
const KIND_LOS_BLOCKED: f32 = 6.;
const MARKER_RADIUS_PX: f32 = 10.;
const LOS_MASK: u32 = KYBG_OVERLAY_LOS_CLEAR | KYBG_OVERLAY_LOS_BLOCKED;

fn pair(points: [Point; 2], kind: f32) -> Pair {
    points.map(|[x, y, z]| [x, y, z, kind])
}

struct Stream {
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

    fn write(&self, gpu: &Device, update: (usize, &[Pair])) {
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
    tactical: Option<Stream>,
    revision: u64,
    uploaded: usize,
    last_overlay: Option<KybgOverlay>,
    tactical_count: usize,
    los_pair: Option<usize>,
}

fn capacity(count: usize) -> usize {
    if count == 0 {
        0
    } else {
        count.next_power_of_two()
    }
}

fn resize(gpu: &Device, stream: &mut Option<Stream>, count: usize) -> Win<bool> {
    let desired = capacity(count);
    if desired == stream.as_ref().map_or(0, |s| s.capacity) {
        return Ok(false);
    }
    *stream = if desired > 0 {
        Some(Stream::new(gpu, desired)?)
    } else {
        None
    };
    Ok(true)
}

fn tactical_pair_count(overlay: &KybgOverlay) -> usize {
    let mut count = 0;
    if overlay.flags & KYBG_OVERLAY_BLUE_ZONE != 0 {
        count += BLUE_RING_HEIGHTS.len() * RING_SEGS + BLUE_RIB_COUNT;
    }
    if overlay.flags & KYBG_OVERLAY_SAFE_ZONE != 0 {
        count += SAFE_RING_HEIGHTS.len() * RING_SEGS;
    }
    if overlay.flags & LOS_MASK != 0 {
        count += 1;
    }
    count
}

fn push_ring(out: &mut Vec<Pair>, zone: [f32; 4], style: (f32, f32)) {
    let [cx, cy, cz, radius] = zone;
    let (y_offset, kind) = style;
    let y = cy + y_offset;
    for i in 0..RING_SEGS {
        let a0 = (i as f32) * TAU / (RING_SEGS as f32);
        let a1 = ((i + 1) as f32) * TAU / (RING_SEGS as f32);
        let p0 = [cx + radius * a0.cos(), y, cz + radius * a0.sin()];
        let p1 = [cx + radius * a1.cos(), y, cz + radius * a1.sin()];
        out.push(pair([p0, p1], kind));
    }
}

fn push_ribs(out: &mut Vec<Pair>, zone: [f32; 4]) {
    let [cx, cy, cz, radius] = zone;
    for i in 0..BLUE_RIB_COUNT {
        let angle = (i as f32) * TAU / (BLUE_RIB_COUNT as f32);
        let x = cx + radius * angle.cos();
        let z = cz + radius * angle.sin();
        out.push(pair(
            [[x, cy + BLUE_RIB_BOTTOM, z], [x, cy + BLUE_RIB_TOP, z]],
            KIND_BLUE_ZONE,
        ));
    }
}

fn build_tactical(overlay: &KybgOverlay) -> (Vec<Pair>, Option<usize>) {
    let mut out = Vec::with_capacity(tactical_pair_count(overlay));
    if overlay.flags & KYBG_OVERLAY_BLUE_ZONE != 0 {
        for y in BLUE_RING_HEIGHTS {
            push_ring(&mut out, overlay.blue_zone, (y, KIND_BLUE_ZONE));
        }
        push_ribs(&mut out, overlay.blue_zone);
    }
    if overlay.flags & KYBG_OVERLAY_SAFE_ZONE != 0 {
        for y in SAFE_RING_HEIGHTS {
            push_ring(&mut out, overlay.safe_zone, (y, KIND_SAFE_ZONE));
        }
    }
    let los_pair = if overlay.flags & LOS_MASK != 0 {
        let kind = if overlay.flags & KYBG_OVERLAY_LOS_BLOCKED != 0 {
            KIND_LOS_BLOCKED
        } else {
            KIND_LOS_CLEAR
        };
        let index = out.len();
        out.push(pair([overlay.los_start, overlay.los_end], kind));
        Some(index)
    } else {
        None
    };
    (out, los_pair)
}

impl Overlay {
    pub fn bytes(tracks: &TrackBuffer, overlay: &KybgOverlay) -> Api<u64> {
        let n = capacity(tracks.edges().len())
            + capacity(tracks.markers().len())
            + capacity(tactical_pair_count(overlay));
        if n > u32::MAX as usize / STRIDE {
            return Err(KYBG_BUDGET);
        }
        Ok((n * STRIDE) as u64)
    }

    fn update_tracks(&mut self, gpu: &Device, tracks: &TrackBuffer) -> Win<()> {
        let edges = tracks.edges();
        if resize(gpu, &mut self.history, edges.len())? || self.revision != tracks.revision() {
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
        resize(gpu, &mut self.markers, tracks.markers().len())?;
        if let Some(stream) = &self.markers {
            let pairs: Vec<_> = tracks
                .markers()
                .iter()
                .map(|m| pair([m.start, m.position], f32::from(m.kind)))
                .collect();
            stream.write(gpu, (0, &pairs));
        }
        Ok(())
    }

    fn update_tactical(
        &mut self,
        gpu: &Device,
        overlay: &KybgOverlay,
    ) -> Win<(usize, Option<usize>)> {
        if self.last_overlay == Some(*overlay) {
            return Ok((self.tactical_count, self.los_pair));
        }
        let (pairs, los_pair) = build_tactical(overlay);
        resize(gpu, &mut self.tactical, pairs.len())?;
        if let Some(stream) = &self.tactical {
            stream.write(gpu, (0, &pairs));
        }
        self.last_overlay = Some(*overlay);
        self.tactical_count = pairs.len();
        self.los_pair = los_pair;
        Ok((pairs.len(), los_pair))
    }

    pub fn draw(&mut self, gpu: &Device, state: &crate::state::State) -> Win<()> {
        let tracks = &state.tracks;
        self.update_tracks(gpu, tracks)?;
        let (tactical_count, los_pair) = self.update_tactical(gpu, &state.overlay)?;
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
        if let Some(tactical) = &self.tactical {
            tactical.lines(gpu, (0, tactical_count));
        }
        gpu.vertex_pixel(&gpu.shaders.marker, &gpu.shaders.dot);
        unsafe {
            gpu.ctx
                .IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        }
        if let Some(live) = &self.markers {
            live.dots(gpu, (0, tracks.markers().len()));
        }
        if let (Some(tactical), Some(pair_idx)) = (&self.tactical, los_pair) {
            tactical.dots(gpu, (pair_idx, 1));
        }
        Ok(())
    }
}
