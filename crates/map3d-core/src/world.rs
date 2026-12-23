mod load;
mod snapshot;
pub use load::load_tiles;
use snapshot::{SnapshotTile, TileSlot};
pub use snapshot::{Stats, Window, WorldRay, WorldResult, WorldSnapshot};

use crate::{Basemap, Bvh, Cell, Error, Hit, Query, Result, Segment, Source, Tile, atlas::Atlas};
use std::{
    collections::{BTreeMap, BTreeSet},
    sync::Arc,
};

struct Resident {
    slot: Arc<TileSlot>,
    cost: usize,
    last: u64,
    revision: u64,
    bvh_accounted: bool,
}

pub struct World {
    atlas: Arc<Atlas>,
    overview: Option<Arc<Tile>>,
    basemap: Option<Arc<Basemap>>,
    tiles: BTreeMap<Cell, Resident>,
    stats: Stats,
    clock: u64,
}

impl World {
    pub fn open(source: Source, budget: usize) -> Result<Self> {
        let atlas = Arc::new(Atlas::open(source)?);
        let (overview, basemap) = std::thread::scope(|s| {
            let ov = s.spawn(|| atlas.load_overview());
            let bm = atlas.load_basemap();
            (ov.join().map_err(|_| Error::Io).and_then(|r| r), bm)
        });
        let overview = overview?.map(Arc::new);
        let basemap = basemap?.map(Arc::new);
        Ok(Self {
            atlas,
            overview,
            basemap,
            tiles: BTreeMap::new(),
            stats: Stats {
                budget,
                ..Stats::default()
            },
            clock: 0,
        })
    }

    pub fn overview(&self) -> Option<&Tile> {
        self.overview.as_deref()
    }

    pub fn basemap(&self) -> Option<&Basemap> {
        self.basemap.as_deref()
    }

    pub fn sea_level(&self) -> Option<f32> {
        self.atlas.sea_level()
    }

    pub fn stats(&self) -> Stats {
        self.stats
    }

    pub fn tile(&self, cell: Cell) -> Option<&Tile> {
        self.tiles.get(&cell).map(|v| v.slot.tile())
    }

    pub fn mesh(&self, cell: Cell) -> Option<&Bvh> {
        self.tiles.get(&cell).map(|v| v.slot.bvh())
    }

