pub(super) use super::mesh_common::{DrawEnv, draw_constants, draw_indexed, set_material};
use super::{mesh_overview::OverviewMesh, *};
use crate::{
    frustum::{Frustum, center_dist_sq, relative_bounds},
    state::batch_visible,
};
use map3d_core::{Basemap, Cell, Tile, WorldSnapshot};
use std::{
    collections::BTreeMap,
    time::{Duration, Instant},
};

const MAX_UPLOADS_PER_FRAME: usize = 4;
const UPLOAD_BUDGET: Duration = Duration::from_millis(5);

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
        let mut last_role = None;
        self.bind(gpu);
        for batch in tile.batches() {
            if batch.triangles.is_empty() || !batch_visible(camera, batch.role, batch.floor) {
                continue;
            }
            if last_role != Some(batch.role) {
                set_material(&mut data, biome, batch.role);
                gpu.uniform(&data);
                gpu.set_depth_bias(batch.role == 8 || batch.role == 9);
                last_role = Some(batch.role);
            }
            draw_indexed(gpu, &batch.triangles);
        }
        gpu.set_depth_bias(false);
    }
}

struct UploadBudget {
    count: usize,
    start: Instant,
}

struct TileDraw<'a> {
    world: &'a WorldSnapshot,
    camera: &'a KybgCamera,
    env: DrawEnv,
    frustum: &'a Frustum,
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

    fn draw_visible(&self, gpu: &Device, pass: (&TileDraw<'_>, &BTreeMap<Cell, u64>)) {
        let (draw, uploaded) = pass;
        let mut order: Vec<(f32, Cell, u64)> = uploaded
            .iter()
            .filter_map(|(&cell, &rev)| {
                let dist = match draw.world.bounds(cell) {
                    Some(bounds) => {
                        let (lo, hi) = relative_bounds(bounds, draw.camera.eye_world);
                        if !draw.frustum.intersects_aabb(lo, hi) {
                            return None;
                        }
                        center_dist_sq(lo, hi)
                    }
                    None => 0.0,
                };
                Some((dist, cell, rev))
            })
            .collect();
        order.sort_unstable_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
        for (_, cell, rev) in order {
            let tile = draw.world.mesh(cell).unwrap();
            self.tiles[&(cell, rev)].draw(gpu, (tile, draw.camera, draw.env));
        }
    }

    fn upload_and_draw(&mut self, gpu: &Device, draw: &TileDraw<'_>) -> Win<BTreeMap<Cell, u64>> {
        let active: BTreeMap<_, _> = draw.world.revisions().collect();
        self.tiles
            .retain(|(cell, rev), _| active.get(cell) == Some(rev));
        let mut uploaded = BTreeMap::new();
        let mut budget = UploadBudget {
            count: 0,
            start: Instant::now(),
        };
        let mut remaining = 0usize;
        for (&cell, &rev) in &active {
            let tile = draw.world.mesh(cell).unwrap();
            if self
                .prepare_mesh(gpu, (tile, (cell, rev), &mut budget))?
                .is_some()
            {
                uploaded.insert(cell, rev);
            } else {
                remaining += 1;
            }
        }
        self.pending_uploads = remaining > 0;
        self.draw_visible(gpu, (draw, &uploaded));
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
        let frustum = Frustum::from_camera(camera);
        let draw = TileDraw {
            world,
            camera,
            env,
            frustum: &frustum,
        };
        let uploaded = self.upload_and_draw(gpu, &draw)?;
        if let (Some(tile), Some(mesh)) = (world.overview(), &self.overview) {
            mesh.draw(gpu, (tile, camera, env, &uploaded));
        }
        if bound {
            basemap::BasemapGpu::unbind(gpu);
        }
        Ok(())
    }
}
