use crate::envelope::{Input, inflate};
use crate::{Error::Format, LineList, Point, Result, bytes, exact::Original, require};
use std::ops::Range;

const PAGE_MM: u16 = 64_000;
const MAX_ELEMENTS: usize = 4_000_000;
const ROLE_COUNT: u16 = 12;

pub struct Batch {
    pub floor: i16,
    pub role: u16,
    pub triangles: Range<usize>,
    pub spans: Range<usize>,
}

pub struct Span {
    pub name: String,
    pub batch: usize,
    pub vertices: Range<usize>,
    pub triangles: Range<usize>,
}

pub struct Tile {
    origin: Point,
    pages: Vec<[f32; 4]>,
    packed: Vec<[u16; 4]>,
    positions: Vec<Point>,
    normals: Vec<u16>,
    indices: Vec<[u32; 3]>,
    pub(crate) owners: Vec<u32>,
    spans: Vec<Span>,
    batches: Vec<Batch>,
    original: Original,
}

struct Counts {
    pages: usize,
    vertices: usize,
    triangles: usize,
    batches: usize,
    spans: usize,
}

impl Counts {
    fn read(input: &mut Input) -> Result<Self> {
        let n = Self {
            pages: input.count()?,
            vertices: input.count()?,
            triangles: input.count()?,
            batches: input.count()?,
            spans: input.count()?,
        };
        require((1..=65536).contains(&n.pages))?;
        require((1..=MAX_ELEMENTS).contains(&n.vertices))?;
        require((1..=MAX_ELEMENTS).contains(&n.triangles))?;
        require((1..=100_000).contains(&n.spans) && (1..=n.spans).contains(&n.batches))?;
        let min = n.pages * 16 + n.vertices * 10 + n.triangles * 12 + n.batches * 8 + n.spans * 11;
        require(min <= input.0.len())?;
        Ok(n)
    }
}

impl Tile {
    pub fn decode(data: &[u8]) -> Result<Self> {
        let raw = inflate(data)?;
        let mut input = Input(&raw);
        let origin = input.point()?;
        let n = Counts::read(&mut input)?;
        let mut tile = Self {
            origin,
            pages: Vec::with_capacity(n.pages),
            positions: Vec::with_capacity(n.vertices),
            packed: Vec::with_capacity(n.vertices),
            normals: Vec::with_capacity(n.vertices),
            indices: Vec::with_capacity(n.triangles),
            owners: Vec::with_capacity(n.triangles),
            spans: Vec::with_capacity(n.spans),
            batches: Vec::with_capacity(n.batches),
            original: Original::default(),
        };
        tile.geometry(&mut input, &n)?;
        for _ in 0..n.batches {
            tile.batch(&mut input, n.spans)?;
        }
        require(tile.spans.len() == n.spans && tile.owners.len() == n.triangles)?;
        require(
            tile.spans
                .last()
                .is_some_and(|s| s.vertices.end == n.vertices),
        )?;
        tile.original.read(&mut input, &mut tile.positions)?;
        Ok(tile)
    }

    fn geometry(&mut self, input: &mut Input, n: &Counts) -> Result<()> {
        for _ in 0..n.pages {
            let p = input.point()?;
            require(p.iter().all(|v| v.abs() <= 4096.) && input.word()? == 0)?;
            self.pages.push([p[0], p[1], p[2], 0.]);
        }
        for _ in 0..n.vertices {
            let q = [
                input.short()?,
                input.short()?,
                input.short()?,
                input.short()?,
            ];
            let page = self.pages.get(q[3] as usize).ok_or(Format)?;
            require(q[..3].iter().all(|&mm| mm < PAGE_MM))?;
            self.packed.push(q);
            self.positions
                .push(std::array::from_fn(|i| page[i] + f32::from(q[i]) / 1000.));
        }
        for _ in 0..n.vertices {
            self.normals.push(input.short()?);
        }
        require(n.vertices.is_multiple_of(2) || input.short()? == 0)?;
        let mut index = 0u32;
        for _ in 0..n.triangles {
            let mut triangle = [0; 3];
            for id in &mut triangle {
                index = index.wrapping_add(input.word()?);
                *id = index;
            }
            self.indices.push(triangle);
        }
        Ok(())
    }