    pub fn revisions(&self) -> impl Iterator<Item = (Cell, u64)> + '_ {
        self.tiles.iter().map(|(&k, v)| (k, v.revision))
    }

    pub fn snapshot(&self) -> WorldSnapshot {
        let tiles = self
            .tiles
            .iter()
            .map(|(&k, v)| {
                (
                    k,
                    SnapshotTile {
                        slot: Arc::clone(&v.slot),
                        revision: v.revision,
                        bounds: self.atlas.bounds(k),
                    },
                )
            })
            .collect();
        WorldSnapshot {
            sea_level: self.atlas.sea_level(),
            overview: self.overview.clone(),
            basemap: self.basemap.clone(),
            tiles,
        }
    }

    fn touch(&mut self, cell: Cell) -> bool {
        let Some(tile) = self.tiles.get_mut(&cell) else {
            return false;
        };
        self.clock += 1;
        tile.last = self.clock;
        true
    }

    pub fn evict(&mut self, cell: Cell) -> bool {
        let Some(entry) = self.tiles.remove(&cell) else {
            return false;
        };
        self.stats.bytes -= entry.cost;
        self.stats.evictions += 1;
        self.stats.tiles -= 1;
        true
    }

    pub fn clear(&mut self) {
        self.stats.evictions += self.tiles.len();
        self.tiles.clear();
        self.stats.tiles = 0;
        self.stats.bytes = 0;
    }

    fn reserve(&mut self, cost: usize, pinned: &BTreeSet<Cell>) -> Result<()> {
        let locked: usize = pinned
            .iter()
            .filter_map(|k| self.tiles.get(k))
            .map(|r| r.cost)
            .sum();
        if cost > self.stats.budget.saturating_sub(locked) {
            return Err(Error::Budget);
        }
        while self.stats.bytes > self.stats.budget.saturating_sub(cost) {
            let key = self
                .tiles
                .iter()
                .filter(|(k, _)| !pinned.contains(k))
                .min_by_key(|(_, r)| r.last)
                .map(|(&k, _)| k)
                .ok_or(Error::Budget)?;
            self.evict(key);
        }
        Ok(())
    }

    pub fn prepare_load(&mut self, key: Cell) -> Result<Option<Arc<Atlas>>> {
        if self.touch(key) {
            return Ok(None);
        }
        if self.stats.budget == 0 {
            return Err(Error::Budget);
        }
        Ok(Some(Arc::clone(&self.atlas)))
    }

    pub fn plan_neighborhood(
        &mut self,
        p: [f32; 2],
        width: u32,
    ) -> Result<(Arc<Atlas>, Vec<Cell>, Vec<Cell>)> {
        let cells = self.atlas.near(p, width)?;
        let missing = if self.stats.budget == 0 {
            Vec::new()
        } else {
            cells.iter().copied().filter(|&c| !self.touch(c)).collect()
        };
        Ok((Arc::clone(&self.atlas), cells, missing))
    }

    pub fn admit_loaded(
        &mut self,
        entry: (Cell, Arc<Tile>),
        pinned: &BTreeSet<Cell>,
    ) -> Result<()> {
        let (key, tile) = entry;
        if self.touch(key) {
            return Ok(());
        }
        if self.stats.budget == 0 {
            return Err(Error::Budget);
        }
        let cost = tile.heap_bytes()
            + size_of::<TileSlot>()
            + size_of::<Resident>()
            + 2 * size_of::<usize>();
        self.reserve(cost, pinned)?;
        self.clock += 1;
        let entry = Resident {
            slot: Arc::new(TileSlot::new(tile)),
            cost,
            last: self.clock,
            revision: self.clock,
            bvh_accounted: false,
        };
        self.tiles.insert(key, entry);
        self.stats.loads += 1;
        self.stats.tiles += 1;
        self.stats.bytes += cost;
        self.stats.peak = self.stats.peak.max(self.stats.bytes);
        Ok(())
    }

    pub fn admit_neighborhood(
        &mut self,
        cells: &[Cell],
        mut loaded: BTreeMap<Cell, Arc<Tile>>,
    ) -> Result<Window> {
        let mut pinned = BTreeSet::new();
        for &cell in cells {
            if self.touch(cell) {
                pinned.insert(cell);
                continue;
            }
            let Some(tile) = loaded.remove(&cell) else {
                continue;
            };
            match self.admit_loaded((cell, tile), &pinned) {
                Ok(()) => {
                    pinned.insert(cell);
                }
                Err(Error::Budget) => continue,
                Err(e) => return Err(e),
            }
        }
        Ok(Window {
            candidates: cells.len(),
            resident: pinned.len(),
        })
    }

    pub fn load_tile(&mut self, key: Cell) -> Result<()> {
        let Some(atlas) = self.prepare_load(key)? else {
            return Ok(());
        };
        let tile = Arc::new(atlas.load(key)?);
        self.admit_loaded((key, tile), &BTreeSet::new())
    }

    pub fn neighborhood(&mut self, p: [f32; 2], width: u32) -> Result<Window> {
        let (atlas, cells, missing) = self.plan_neighborhood(p, width)?;
        let loaded = load_tiles(&atlas, &missing)?;
        self.admit_neighborhood(&cells, loaded)
    }

    fn cast_cell(&mut self, key: Cell, ray: (&Segment, Query)) -> Option<Hit> {
        self.clock += 1;
        let entry = self.tiles.get_mut(&key).unwrap();
        entry.last = self.clock;
        let bvh = entry.slot.bvh();
        if !entry.bvh_accounted {
            let extra = bvh.tree_bytes();
            entry.bvh_accounted = true;
            entry.cost += extra;
            self.stats.bytes += extra;
            self.stats.peak = self.stats.peak.max(self.stats.bytes);
        }
        bvh.cast(&ray.0.local(bvh.mesh().origin()), ray.1)
    }

    pub fn query_ray_world(&mut self, request: WorldRay) -> WorldResult {
        self.stats.queries += 1;
        let Some(ray) = Segment::eyes(request.from, request.to) else {
            return WorldResult::Invalid;
        };
        let cells = match self.atlas.candidates(&ray, [request.from, request.to]) {
            Ok(cells) => cells,
            Err(cell) => return WorldResult::Missing(cell),
        };
        if let Some(&(key, _)) = cells.iter().find(|(k, _)| !self.tiles.contains_key(k)) {
            return WorldResult::Missing(key);
        }
        let mut best: Option<(Cell, Hit)> = None;
        for (key, entry) in cells {
            if best.is_some_and(|(_, h)| entry as f32 > h.metres) {
                break;
            }
            self.stats.traversals += 1;
            if let Some(hit) = self.cast_cell(key, (&ray, request.query))
                && best.is_none_or(|(k, h)| (hit.metres, key) < (h.metres, k))
            {
                best = Some((key, hit));
            }
        }
        best.map_or(WorldResult::Clear, |(k, h)| WorldResult::Blocked(k, h))
    }
}
