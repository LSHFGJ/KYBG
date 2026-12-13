use super::*;
use map3d_core::{Point, TrackBuffer};

type Pair = [[f32; 4]; 2];
const STRIDE: usize = size_of::<Pair>();

fn pair(points: [Point; 2]) -> Pair {
    points.map(|[x, y, z]| [x, y, z, 1.])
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

    fn lines(&self, gpu: &Device, count: usize) {
        unsafe {
            gpu.ctx
                .VSSetShaderResources(3, Some(&[Some(self.input.clone())]));
            gpu.ctx.Draw(count as u32 * 2, 0);
        }
    }
}

#[derive(Default)]
pub struct Overlay {
    history: Option<Stream>,
    markers: Option<Stream>,
    revision: u64,
    uploaded: usize,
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

impl Overlay {
    pub fn bytes(tracks: &TrackBuffer) -> Api<u64> {
        let n = capacity(tracks.edges().len()) + capacity(tracks.markers().len());
        if n > u32::MAX as usize / STRIDE {
            return Err(KYBG_BUDGET);
        }
        Ok((n * STRIDE) as u64)
    }

    fn update(&mut self, gpu: &Device, tracks: &TrackBuffer) -> Win<()> {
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
                .map(|e| pair(e.points))
                .collect();
            history.write(gpu, (self.uploaded, &delta));
            self.uploaded = edges.len();
        }
        resize(gpu, &mut self.markers, tracks.markers().len())?;
        if let Some(stream) = &self.markers {
            let pairs: Vec<_> = tracks
                .markers()
                .iter()
                .map(|m| pair([m.start, m.position]))
                .collect();
            stream.write(gpu, (0, &pairs));
        }
        Ok(())
    }

    pub fn draw(&mut self, gpu: &Device, state: &crate::state::State) -> Win<()> {
        let tracks = &state.tracks;
        self.update(gpu, tracks)?;
        let mut constants = mesh::draw_constants(state.camera.as_ref().unwrap(), [0.; 3]);
        constants[32..34].copy_from_slice(&state.size.map(|s| 10. / s as f32));
        gpu.uniform(&constants);
        gpu.vertex_pixel(&gpu.shaders.trail, &gpu.shaders.line);
        unsafe {
            gpu.ctx
                .IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_LINELIST)
        };
        if let Some(lines) = &self.history {
            lines.lines(gpu, tracks.edges().len());
        }
        if let Some(live) = &self.markers {
            live.lines(gpu, tracks.markers().len());
            gpu.vertex_pixel(&gpu.shaders.marker, &gpu.shaders.dot);
            unsafe {
                gpu.ctx
                    .IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
                gpu.ctx.Draw(tracks.markers().len() as u32 * 3, 0);
            }
        }
        Ok(())
    }
}
