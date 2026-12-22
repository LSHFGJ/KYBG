use crate::{Basemap, Bvh, Cell, Hit, Point, Query, Tile};
use std::{
    collections::BTreeMap,
    sync::{Arc, OnceLock},
};

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
#[repr(C)]
pub struct Stats {
    pub bytes: usize,
    pub peak: usize,
    pub budget: usize,
    pub tiles: usize,
    pub loads: usize,
    pub evictions: usize,
    pub queries: usize,
    pub traversals: usize,
}

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
#[repr(C)]
pub struct Window {
    pub candidates: usize,
    pub resident: usize,
}

#[derive(Clone, Copy)]
pub struct WorldRay {
    pub from: Point,
    pub to: Point,
    pub query: Query,
}

#[derive(Debug, PartialEq)]
pub enum WorldResult {
    Invalid,
    Missing(Cell),
    Clear,
    Blocked(Cell, Hit),
}

pub(super) struct TileSlot {
    tile: Arc<Tile>,
    bvh: OnceLock<Bvh>,
}

impl TileSlot {
    pub(super) fn new(tile: Arc<Tile>) -> Self {
        Self {
            tile,
            bvh: OnceLock::new(),
        }
    }

    pub(super) fn tile(&self) -> &Tile {
        &self.tile
    }

    pub(super) fn bvh(&self) -> &Bvh {
        self.bvh
            .get_or_init(|| Bvh::from_arc(Arc::clone(&self.tile)))
    }
}

#[derive(Clone)]
pub(super) struct SnapshotTile {
    pub(super) slot: Arc<TileSlot>,
    pub(super) revision: u64,
    pub(super) bounds: Option<[Point; 2]>,
}

#[derive(Clone)]
pub struct WorldSnapshot {
    pub(super) sea_level: Option<f32>,
    pub(super) overview: Option<Arc<Tile>>,
    pub(super) basemap: Option<Arc<Basemap>>,
    pub(super) tiles: BTreeMap<Cell, SnapshotTile>,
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

    pub fn mesh(&self, cell: Cell) -> Option<&Tile> {
        self.tiles.get(&cell).map(|entry| entry.slot.tile())
    }

    pub fn bounds(&self, cell: Cell) -> Option<[Point; 2]> {
        self.tiles.get(&cell).and_then(|entry| entry.bounds)
    }

    pub fn revisions(&self) -> impl Iterator<Item = (Cell, u64)> + '_ {
        self.tiles.iter().map(|(&k, entry)| (k, entry.revision))
    }
}
