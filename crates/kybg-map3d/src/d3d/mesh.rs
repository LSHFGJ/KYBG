use super::*;
use crate::state::{OverviewSpan, batch_visible, overview_runs, overview_spans, theme_id};
use map3d_core::{Basemap, Cell, Point, Tile, WorldSnapshot};
use std::{collections::BTreeMap, ops::Range};

#[derive(Clone, Copy, Default)]
pub struct DrawEnv {
    pub sea: Option<f32>,
    pub basemap: Option<[f32; 4]>,
}

pub fn draw_constants(camera: &KybgCamera, origin: Point, env: DrawEnv) -> Uniform {
    let mut data = [0.; 52];
    data[..16].copy_from_slice(&camera.projection);
    data[16..28].copy_from_slice(&camera.rotation);
    for i in 0..3 {
        data[28 + i] = (f64::from(origin[i]) - camera.eye_world[i]) as f32;
    }
    data[31] = origin[1];
    let theme = theme_id(camera.effects);
    let biome = palette::biome(theme);
    let sea_on = biome.has_sea > 0.5 && env.sea.is_some() && camera.visible_floor >= 0;
    let basemap_on = camera.effects & KYBG_EFFECT_BASEMAP != 0 && env.basemap.is_some();
    data[36..39].copy_from_slice(&biome.low);
    data[39] = if sea_on { 1.0 } else { 0.0 };
    data[40..43].copy_from_slice(&biome.high);
    data[43] = theme as f32;
    data[44] = env.sea.unwrap_or(0.0);
    data[45] = origin[0];
    data[46] = origin[2];
    data[47] = if basemap_on { 1.0 } else { 0.0 };
    if basemap_on && let Some([west, north, east, south]) = env.basemap {
        let w = f64::from(east) - f64::from(west);
        let h = f64::from(south) - f64::from(north);
        if w > 0.0 && h > 0.0 {
            data[48] = ((f64::from(origin[0]) - f64::from(west)) / w) as f32;
            data[49] = ((f64::from(origin[2]) - f64::from(north)) / h) as f32;
            data[50] = (1.0 / w) as f32;
            data[51] = (1.0 / h) as f32;
        }
    }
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

fn set_material(data: &mut Uniform, biome: &palette::Biome, role: u16) {
    let rgb = if role == 0 {
        biome.slope
    } else {
        biome.roles[role as usize]
    };
    data[32..35].copy_from_slice(&rgb);
    data[35] = f32::from(role);
}

fn draw_indexed(gpu: &Device, range: &Range<usize>) {
    if range.is_empty() {
        return;
    }
    unsafe {
        gpu.ctx
            .DrawIndexed(range.len() as u32 * 3, range.start as u32 * 3, 0);
    }
}

fn tile_bytes(tile: &Tile) -> u64 {
    (size_of_val(tile.pages())
        + size_of_val(tile.packed())
        + size_of_val(tile.normals())
        + size_of_val(tile.indices())) as u64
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

    fn bind(&self, gpu: &Device) {
        unsafe {
            gpu.ctx
                .IASetIndexBuffer(&self.indices, DXGI_FORMAT_R32_UINT, 0);
            gpu.ctx.VSSetShaderResources(0, Some(&self.inputs));
        }
    }

    fn draw(&self, gpu: &Device, scene: (&Tile, &KybgCamera, DrawEnv)) {
        let (tile, camera, env) = scene;
        let mut data = draw_constants(camera, tile.origin(), env);
        let biome = palette::biome_for_effects(camera.effects);
        self.bind(gpu);
        for batch in tile.batches() {
            if !batch_visible(camera, batch.role, batch.floor) {
                continue;
            }
            set_material(&mut data, biome, batch.role);
            gpu.uniform(&data);
            draw_indexed(gpu, &batch.triangles);
        }
    }
}

struct OverviewMesh {
    mesh: Mesh,
    spans: Vec<OverviewSpan>,
}

impl OverviewMesh {
    fn new(gpu: &Device, tile: &Tile) -> Win<Self> {
        Ok(Self {
            mesh: Mesh::new(gpu, tile)?,
            spans: overview_spans(tile),
        })
    }

    fn draw(&self, gpu: &Device, scene: (&Tile, &KybgCamera, DrawEnv, &BTreeMap<Cell, u64>)) {
        let (tile, camera, env, active) = scene;
        let mut data = draw_constants(camera, tile.origin(), env);
        let biome = palette::biome_for_effects(camera.effects);
        self.mesh.bind(gpu);
        for batch in tile.batches() {
            if !batch_visible(camera, batch.role, batch.floor) {
                continue;
            }
            let runs = overview_runs(&self.spans[batch.spans.clone()], active);
            if runs.is_empty() {
                continue;
            }
            set_material(&mut data, biome, batch.role);
            gpu.uniform(&data);
            for range in runs {
                draw_indexed(gpu, &range);
            }
        }
    }
}

#[derive(Default)]
pub struct Meshes {
    map: u64,
    tiles: BTreeMap<(Cell, u64), Mesh>,
    overview: Option<OverviewMesh>,
    basemap: Option<basemap::BasemapGpu>,
}

impl Meshes {
    pub fn bytes(world: Option<&WorldSnapshot>) -> u64 {
        let Some(world) = world else { return 0 };
        let tiles: u64 = world
            .revisions()
            .map(|(key, _)| tile_bytes(world.mesh(key).unwrap().mesh()))
            .sum();
        let ov = world.overview().map_or(0, tile_bytes);
        let bm = world.basemap().map_or(0, |b| b.data().len() as u64);
        tiles + ov + bm
    }

    pub fn draw(&mut self, gpu: &Device, frame: &Frame) -> Win<()> {
        let Some(world) = frame.world else {
            return Ok(());
        };
        if self.map != frame.state.map_revision {
            self.tiles.clear();
            self.overview = None;
            self.basemap = None;
            self.map = frame.state.map_revision;
        }
        let active: BTreeMap<_, _> = world.revisions().collect();
        self.tiles
            .retain(|(cell, rev), _| active.get(cell) == Some(rev));
        let camera = frame.state.camera.as_ref().unwrap();
        let env = DrawEnv {
            sea: world.sea_level(),
            basemap: world.basemap().map(Basemap::bounds),
        };
        let use_basemap = camera.effects & KYBG_EFFECT_BASEMAP != 0;
        if use_basemap && let Some(bm) = world.basemap() {
            let gpu_bm = match &self.basemap {
                Some(existing) => existing,
                None => self.basemap.insert(basemap::BasemapGpu::new(gpu, bm)?),
            };
            gpu_bm.bind(gpu);
        }
        for (&cell, &rev) in &active {
            let tile = world.mesh(cell).unwrap().mesh();
            let mesh = match self.tiles.entry((cell, rev)) {
                std::collections::btree_map::Entry::Occupied(e) => e.into_mut(),
                std::collections::btree_map::Entry::Vacant(e) => e.insert(Mesh::new(gpu, tile)?),
            };
            mesh.draw(gpu, (tile, camera, env));
        }
        if let Some(tile) = world.overview() {
            let mesh = match &self.overview {
                Some(existing) => existing,
                None => self.overview.insert(OverviewMesh::new(gpu, tile)?),
            };
            mesh.draw(gpu, (tile, camera, env, &active));
        }
        if use_basemap && world.basemap().is_some() {
            basemap::BasemapGpu::unbind(gpu);
        }
        Ok(())
    }
}
