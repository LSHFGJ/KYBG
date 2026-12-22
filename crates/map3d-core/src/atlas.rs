use crate::{Basemap, Error, MAX_FILE, Point, Result, Segment, Tile, require};
use serde_json::Value;
use std::{
    collections::BTreeMap,
    fs::File,
    io::Read,
    path::{Component, Path, PathBuf},
};

const SIDE: f32 = 256.;
const SLACK: f32 = 0.002;
const MAX_GRID: i32 = 4096;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Cell(pub i32, pub i32);

impl Cell {
    fn parse(s: &str) -> Result<Self> {
        if s == "scene.ktile" {
            return Ok(Self(0, 0));
        }
        let (x, z) = s
            .strip_suffix(".ktile")
            .and_then(|stem| stem.split_once('_'))
            .ok_or(Error::Format)?;
        let parse = |s: &str| {
            s.parse::<i32>()
                .ok()
                .filter(|v| (0..MAX_GRID).contains(v))
                .ok_or(Error::Format)
        };
        let cell = Self(parse(x)?, parse(z)?);
        require(format!("{}_{}.ktile", cell.0, cell.1) == s)?;
        Ok(cell)
    }
}

pub struct Source {
    root: PathBuf,
    map: String,
    variant: String,
}

impl Source {
    pub fn new(root: &Path, map: &str, variant: &str) -> Self {
        Self {
            root: root.into(),
            map: map.into(),
            variant: variant.into(),
        }
    }

    fn validate(&mut self) -> Result<()> {
        let valid = !self.map.is_empty()
            && self
                .map
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-');
        let variant = matches!(
            self.variant.as_str(),
            "packed" | "exact" | "zstd" | "exact_zstd"
        );
        if !valid || !variant || self.root.components().any(|p| p == Component::ParentDir) {
            return Err(Error::Invalid);
        }
        self.root = self.root.canonicalize().map_err(|_| Error::Io)?;
        Ok(())
    }

    fn read_canonical(&self, canonical: PathBuf) -> Result<Vec<u8>> {
        if !canonical.starts_with(&self.root) {
            return Err(Error::Invalid);
        }
        let file = File::open(canonical).map_err(|_| Error::Io)?;
        let cap = file
            .metadata()
            .map_or(0, |m| m.len().min(MAX_FILE as u64) as usize);
        let mut data = Vec::with_capacity(cap);
        file.take((MAX_FILE + 1) as u64)
            .read_to_end(&mut data)
            .map_err(|_| Error::Io)?;
        require(data.len() <= MAX_FILE)?;
        Ok(data)
    }

    fn read(&self, path: &Path) -> Result<Vec<u8>> {
        let canonical = self.root.join(path).canonicalize().map_err(|_| Error::Io)?;
        self.read_canonical(canonical)
    }

    fn read_optional(&self, path: &Path) -> Result<Option<Vec<u8>>> {
        match self.root.join(path).canonicalize() {
            Ok(canonical) => self.read_canonical(canonical).map(Some),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(_) => Err(Error::Io),
        }
    }
}

fn numbers<const N: usize>(v: &Value) -> Result<[f32; N]> {
    let a = v.as_array().ok_or(Error::Format)?;
    require(a.len() == N)?;
    let mut values = [0.; N];
    for (dst, src) in values.iter_mut().zip(a) {
        *dst = src.as_f64().ok_or(Error::Format)? as f32;
        require(dst.is_finite())?;
    }
    Ok(values)
}

struct Meta {
    name: String,
    origin: Point,
    lo: Point,
    hi: Point,
}

impl Meta {
    fn read(name: &str, row: &Value) -> Result<Self> {
        let b: [f32; 6] = numbers(&row["bounds"])?;
        require((0..3).all(|i| b[i] <= b[i + 3]))?;
        Ok(Self {
            name: name.into(),
            origin: numbers(&row["origin"])?,
            lo: std::array::from_fn(|i| b[i] - SLACK),
            hi: std::array::from_fn(|i| b[i + 3] + SLACK),
        })
    }
}

pub struct Atlas {
    source: Source,
    cells: BTreeMap<Cell, Meta>,
    base: [f32; 2],
    max: Cell,
}

impl Atlas {
    pub fn open(mut source: Source) -> Result<Self> {
        source.validate()?;
        let bytes = source.read(Path::new("packing.json"))?;
        let doc: Value = serde_json::from_slice(&bytes).map_err(|_| Error::Format)?;
        let rows = doc["tiles"].as_array().ok_or(Error::Format)?;
        let prefix = format!("{}/", source.map);
        let mut cells = BTreeMap::new();
        let mut base = None;
        let mut max = Cell(0, 0);
        for row in rows {
            let name = row["name"].as_str().ok_or(Error::Format)?;
            let Some(local) = name.strip_prefix(&prefix) else {
                continue;
            };
            let key = Cell::parse(local)?;
            let meta = Meta::read(name, row)?;
            let grid = [
                meta.origin[0] - SIDE * (0.5 + key.0 as f32),
                meta.origin[2] - SIDE * (0.5 + key.1 as f32),
            ];
            require(*base.get_or_insert(grid) == grid)?;
            require(cells.insert(key, meta).is_none())?;
            max = Cell(max.0.max(key.0), max.1.max(key.1));
        }
        Ok(Self {
            source,
            cells,
            max,
            base: base.ok_or(Error::Missing)?,
        })
    }

