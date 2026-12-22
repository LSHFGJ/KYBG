use super::*;

fn normalize(v: [f64; 3]) -> [f64; 3] {
    let len = (v[0] * v[0] + v[1] * v[1] + v[2] * v[2]).sqrt();
    if len == 0.0 {
        return [0.0; 3];
    }
    [v[0] / len, v[1] / len, v[2] / len]
}

fn cross(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

fn look_rotation(eye: [f64; 3], target: [f64; 3]) -> [f32; 12] {
    let forward = normalize([target[0] - eye[0], target[1] - eye[1], target[2] - eye[2]]);
    let right = {
        let r = normalize(cross(forward, [0.0, 1.0, 0.0]));
        if r == [0.0; 3] { [1.0, 0.0, 0.0] } else { r }
    };
    let up = cross(right, forward);
    let back = [-forward[0], -forward[1], -forward[2]];
    [
        right[0] as f32,
        up[0] as f32,
        back[0] as f32,
        0.0,
        right[1] as f32,
        up[1] as f32,
        back[1] as f32,
        0.0,
        right[2] as f32,
        up[2] as f32,
        back[2] as f32,
        0.0,
    ]
}

fn perspective(aspect: f64, near: f64, far: f64) -> [f32; 16] {
    let f = 1.0 / (50.0_f64.to_radians() / 2.0).tan();
    let denom = near - far;
    [
        (f / aspect) as f32,
        0.0,
        0.0,
        0.0,
        0.0,
        f as f32,
        0.0,
        0.0,
        0.0,
        0.0,
        (far / denom) as f32,
        -1.0,
        0.0,
        0.0,
        ((near * far) / denom) as f32,
        0.0,
    ]
}

fn ortho(half_extent: [f32; 2], near: f32, far: f32) -> [f32; 16] {
    let [hx, hy] = half_extent;
    let denom = near - far;
    [
        1.0 / hx,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0 / hy,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0 / denom,
        0.0,
        0.0,
        0.0,
        near / denom,
        1.0,
    ]
}

#[test]
fn perspective_classifies_all_planes_and_edges() {
    let rot = look_rotation([0.0, 0.0, 0.0], [0.0, 0.0, -1.0]);
    let proj = perspective(16.0 / 9.0, 2.0, 100.0);
    let frustum = Frustum::from_matrices(&proj, &rot);
    let cases = [
        ("inside", [-1.0, -1.0, -20.0], [1.0, 1.0, -10.0], true),
        ("behind", [-2.0, -2.0, 5.0], [2.0, 2.0, 15.0], false),
        ("before near", [-1.0, -1.0, -1.5], [1.0, 1.0, -0.5], false),
        (
            "beyond far",
            [-2.0, -2.0, -120.0],
            [2.0, 2.0, -105.0],
            false,
        ),
        ("left", [-20.0, -1.0, -12.0], [-12.0, 1.0, -8.0], false),
        ("right", [12.0, -1.0, -12.0], [20.0, 1.0, -8.0], false),
        ("above", [-1.0, 8.0, -12.0], [1.0, 14.0, -8.0], false),
        ("below", [-1.0, -14.0, -12.0], [1.0, -8.0, -8.0], false),
        (
            "straddle left",
            [-15.0, -1.0, -12.0],
            [-7.0, 1.0, -8.0],
            true,
        ),
        (
            "straddle right",
            [7.0, -1.0, -12.0],
            [15.0, 1.0, -8.0],
            true,
        ),
        (
            "straddle far",
            [-1.0, -1.0, -105.0],
            [1.0, 1.0, -95.0],
            true,
        ),
        (
            "contains eye",
            [-10.0, -10.0, -10.0],
            [10.0, 10.0, 10.0],
            true,
        ),
    ];
    for (name, lo, hi, expected) in cases {
        assert_eq!(frustum.intersects_aabb(lo, hi), expected, "{name}");
    }
}

#[test]
fn ortho_classifies_all_planes_and_eye_box() {
    let rot = look_rotation([0.0, 0.0, 0.0], [0.0, 0.0, -1.0]);
    let proj = ortho([10.0, 5.0], -5.0, 50.0);
    let frustum = Frustum::from_matrices(&proj, &rot);
    let cases = [
        ("inside", [-2.0, -2.0, -20.0], [2.0, 2.0, -10.0], true),
        ("behind near", [-2.0, -2.0, 10.0], [2.0, 2.0, 20.0], false),
        ("beyond far", [-2.0, -2.0, -60.0], [2.0, 2.0, -52.0], false),
        ("left", [-15.0, -1.0, -15.0], [-11.0, 1.0, -10.0], false),
        ("right", [11.0, -1.0, -15.0], [15.0, 1.0, -10.0], false),
        ("above", [-1.0, 6.0, -15.0], [1.0, 9.0, -10.0], false),
        ("below", [-1.0, -9.0, -15.0], [1.0, -6.0, -10.0], false),
        (
            "straddle left",
            [-15.0, -1.0, -15.0],
            [-9.5, 1.0, -10.0],
            true,
        ),
        ("contains eye", [-1.0, -1.0, -1.0], [1.0, 1.0, 1.0], true),
    ];
    for (name, lo, hi, expected) in cases {
        assert_eq!(frustum.intersects_aabb(lo, hi), expected, "{name}");
    }
}

#[test]
fn rotated_camera_and_relative_distance_sort() {
    let eye = [100.0, 50.0, 200.0];
    let target = [300.0, 0.0, 200.0];
    let camera = KybgCamera {
        eye_world: eye,
        rotation: look_rotation(eye, target),
        projection: perspective(16.0 / 9.0, 1.0, 1000.0),
        ..Default::default()
    };
    let frustum = Frustum::from_camera(&camera);

    let ahead = relative_bounds([[250.0, -10.0, 180.0], [310.0, 20.0, 220.0]], eye);
    let behind = relative_bounds([[0.0, -10.0, 180.0], [50.0, 20.0, 220.0]], eye);
    let far = relative_bounds([[500.0, -10.0, 180.0], [560.0, 20.0, 220.0]], eye);

    assert!(frustum.intersects_aabb(ahead.0, ahead.1));
    assert!(!frustum.intersects_aabb(behind.0, behind.1));
    assert!(frustum.intersects_aabb(far.0, far.1));
    assert!(center_dist_sq(ahead.0, ahead.1) < center_dist_sq(far.0, far.1));
}

#[test]
fn degenerate_projection_does_not_cull_or_nan() {
    let frustum = Frustum::from_matrices(&[0.0; 16], &[0.0; 12]);
    assert!(frustum.intersects_aabb([-100.0; 3], [100.0; 3]));
}
