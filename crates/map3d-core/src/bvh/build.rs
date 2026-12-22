use super::{Bounds, DEPTH, LEAF, Node};
use crate::{Point, Tile};

const BINS: usize = 12;

impl Default for Bounds {
    fn default() -> Self {
        Self {
            lo: [f32::INFINITY; 3],
            hi: [f32::NEG_INFINITY; 3],
        }
    }
}

impl Bounds {
    fn extend(&mut self, p: Point) {
        for (i, v) in p.into_iter().enumerate() {
            self.lo[i] = self.lo[i].min(v);
            self.hi[i] = self.hi[i].max(v);
        }
    }

    fn merge(&mut self, other: Self) {
        self.extend(other.lo);
        self.extend(other.hi);
    }

    fn width(&self, i: usize) -> f32 {
        self.hi[i] - self.lo[i]
    }

    fn area(&self) -> f32 {
        let [a, b, c] = [0, 1, 2].map(|i| self.width(i));
        a * b + b * c + c * a
    }
}

struct Primitive {
    bounds: Bounds,
    center: Point,
    mask: u16,
}

impl Primitive {
    fn new(tile: &Tile, id: u32) -> Self {
        let mut bounds = Bounds::default();
        let points = tile.triangle(id);
        for point in points {
            bounds.extend(point);
        }
        let center = std::array::from_fn(|i| (points[0][i] + points[1][i] + points[2][i]) / 3.);
        Self {
            bounds,
            center,
            mask: 1 << tile.batch_of(id).role,
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Bin {
    bounds: Bounds,
    count: usize,
}

impl Bin {
    fn combine(&mut self, b: Self) {
        if b.count != 0 {
            self.bounds.merge(b.bounds);
            self.count += b.count;
        }
    }

    fn cost(self) -> f32 {
        if self.count == 0 {
            return f32::INFINITY;
        }
        self.bounds.area() * self.count as f32
    }
}

fn boundary(bins: [Bin; BINS]) -> usize {
    let mut right = [0.; BINS];
    let mut suffix = Bin::default();
    for i in (1..BINS).rev() {
        suffix.combine(bins[i]);
        right[i] = suffix.cost();
    }
    let mut prefix = Bin::default();
    let mut best = (f32::INFINITY, 0);
    for i in 1..BINS {
        prefix.combine(bins[i - 1]);
        let cost = prefix.cost() + right[i];
        if cost < best.0 {
            best = (cost, i);
        }
    }
    best.1
}

struct Builder {
    primitives: Vec<Primitive>,
    nodes: Vec<Node>,
    offset: u32,
    depth: usize,
}

impl Builder {
    fn split(&self, ids: &mut [u32], centers: Bounds) -> usize {
        let axis = (0..3)
            .max_by(|&a, &b| centers.width(a).total_cmp(&centers.width(b)))
            .unwrap();
        let value = |id: u32| self.primitives[id as usize].center[axis];
        let remaining = ids.len().div_ceil(LEAF).next_power_of_two().ilog2() as usize;
        if centers.width(axis) > 0. && self.depth + remaining < DEPTH {
            let scale = BINS as f32 / centers.width(axis);
            let bin = |id| (((value(id) - centers.lo[axis]) * scale) as usize).min(BINS - 1);
            let mut bins = [Bin::default(); BINS];
            for &id in ids.iter() {
                let item = &mut bins[bin(id)];
                item.count += 1;
                item.bounds.merge(self.primitives[id as usize].bounds);
            }
            let cut = boundary(bins);
            let mut mid = 0;
            for i in 0..ids.len() {
                if bin(ids[i]) < cut {
                    ids.swap(i, mid);
                    mid += 1;
                }
            }
            if mid > 0 && mid < ids.len() {
                return mid;
            }
        }
        let mid = ids.len() / 2;
        ids.select_nth_unstable_by(mid, |&a, &b| value(a).total_cmp(&value(b)).then(a.cmp(&b)));
        mid
    }

    fn fill(&mut self, index: usize, ids: &mut [u32]) {
        let mut node = Node::default();
        let mut centers = Bounds::default();
        for &id in ids.iter() {
            let item = &self.primitives[id as usize];
            node.bounds.merge(item.bounds);
            node.roles |= item.mask;
            centers.extend(item.center);
        }
        if ids.len() <= LEAF {
            node.first = self.offset;
            node.count = ids.len() as u16;
            self.offset += node.count as u32;
        } else {
            let mid = self.split(ids, centers);
            let first = self.nodes.len();
            node.first = first as u32;
            self.nodes.extend([Node::default(); 2]);
            self.depth += 1;
            self.fill(first, &mut ids[..mid]);
            self.fill(first + 1, &mut ids[mid..]);
            self.depth -= 1;
        }
        self.nodes[index] = node;
    }
}

pub(super) fn tree(tile: &Tile, ids: &mut [u32]) -> Vec<Node> {
    let mut nodes = Vec::with_capacity(ids.len() / LEAF * 2 + 2);
    nodes.push(Node::default());
    let mut builder = Builder {
        primitives: ids.iter().map(|&id| Primitive::new(tile, id)).collect(),
        nodes,
        offset: 0,
        depth: 0,
    };
    builder.fill(0, ids);
    builder.nodes.shrink_to_fit();
    builder.nodes
}
