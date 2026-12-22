mod snapshot;
pub use snapshot::WorldSnapshot;

use crate::{
    Basemap, Bvh, Cell, Error, Hit, Point, Query, Result, Segment, Source, Tile, atlas::Atlas,
};
use std::{
    collections::{BTreeMap, BTreeSet},
    sync::Arc,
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

struct Resident {
    mesh: Arc<Bvh>,
    cost: usize,
    last: u64,
    revision: u64,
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
        let overview = atlas.load_overview()?.map(Arc::new);
        let basemap = atlas.load_basemap()?.map(Arc::new);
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

    pub fn mesh(&self, cell: Cell) -> Option<&Bvh> {
        self.tiles.get(&cell).map(|v| v.mesh.as_ref())
    }

    pub fn revisions(&self) -> impl Iterator<Item = (Cell, u64)> + '_ {
        self.tiles.iter().map(|(&k, v)| (k, v.revision))
    }

    pub fn snapshot(&self) -> WorldSnapshot {
        let tiles = self
            .tiles
            .iter()
            .map(|(&k, v)| (k, (Arc::clone(&v.mesh), v.revision)))
            .collect();
        WorldSnapshot {
            sea_level: self.atlas.sea_level(),
            overview: self.overview.clone(),
            basemap: self.basemap.clone(),
            tiles,
        }
    }

    fn touch(&mut self, cell: Cell) -> Option<&Bvh> {
        let tile = self.tiles.get_mut(&cell)?;
        self.clock += 1;
        tile.last = self.clock;
        Some(&tile.mesh)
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
        if cost > self.stats.budget - locked {
            return Err(Error::Budget);
        }
        while self.stats.bytes > self.stats.budget - cost {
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
        if self.touch(key).is_some() {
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
            cells
                .iter()
                .copied()
                .filter(|&cell| self.touch(cell).is_none())
                .collect()
        };
        Ok((Arc::clone(&self.atlas), cells, missing))
    }

    pub fn admit_loaded(&mut self, entry: (Cell, Arc<Bvh>), pinned: &BTreeSet<Cell>) -> Result<()> {
        let (key, mesh) = entry;
        if self.touch(key).is_some() {
            return Ok(());
        }
        if self.stats.budget == 0 {
            return Err(Error::Budget);
        }
        let cost = mesh.resident_bytes() + size_of::<Resident>() + 2 * size_of::<usize>();
        self.reserve(cost, pinned)?;
        self.clock += 1;
        let entry = Resident {
            mesh,
            cost,
            last: self.clock,
            revision: self.clock,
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
        mut loaded: BTreeMap<Cell, Arc<Bvh>>,
    ) -> Result<Window> {
        let mut pinned = BTreeSet::new();
        for &cell in cells {
            if self.touch(cell).is_some() {
                pinned.insert(cell);
                continue;
            }
            let Some(mesh) = loaded.remove(&cell) else {
                continue;
            };
            match self.admit_loaded((cell, mesh), &pinned) {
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
        let mesh = Arc::new(Bvh::new(atlas.load(key)?));
        self.admit_loaded((key, mesh), &BTreeSet::new())
    }

    pub fn neighborhood(&mut self, p: [f32; 2], width: u32) -> Result<Window> {
        let (atlas, cells, missing) = self.plan_neighborhood(p, width)?;
        let mut loaded = BTreeMap::new();
        for cell in missing {
            loaded.insert(cell, Arc::new(Bvh::new(atlas.load(cell)?)));
        }
        self.admit_neighborhood(&cells, loaded)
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
            let bvh = self.touch(key).unwrap();
            let local = ray.local(bvh.mesh().origin());
            if let Some(hit) = bvh.cast(&local, request.query)
                && best.is_none_or(|(k, h)| (hit.metres, key) < (h.metres, k))
            {
                best = Some((key, hit));
            }
        }
        best.map_or(WorldResult::Clear, |(k, h)| WorldResult::Blocked(k, h))
    }
}
