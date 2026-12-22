use super::{mesh_overview::OverviewMesh, *};
use crate::state::{batch_visible, theme_id};
use map3d_core::{Basemap, Cell, Point, Tile, WorldSnapshot};
use std::{
    collections::BTreeMap,
    ops::Range,
    time::{Duration, Instant},
};

const MAX_UPLOADS_PER_FRAME: usize = 4;
const UPLOAD_BUDGET: Duration = Duration::from_millis(5);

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

pub(super) fn set_material(data: &mut Uniform, biome: &palette::Biome, role: u16) {
    let rgb = if role == 0 {
        biome.slope
    } else {
        biome.roles[role as usize]
    };
    data[32..35].copy_from_slice(&rgb);
    data[35] = f32::from(role);
}

pub(super) fn draw_indexed(gpu: &Device, range: &Range<usize>) {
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

pub(super) struct Mesh {
    indices: ID3D11Buffer,
    inputs: [Option<ID3D11ShaderResourceView>; 3],
}

impl Mesh {
    pub(super) fn new(gpu: &Device, tile: &Tile) -> Win<Self> {
        Ok(Self {
            indices: upload(gpu, tile.indices(), D3D11_BIND_INDEX_BUFFER)?,
            inputs: [
                stream(gpu, tile.packed(), DXGI_FORMAT_R16G16B16A16_UINT)?,
                stream(gpu, tile.pages(), DXGI_FORMAT_R32G32B32A32_FLOAT)?,
                stream(gpu, tile.normals(), DXGI_FORMAT_R16_UINT)?,
            ],
        })
    }

    pub(super) fn bind(&self, gpu: &Device) {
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

struct UploadBudget {
    count: usize,
    start: Instant,
}

#[derive(Default)]
pub struct Meshes {
    map: u64,
    tiles: BTreeMap<(Cell, u64), Mesh>,
    overview: Option<OverviewMesh>,
    basemap: Option<basemap::BasemapGpu>,
    pending_uploads: bool,
}

impl Meshes {
    pub fn has_pending_uploads(&self) -> bool {
        self.pending_uploads
    }

    pub fn bytes(world: Option<&WorldSnapshot>) -> u64 {
        let Some(world) = world else { return 0 };
        let tiles: u64 = world
            .revisions()
            .map(|(key, _)| tile_bytes(world.mesh(key).unwrap()))
            .sum();
        let ov = world.overview().map_or(0, tile_bytes);
        let bm = world.basemap().map_or(0, |b| b.data().len() as u64);
        tiles + ov + bm
    }

    fn reset_if_needed(&mut self, revision: u64) {
        if self.map != revision {
            self.tiles.clear();
            self.overview = None;
            self.basemap = None;
            self.pending_uploads = false;
            self.map = revision;
        }
    }

    fn prepare_mesh(
        &mut self,
        gpu: &Device,
        target: (&Tile, (Cell, u64), &mut UploadBudget),
    ) -> Win<Option<&Mesh>> {
        let (tile, key, budget) = target;
        if self.tiles.contains_key(&key) {
            return Ok(self.tiles.get(&key));
        }
        if budget.count >= MAX_UPLOADS_PER_FRAME
            || (budget.count > 0 && budget.start.elapsed() >= UPLOAD_BUDGET)
        {
            return Ok(None);
        }
        budget.count += 1;
        Ok(Some(self.tiles.entry(key).or_insert(Mesh::new(gpu, tile)?)))
    }

    fn draw_tiles(
        &mut self,
        gpu: &Device,
        scene: (&WorldSnapshot, &KybgCamera, DrawEnv),
    ) -> Win<BTreeMap<Cell, u64>> {
        let (world, camera, env) = scene;
        let active: BTreeMap<_, _> = world.revisions().collect();
        self.tiles
            .retain(|(cell, rev), _| active.get(cell) == Some(rev));
        let mut uploaded = BTreeMap::new();
        let mut budget = UploadBudget {
            count: 0,
            start: Instant::now(),
        };
        let mut remaining = 0usize;
        for (&cell, &rev) in &active {
            let tile = world.mesh(cell).unwrap();
            match self.prepare_mesh(gpu, (tile, (cell, rev), &mut budget))? {
                Some(mesh) => {
                    uploaded.insert(cell, rev);
                    mesh.draw(gpu, (tile, camera, env));
                }
                None => remaining += 1,
            }
        }
        self.pending_uploads = remaining > 0;
        Ok(uploaded)
    }

    fn draw_aux(&mut self, gpu: &Device, scene: (&Frame, &WorldSnapshot)) -> Win<bool> {
        let (frame, world) = scene;
        let camera = frame.state.camera.as_ref().unwrap();
        let use_basemap = camera.effects & KYBG_EFFECT_BASEMAP != 0;
        if use_basemap && let Some(bm) = world.basemap() {
            if self.basemap.is_none() {
                self.basemap = Some(basemap::BasemapGpu::new(gpu, bm)?);
            }
            self.basemap.as_ref().unwrap().bind(gpu);
        }
        if self.overview.is_none()
            && let Some(tile) = world.overview()
        {
            self.overview = Some(OverviewMesh::new(gpu, tile)?);
        }
        Ok(use_basemap && world.basemap().is_some())
    }

    pub fn draw(&mut self, gpu: &Device, frame: &Frame) -> Win<()> {
        let Some(world) = frame.world else {
            self.pending_uploads = false;
            return Ok(());
        };
        self.reset_if_needed(frame.state.map_revision);
        let bound = self.draw_aux(gpu, (frame, world))?;
        let camera = frame.state.camera.as_ref().unwrap();
        let env = DrawEnv {
            sea: world.sea_level(),
            basemap: world.basemap().map(Basemap::bounds),
        };
        let uploaded = self.draw_tiles(gpu, (world, camera, env))?;
        if let (Some(tile), Some(mesh)) = (world.overview(), &self.overview) {
            mesh.draw(gpu, (tile, camera, env, &uploaded));
        }
        if bound {
            basemap::BasemapGpu::unbind(gpu);
        }
        Ok(())
    }
}
