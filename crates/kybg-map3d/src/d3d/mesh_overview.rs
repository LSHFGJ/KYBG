use super::{
    Device, Win,
    mesh::{DrawEnv, Mesh, draw_indexed},
};
use crate::{
    abi::KybgCamera,
    state::{OverviewSpan, batch_visible, overview_runs, overview_spans},
};
use map3d_core::{Cell, Tile};
use std::collections::BTreeMap;

pub(super) struct OverviewMesh {
    mesh: Mesh,
    spans: Vec<OverviewSpan>,
}

impl OverviewMesh {
    pub(super) fn new(gpu: &Device, tile: &Tile) -> Win<Self> {
        Ok(Self {
            mesh: Mesh::new(gpu, tile)?,
            spans: overview_spans(tile),
        })
    }

    pub(super) fn draw(
        &self,
        gpu: &Device,
        scene: (&Tile, &KybgCamera, DrawEnv, &BTreeMap<Cell, u64>),
    ) {
        let (tile, camera, env, active) = scene;
        let mut data = super::mesh::draw_constants(camera, tile.origin(), env);
        let biome = super::palette::biome_for_effects(camera.effects);
        let mut last_role = None;
        self.mesh.bind(gpu);
        for batch in tile.batches() {
            if batch.triangles.is_empty() || !batch_visible(camera, batch.role, batch.floor) {
                continue;
            }
            let runs = overview_runs(&self.spans[batch.spans.clone()], active);
            if runs.is_empty() {
                continue;
            }
            if last_role != Some(batch.role) {
                super::mesh::set_material(&mut data, biome, batch.role);
                gpu.uniform(&data);
                gpu.set_depth_bias(batch.role == 8 || batch.role == 9);
                last_role = Some(batch.role);
            }
            for range in runs {
                draw_indexed(gpu, &range);
            }
        }
        gpu.set_depth_bias(false);
    }
}
