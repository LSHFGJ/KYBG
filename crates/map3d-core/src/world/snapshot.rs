use crate::{Basemap, Bvh, Cell, Tile};
use std::{collections::BTreeMap, sync::Arc};

#[derive(Clone)]
pub struct WorldSnapshot {
    pub(super) sea_level: Option<f32>,
    pub(super) overview: Option<Arc<Tile>>,
    pub(super) basemap: Option<Arc<Basemap>>,
    pub(super) tiles: BTreeMap<Cell, (Arc<Bvh>, u64)>,
}

impl WorldSnapshot {
    pub fn sea_level(&self) -> Option<f32> {
        self.sea_level
    }

    pub fn overview(&self) -> Option<&Tile> {
        self.overview.as_deref()
    }

    pub fn basemap(&self) -> Option<&Basemap> {
        self.basemap.as_deref()
    }

    pub fn mesh(&self, cell: Cell) -> Option<&Bvh> {
        self.tiles.get(&cell).map(|(mesh, _)| mesh.as_ref())
    }

    pub fn revisions(&self) -> impl Iterator<Item = (Cell, u64)> + '_ {
        self.tiles.iter().map(|(&k, &(_, rev))| (k, rev))
    }
}
