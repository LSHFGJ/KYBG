use crate::{
    Basemap, Bvh, Cell, Error, Hit, Point, Query, Result, Segment, Source, Tile, atlas::Atlas,
};
use std::collections::{BTreeMap, BTreeSet};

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
    mesh: Bvh,
    cost: usize,
    last: u64,
    revision: u64,
}

pub struct World {
    atlas: Atlas,
    overview: Option<Tile>,
    basemap: Option<Basemap>,
    tiles: BTreeMap<Cell, Resident>,
    stats: Stats,
    clock: u64,
}

impl World {
    pub fn open(source: Source, budget: usize) -> Result<Self> {
        let atlas = Atlas::open(source)?;
        let overview = atlas.load_overview()?;
        let basemap = atlas.load_basemap()?;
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
        self.overview.as_ref()
    }

    pub fn basemap(&self) -> Option<&Basemap> {
        self.basemap.as_ref()
    }

    pub fn sea_level(&self) -> Option<f32> {
        self.atlas.sea_level()
    }

    pub fn stats(&self) -> Stats {
        self.stats
    }

    pub fn mesh(&self, cell: Cell) -> Option<&Bvh> {
        self.tiles.get(&cell).map(|v| &v.mesh)
    }

    pub fn revisions(&self) -> impl Iterator<Item = (Cell, u64)> + '_ {
        self.tiles.iter().map(|(&k, v)| (k, v.revision))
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
        let locked: usize = pinned.iter().map(|k| self.tiles[k].cost).sum();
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

    fn admit(&mut self, key: Cell, pinned: &BTreeSet<Cell>) -> Result<()> {
        if self.touch(key).is_some() {
            return Ok(());
        }
        if self.stats.budget == 0 {
            return Err(Error::Budget);
        }
        let mesh = Bvh::new(self.atlas.load(key)?);
        let cost = mesh.resident_bytes() + size_of::<Resident>() - size_of::<Bvh>();
        self.reserve(cost, pinned)?;
        self.clock += 1;
        self.tiles.insert(
            key,
            Resident {
                mesh,
                cost,
                last: self.clock,
                revision: self.clock,
            },
        );
        self.stats.loads += 1;
        self.stats.tiles += 1;
        self.stats.bytes += cost;
        self.stats.peak = self.stats.peak.max(self.stats.bytes);
        Ok(())
    }

    pub fn load_tile(&mut self, key: Cell) -> Result<()> {
        self.admit(key, &BTreeSet::new())
    }

    pub fn neighborhood(&mut self, p: [f32; 2], width: u32) -> Result<Window> {
        let cells = self.atlas.near(p, width)?;
        let mut pinned = BTreeSet::new();
        for &cell in &cells {
            match self.admit(cell, &pinned) {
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
