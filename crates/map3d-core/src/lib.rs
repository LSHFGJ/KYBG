#![forbid(unsafe_code)]

mod atlas;
mod basemap;
mod bvh;
mod envelope;
mod exact;
mod ray;
mod replay;
mod tile;
mod world;

pub use atlas::{Atlas, Cell, Source};
pub use basemap::Basemap;
pub use bvh::Bvh;
pub use exact::LineList;
pub use ray::{Hit, Query, Segment};
pub use replay::{Edge, Marker, SceneCacheKey, TrackBuffer, TrackPoint};
pub use tile::{Batch, Span, Tile};
pub use world::{Stats, Window, World, WorldRay, WorldResult, WorldSnapshot, load_tiles};

pub type Point = [f32; 3];
pub const SOLIDS: u16 = 0x01ff;
pub const FLOOR_ANY: i16 = i16::MAX;
pub const FLOOR_UNLEVELLED: i16 = i16::MIN;
pub const MAX_FILE: usize = 129 << 20;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Error {
    Invalid,
    Format,
    Missing,
    Budget,
    Io,
}

pub type Result<T> = std::result::Result<T, Error>;

fn require(valid: bool) -> Result<()> {
    valid.then_some(()).ok_or(Error::Format)
}

fn bytes<T>(items: &Vec<T>) -> usize {
    items.capacity() * size_of::<T>()
}
