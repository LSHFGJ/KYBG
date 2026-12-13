use crate::{Point, SOLIDS};

type Vector = [f64; 3];
const EYE: f64 = 1.4;
const MARGIN: f64 = 0.05;

#[derive(Clone, Copy, Debug)]
pub struct Query {
    pub roles: u16,
    pub floor: Option<i16>,
}

impl Default for Query {
    fn default() -> Self {
        Self {
            roles: SOLIDS,
            floor: None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Hit {
    pub metres: f32,
    pub triangle: u32,
    pub span: u32,
    pub role: u16,
    pub floor: i16,
}

#[derive(Clone, Copy, Debug)]
pub struct Segment {
    start: Vector,
    dir: Vector,
    pub(crate) limit: f64,
}

fn sub(a: Vector, b: Vector) -> Vector {
    std::array::from_fn(|i| a[i] - b[i])
}

fn cross(a: Vector, b: Vector) -> Vector {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

fn dot(a: Vector, b: Vector) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

impl Segment {
    pub fn eyes(from: Point, to: Point) -> Option<Self> {
        let mut start = from.map(f64::from);
        let delta = sub(to.map(f64::from), start);
        let length = dot(delta, delta).sqrt();
        if !(length as f32).is_finite() || length as f32 <= (2. * MARGIN) as f32 {
            return None;
        }
        start[1] += EYE;
        Some(Self {
            start,
            dir: delta.map(|x| x / length),
            limit: length - MARGIN,
        })
    }

    pub(crate) fn local(self, origin: Point) -> Self {
        Self {
            start: sub(self.start, origin.map(f64::from)),
            ..self
        }
    }

    pub(crate) fn entry(&self, lo: Point, hi: Point) -> Option<f64> {
        let mut near = MARGIN;
        let mut far = self.limit;
        for i in 0..3 {
            let a = f64::from(lo[i]) - self.start[i];
            let b = f64::from(hi[i]) - self.start[i];
            if self.dir[i] == 0. {
                if a > 0. || b < 0. {
                    return None;
                }
                continue;
            }
            let (u, v) = (a / self.dir[i], b / self.dir[i]);
            near = near.max(u.min(v));
            far = far.min(u.max(v));
        }
        (near <= far + 1e-10).then_some(near)
    }

    pub(crate) fn intersect(&self, triangle: [Point; 3]) -> Option<f32> {
        let [a, b, c] = triangle.map(|p| p.map(f64::from));
        let (e, f) = (sub(b, a), sub(c, a));
        let p = cross(self.dir, f);
        let det = dot(e, p);
        if det.abs() < 1e-14 {
            return None;
        }
        let rel = sub(self.start, a);
        let u = dot(rel, p) / det;
        if !(0.0..=1.0).contains(&u) {
            return None;
        }
        let q = cross(rel, e);
        let v = dot(self.dir, q) / det;
        if v < 0. || u + v > 1. {
            return None;
        }
        let t = dot(f, q) / det;
        (MARGIN..=self.limit).contains(&t).then_some(t as f32)
    }
}
