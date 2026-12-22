use crate::abi::KybgCamera;

const PLANE_MARGIN: f32 = 1e-3;
const MIN_NORMAL_LEN: f64 = 1e-12;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Frustum {
    planes: [[f32; 4]; 6],
}

fn clip_rows(projection: &[f32; 16], rotation: &[f32; 12]) -> [[f64; 4]; 4] {
    let mut rows = [[0.0f64; 4]; 4];
    for (r, row) in rows.iter_mut().enumerate() {
        for (j, slot) in row[..3].iter_mut().enumerate() {
            let col = j * 4;
            *slot = f64::from(projection[r]) * f64::from(rotation[col])
                + f64::from(projection[4 + r]) * f64::from(rotation[col + 1])
                + f64::from(projection[8 + r]) * f64::from(rotation[col + 2]);
        }
        row[3] = f64::from(projection[12 + r]);
    }
    rows
}

fn normalize_plane(raw: [f64; 4]) -> [f32; 4] {
    let len = (raw[0] * raw[0] + raw[1] * raw[1] + raw[2] * raw[2]).sqrt();
    if !len.is_finite() || len <= MIN_NORMAL_LEN {
        return [0.0, 0.0, 0.0, 1.0];
    }
    [
        (raw[0] / len) as f32,
        (raw[1] / len) as f32,
        (raw[2] / len) as f32,
        (raw[3] / len) as f32,
    ]
}

fn combine_row(a: [f64; 4], b: [f64; 4], sign: f64) -> [f32; 4] {
    normalize_plane(std::array::from_fn(|i| a[i] + sign * b[i]))
}

impl Frustum {
    pub fn from_camera(camera: &KybgCamera) -> Self {
        Self::from_matrices(&camera.projection, &camera.rotation)
    }

    pub fn from_matrices(projection: &[f32; 16], rotation: &[f32; 12]) -> Self {
        let rows = clip_rows(projection, rotation);
        Self {
            planes: [
                combine_row(rows[3], rows[0], 1.0),
                combine_row(rows[3], rows[0], -1.0),
                combine_row(rows[3], rows[1], 1.0),
                combine_row(rows[3], rows[1], -1.0),
                normalize_plane(rows[2]),
                combine_row(rows[3], rows[2], -1.0),
            ],
        }
    }

    pub fn intersects_aabb(&self, lo: [f32; 3], hi: [f32; 3]) -> bool {
        for plane in &self.planes {
            let px = if plane[0] >= 0.0 { hi[0] } else { lo[0] };
            let py = if plane[1] >= 0.0 { hi[1] } else { lo[1] };
            let pz = if plane[2] >= 0.0 { hi[2] } else { lo[2] };
            if plane[0] * px + plane[1] * py + plane[2] * pz + plane[3] < -PLANE_MARGIN {
                return false;
            }
        }
        true
    }
}

#[cfg(any(windows, test))]
pub fn relative_bounds(bounds: [[f32; 3]; 2], eye: [f64; 3]) -> ([f32; 3], [f32; 3]) {
    let lo = std::array::from_fn(|i| (f64::from(bounds[0][i]) - eye[i]) as f32);
    let hi = std::array::from_fn(|i| (f64::from(bounds[1][i]) - eye[i]) as f32);
    (lo, hi)
}

#[cfg(any(windows, test))]
pub fn center_dist_sq(lo: [f32; 3], hi: [f32; 3]) -> f32 {
    let mut sum = 0.0f32;
    for i in 0..3 {
        let c = 0.5 * (lo[i] + hi[i]);
        sum += c * c;
    }
    sum
}

#[cfg(test)]
mod tests;