    fn batch(&mut self, input: &mut Input, limit: usize) -> Result<()> {
        let floor = input.short()? as i16;
        let role = input.short()?;
        let count = input.count()?;
        let start = self.spans.len();
        let first = self.owners.len();
        require(role < ROLE_COUNT && (1..=limit - start).contains(&count))?;
        require(
            self.batches
                .last()
                .is_none_or(|b| (b.floor, b.role) < (floor, role)),
        )?;
        for _ in 0..count {
            self.span(input)?;
        }
        self.batches.push(Batch {
            floor,
            role,
            spans: start..self.spans.len(),
            triangles: first..self.owners.len(),
        });
        Ok(())
    }

    fn span(&mut self, input: &mut Input) -> Result<()> {
        let v = self.spans.last().map_or(0, |s| s.vertices.end);
        let t = self.owners.len();
        let vertices = v..v.checked_add(input.count()?).ok_or(Format)?;
        let triangles = t..t.checked_add(input.count()?).ok_or(Format)?;
        let len = input.short()? as usize;
        require(len > 0 && !vertices.is_empty() && vertices.end <= self.positions.len())?;
        let ids = self.indices.get(triangles.clone()).ok_or(Format)?;
        require(
            !ids.is_empty()
                && ids
                    .iter()
                    .flatten()
                    .all(|&id| vertices.contains(&(id as usize))),
        )?;
        let name = std::str::from_utf8(input.take(len)?)
            .map_err(|_| Format)?
            .to_owned();
        self.owners.resize(triangles.end, self.spans.len() as u32);
        self.spans.push(Span {
            name,
            batch: self.batches.len(),
            vertices,
            triangles,
        });
        Ok(())
    }

    pub(crate) fn heap_bytes(&self) -> usize {
        bytes(&self.pages)
            + bytes(&self.packed)
            + bytes(&self.positions)
            + bytes(&self.normals)
            + bytes(&self.indices)
            + bytes(&self.owners)
            + bytes(&self.spans)
            + bytes(&self.batches)
            + self.original.heap_bytes()
            + self.spans.iter().map(|s| s.name.capacity()).sum::<usize>()
    }

    pub(crate) fn batch_of(&self, id: u32) -> &Batch {
        &self.batches[self.spans[self.owners[id as usize] as usize].batch]
    }

    pub(crate) fn triangle(&self, id: u32) -> [Point; 3] {
        self.indices[id as usize].map(|i| self.positions[i as usize])
    }

    pub fn origin(&self) -> Point {
        self.origin
    }

    pub fn positions(&self) -> &[Point] {
        &self.positions
    }

    pub fn pages(&self) -> &[[f32; 4]] {
        &self.pages
    }

    pub fn packed(&self) -> &[[u16; 4]] {
        &self.packed
    }

    pub fn normals(&self) -> &[u16] {
        &self.normals
    }

    pub fn indices(&self) -> &[[u32; 3]] {
        &self.indices
    }

    pub fn batches(&self) -> &[Batch] {
        &self.batches
    }

    pub fn spans(&self) -> &[Span] {
        &self.spans
    }

    pub fn lines(&self) -> &[LineList] {
        &self.original.lines
    }

    pub fn source_position(&self, id: usize) -> Option<Point> {
        self.original.position(id, *self.positions.get(id)?)
    }

    pub fn normal(&self, id: usize) -> Option<Point> {
        let [x, y] = self
            .normals
            .get(id)?
            .to_le_bytes()
            .map(|v| f32::from(v) / 127.5 - 1.);
        let z = 1. - x.abs() - y.abs();
        let n = if z < 0. {
            [(1. - y.abs()).copysign(x), (1. - x.abs()).copysign(y), z]
        } else {
            [x, y, z]
        };
        let length = n.iter().map(|v| v * v).sum::<f32>().sqrt();
        Some(n.map(|v| v / length))
    }
}
