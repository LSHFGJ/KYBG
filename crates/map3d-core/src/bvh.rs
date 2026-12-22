mod build;

use crate::{Hit, Point, Query, Segment, Tile, bytes};
use std::sync::Arc;

const DEPTH: usize = 40;
const LEAF: usize = 6;

#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq)]
struct Bounds {
    lo: Point,
    hi: Point,
}

#[repr(C)]
#[derive(Clone, Copy, Debug, PartialEq, Default)]
struct Node {
    bounds: Bounds,
    first: u32,
    count: u16,
    roles: u16,
}

const _: () = assert!(size_of::<Node>() == 32);

pub struct Bvh {
    tile: Arc<Tile>,
    nodes: Vec<Node>,
    order: Vec<u32>,
}

impl Bvh {
    pub fn new(tile: Tile) -> Self {
        Self::from_arc(Arc::new(tile))
    }

    pub fn from_arc(tile: Arc<Tile>) -> Self {
        let mut order: Vec<_> = (0..tile.indices().len() as u32).collect();
        let nodes = build::tree(&tile, &mut order);
        Self { tile, nodes, order }
    }

    pub fn mesh(&self) -> &Tile {
        &self.tile
    }

    pub fn tree_bytes(&self) -> usize {
        bytes(&self.nodes) + bytes(&self.order)
    }

    pub fn resident_bytes(&self) -> usize {
        size_of::<Self>() + self.tile.heap_bytes() + self.tree_bytes()
    }

    pub fn cast(&self, ray: &Segment, query: Query) -> Option<Hit> {
        let mut search = Search {
            nodes: &self.nodes,
            ray,
            query,
            best: None,
        };
        let mut stack = [(0usize, 0f32); DEPTH + 1];
        let mut len = 1;
        while len > 0 {
            len -= 1;
            let (index, t) = stack[len];
            let node = self.nodes[index];
            if node.roles & query.roles == 0 || t > search.limit() {
                continue;
            }
            let start = node.first as usize;
            if node.count != 0 {
                for &id in &self.order[start..start + node.count as usize] {
                    search.test(&self.tile, id);
                }
            } else {
                len += search.children(start, &mut stack[len..]);
            }
        }
        search.best
    }
}

struct Search<'a> {
    nodes: &'a [Node],
    ray: &'a Segment,
    query: Query,
    best: Option<Hit>,
}

impl Search<'_> {
    fn limit(&self) -> f32 {
        self.best.map_or(self.ray.limit as f32, |h| h.metres)
    }

    fn children(&self, start: usize, stack: &mut [(usize, f32)]) -> usize {
        let mut count = 0;
        for index in [start, start + 1] {
            let Node { bounds, roles, .. } = self.nodes[index];
            if roles & self.query.roles == 0 {
                continue;
            }
            if let Some(t) = self.ray.entry(bounds.lo, bounds.hi)
                && t as f32 <= self.limit()
            {
                stack[count] = (index, t as f32);
                count += 1;
            }
        }
        if count == 2 && stack[0].1 <= stack[1].1 {
            stack.swap(0, 1);
        }
        count
    }

    fn test(&mut self, tile: &Tile, id: u32) {
        let batch = tile.batch_of(id);
        if self.query.roles & (1 << batch.role) == 0
            || self.query.floor.is_some_and(|f| f != batch.floor)
        {
            return;
        }
        let Some(metres) = self.ray.intersect(tile.triangle(id)) else {
            return;
        };
        if self
            .best
            .is_some_and(|h| (h.metres, h.triangle) <= (metres, id))
        {
            return;
        }
        self.best = Some(Hit {
            triangle: id,
            metres,
            span: tile.owners[id as usize],
            floor: batch.floor,
            role: batch.role,
        });
    }
}
