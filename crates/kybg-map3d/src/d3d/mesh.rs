use super::*;
use crate::state::{batch_visible, theme_id};
use map3d_core::{Cell, Point, Tile, World};
use std::collections::BTreeMap;

pub fn draw_constants(camera: &KybgCamera, origin: Point) -> Uniform {
    let mut data = [0.; 44];
    data[..16].copy_from_slice(&camera.projection);
    data[16..28].copy_from_slice(&camera.rotation);
    for i in 0..3 {
        data[28 + i] = (f64::from(origin[i]) - camera.eye_world[i]) as f32;
    }
    data[31] = origin[1];
    let theme = theme_id(camera.effects);
    let biome = palette::biome(theme);
    data[36..39].copy_from_slice(&biome.low);
    data[39] = biome.has_sea;
    data[40..43].copy_from_slice(&biome.high);
    data[43] = theme as f32;
    data
}

pub fn view(
    device: &Device,
    buffer: &ID3D11Buffer,
    layout: (DXGI_FORMAT, u32),
) -> Win<ID3D11ShaderResourceView> {
    let (format, count) = layout;
    let spec = D3D11_SHADER_RESOURCE_VIEW_DESC {
        Format: format,
        ViewDimension: D3D_SRV_DIMENSION_BUFFER,
        Anonymous: D3D11_SHADER_RESOURCE_VIEW_DESC_0 {
            Buffer: D3D11_BUFFER_SRV {
                Anonymous1: D3D11_BUFFER_SRV_0 { FirstElement: 0 },
                Anonymous2: D3D11_BUFFER_SRV_1 { NumElements: count },
            },
        },
    };
    let mut result = None;
    unsafe {
        device
            .raw
            .CreateShaderResourceView(buffer, Some(&spec), Some(&mut result))?
    };
    required(result)
}

fn upload<T>(gpu: &Device, data: &[T], bind: D3D11_BIND_FLAG) -> Win<ID3D11Buffer> {
    let spec = D3D11_BUFFER_DESC {
        ByteWidth: size_of_val(data) as u32,
        Usage: D3D11_USAGE_IMMUTABLE,
        BindFlags: bind.0 as u32,
        ..Default::default()
    };
    let src = D3D11_SUBRESOURCE_DATA {
        pSysMem: data.as_ptr().cast(),
        ..Default::default()
    };
    let mut result = None;
    // SAFETY: all streams are contiguous, initialized scalar arrays bounded by KTL1.
    unsafe { gpu.raw.CreateBuffer(&spec, Some(&src), Some(&mut result))? };
    required(result)
}

fn stream<T>(
    gpu: &Device,
    data: &[T],
    format: DXGI_FORMAT,
) -> Win<Option<ID3D11ShaderResourceView>> {
    let buffer = upload(gpu, data, D3D11_BIND_SHADER_RESOURCE)?;
    view(gpu, &buffer, (format, data.len() as u32)).map(Some)
}

struct Mesh {
    indices: ID3D11Buffer,
    inputs: [Option<ID3D11ShaderResourceView>; 3],
}

impl Mesh {
    fn new(gpu: &Device, tile: &Tile) -> Win<Self> {
        Ok(Self {
            indices: upload(gpu, tile.indices(), D3D11_BIND_INDEX_BUFFER)?,
            inputs: [
                stream(gpu, tile.packed(), DXGI_FORMAT_R16G16B16A16_UINT)?,
                stream(gpu, tile.pages(), DXGI_FORMAT_R32G32B32A32_FLOAT)?,
                stream(gpu, tile.normals(), DXGI_FORMAT_R16_UINT)?,
            ],
        })
    }

    fn draw(&self, gpu: &Device, scene: (&Tile, &KybgCamera)) {
        let (tile, camera) = scene;
        let mut data = draw_constants(camera, tile.origin());
        let biome = palette::biome_for_effects(camera.effects);
        unsafe {
            gpu.ctx
                .IASetIndexBuffer(&self.indices, DXGI_FORMAT_R32_UINT, 0);
            gpu.ctx.VSSetShaderResources(0, Some(&self.inputs));
        }
        for batch in tile.batches() {
            if !batch_visible(camera, batch.role, batch.floor) {
                continue;
            }
            let rgb = if batch.role == 0 {
                biome.slope
            } else {
                biome.roles[batch.role as usize]
            };
            data[32..35].copy_from_slice(&rgb);
            data[35] = f32::from(batch.role);
            gpu.uniform(&data);
            let range = &batch.triangles;
            unsafe {
                gpu.ctx
                    .DrawIndexed(range.len() as u32 * 3, range.start as u32 * 3, 0)
            };
        }
    }
}

#[derive(Default)]
pub struct Meshes {
    map: u64,
    tiles: BTreeMap<(Cell, u64), Mesh>,
}

impl Meshes {
    pub fn bytes(world: Option<&World>) -> u64 {
        let Some(world) = world else { return 0 };
        world
            .revisions()
            .map(|(key, _)| {
                let tile = world.mesh(key).unwrap().mesh();
                (size_of_val(tile.pages())
                    + size_of_val(tile.packed())
                    + size_of_val(tile.normals())
                    + size_of_val(tile.indices())) as u64
            })
            .sum()
    }

    pub fn draw(&mut self, gpu: &Device, frame: &Frame) -> Win<()> {
        let Some(world) = frame.world else {
            return Ok(());
        };
        if self.map != frame.state.map_revision {
            self.tiles.clear();
            self.map = frame.state.map_revision;
        }
        let active: BTreeMap<_, _> = world.revisions().collect();
        self.tiles
            .retain(|(cell, rev), _| active.get(cell) == Some(rev));
        let camera = frame.state.camera.as_ref().unwrap();
        for (cell, rev) in active {
            let tile = world.mesh(cell).unwrap().mesh();
            let mesh = match self.tiles.entry((cell, rev)) {
                std::collections::btree_map::Entry::Occupied(e) => e.into_mut(),
                std::collections::btree_map::Entry::Vacant(e) => e.insert(Mesh::new(gpu, tile)?),
            };
            mesh.draw(gpu, (tile, camera));
        }
        Ok(())
    }
}