    pub fn load(&self, cell: Cell) -> Result<Tile> {
        let meta = self.cells.get(&cell).ok_or(Error::Missing)?;
        let path = Path::new(&self.source.variant).join(&meta.name);
        let tile = Tile::decode(&self.source.read(&path)?)?;
        require(tile.origin() == meta.origin)?;
        Ok(tile)
    }

    pub fn load_overview(&self) -> Result<Option<Tile>> {
        let path = Path::new(&self.source.variant)
            .join(&self.source.map)
            .join("overview.ktile");
        self.source
            .read_optional(&path)?
            .map(|data| Tile::decode(&data))
            .transpose()
    }

    pub fn load_basemap(&self) -> Result<Option<Basemap>> {
        let shared = Path::new("basemaps").join(format!("{}.kbm", self.source.map));
        let scoped = Path::new(&self.source.variant)
            .join(&self.source.map)
            .join("basemap.kbm");
        for path in [shared, scoped] {
            if let Some(bytes) = self.source.read_optional(&path)? {
                return Basemap::decode(&bytes).map(Some);
            }
        }
        Ok(None)
    }

    pub fn sea_level(&self) -> Option<f32> {
        match self.source.map.as_str() {
            "erangel" | "rondo" => Some(-2.2),
            "deston" => Some(-1.06),
            "taego" => Some(-1.0),
            "miramar" => Some(-15.0),
            "paramo" => None,
            _ => Some(0.0),
        }
    }

    fn locate(&self, p: [f32; 2]) -> Cell {
        let grid = |i: usize| ((p[i] - self.base[i]) / SIDE).floor() as i32;
        Cell(grid(0), grid(1))
    }

    pub fn near(&self, p: [f32; 2], width: u32) -> Result<Vec<Cell>> {
        if !matches!(width, 3 | 5 | 7 | 9) || !p.iter().all(|x| x.is_finite()) {
            return Err(Error::Invalid);
        }
        let Cell(x, z) = self.locate(p);
        let mut keys: Vec<_> = self
            .cells
            .keys()
            .copied()
            .filter(|k| x.abs_diff(k.0).max(z.abs_diff(k.1)) <= width / 2)
            .collect();
        keys.sort_by_key(|&k| (x.abs_diff(k.0).pow(2) + z.abs_diff(k.1).pow(2), k));
        Ok(keys)
    }

    fn grid_entry(&self, ray: &Segment, cell: Cell) -> Option<f64> {
        let x = self.base[0] + cell.0 as f32 * SIDE;
        let z = self.base[1] + cell.1 as f32 * SIDE;
        ray.entry([x, f32::MIN, z], [x + SIDE, f32::MAX, z + SIDE])
    }

    // Advance to the next grid boundary. At a corner include both adjacent cells.
    fn coverage(
        &self,
        ray: &Segment,
        ends: [Point; 2],
    ) -> std::result::Result<BTreeMap<Cell, f64>, Cell> {
        let [mut key, end] = ends.map(|p| self.locate([p[0], p[2]]));
        for k in [key, end] {
            if k.0 < 0 || k.1 < 0 || k.0 > self.max.0 || k.1 > self.max.1 {
                return Err(k);
            }
        }
        let mut hits = BTreeMap::new();
        loop {
            if let Some(t) = self.grid_entry(ray, key) {
                hits.insert(key, t);
            }
            if key == end {
                break;
            }
            let x = Cell(key.0 + (end.0 - key.0).signum(), key.1);
            let z = Cell(key.0, key.1 + (end.1 - key.1).signum());
            let entry = |cell| {
                if cell == key {
                    None
                } else {
                    self.grid_entry(ray, cell)
                }
            };
            key = match (entry(x), entry(z)) {
                (Some(tx), Some(tz)) => {
                    hits.insert(x, tx);
                    hits.insert(z, tz);
                    Cell(x.0, z.1)
                }
                (Some(_), None) => x,
                (None, Some(_)) => z,
                (None, None) => Cell(x.0, z.1),
            };
        }
        Ok(hits)
    }

    pub fn candidates(
        &self,
        ray: &Segment,
        ends: [Point; 2],
    ) -> std::result::Result<Vec<(Cell, f64)>, Cell> {
        let mut hits = self.coverage(ray, ends)?;
        for (&key, meta) in &self.cells {
            if let Some(t) = ray.entry(meta.lo, meta.hi) {
                hits.entry(key).and_modify(|v| *v = v.min(t)).or_insert(t);
            }
        }
        let mut sorted: Vec<_> = hits.into_iter().collect();
        sorted.sort_unstable_by(|a, b| a.1.total_cmp(&b.1).then(a.0.cmp(&b.0)));
        Ok(sorted)
    }
}

#[cfg(test)]
mod tests;
