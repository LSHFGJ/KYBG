mod support;

use std::{fs, path::PathBuf};

use map3d_core::{
    Cell, Point, Source, World,
    tactics::{
        EnemySignal, ObservationContext, ObservationSource, ROLE_DECK, ROLE_GROUND, ROLE_ROCK,
        ROLE_ROOF, ROLE_SLAB, ROLE_STAIR, ROLE_WALL, ROLE_YARD, RayCaster, RayHit, RaySpec,
        RouteSegment, honest_observation_mask, is_wallbang_anomaly, probe_micro_env,
        probe_relation, probe_rotation_exposure, role_bit,
    },
};
use serde_json::json;
use support::{packet, wall};

#[derive(Clone, Copy)]
struct SolidBox {
    lo: Point,
    hi: Point,
    role: u16,
}

#[derive(Default)]
struct MockScene {
    boxes: Vec<SolidBox>,
}

impl MockScene {
    fn add_box(&mut self, bounds: [Point; 2], role: u16) {
        self.boxes.push(SolidBox {
            lo: bounds[0],
            hi: bounds[1],
            role,
        });
    }
}

impl RayCaster for MockScene {
    fn cast(&mut self, ray: RaySpec) -> Option<RayHit> {
        let dir = [
            ray.to[0] - ray.from[0],
            ray.to[1] - ray.from[1],
            ray.to[2] - ray.from[2],
        ];
        let len = (dir[0] * dir[0] + dir[1] * dir[1] + dir[2] * dir[2]).sqrt();
        if !len.is_finite() || len <= 0.1 {
            return None;
        }
        let unit = [dir[0] / len, dir[1] / len, dir[2] / len];
        let mut best: Option<RayHit> = None;
        for b in &self.boxes {
            if ray.roles & role_bit(b.role) == 0 {
                continue;
            }
            let Some(dist) = intersect_box([ray.from, unit], b, len - 0.05) else {
                continue;
            };
            if best.is_none_or(|h| dist < h.distance_m) {
                best = Some(RayHit {
                    distance_m: dist,
                    role: b.role,
                });
            }
        }
        best
    }
}

fn intersect_box(ray: [Point; 2], b: &SolidBox, limit: f32) -> Option<f32> {
    let [origin, unit] = ray;
    let mut near = 0.05f32;
    let mut far = limit;
    for i in 0..3 {
        if unit[i].abs() < 1e-8 {
            if origin[i] < b.lo[i] || origin[i] > b.hi[i] {
                return None;
            }
            continue;
        }
        let t0 = (b.lo[i] - origin[i]) / unit[i];
        let t1 = (b.hi[i] - origin[i]) / unit[i];
        near = near.max(t0.min(t1));
        far = far.min(t0.max(t1));
    }
    (near <= far).then_some(near)
}

#[test]
fn indoors_and_outdoors_detection() {
    let mut open = MockScene::default();
    assert!(!probe_micro_env(&mut open, [0.0, 0.0, 0.0]).is_indoors);

    let mut roofed = MockScene::default();
    roofed.add_box([[-5.0, 4.0, -5.0], [5.0, 4.3, 5.0]], ROLE_ROOF);
    assert!(probe_micro_env(&mut roofed, [0.0, 0.0, 0.0]).is_indoors);

    let mut slabbed = MockScene::default();
    slabbed.add_box([[-5.0, 3.2, -5.0], [5.0, 3.5, 5.0]], ROLE_SLAB);
    assert!(probe_micro_env(&mut slabbed, [0.0, 0.0, 0.0]).is_indoors);

    let mut high_roof = MockScene::default();
    high_roof.add_box([[-5.0, 15.0, -5.0], [5.0, 15.3, 5.0]], ROLE_ROOF);
    assert!(!probe_micro_env(&mut high_roof, [0.0, 0.0, 0.0]).is_indoors);
}

#[test]
fn cover_ring_exposed_arc_elevation_and_stair() {
    let mut scene = MockScene::default();
    scene.add_box([[-50.0, -0.5, -50.0], [50.0, 0.0, 50.0]], ROLE_GROUND);
    scene.add_box([[2.0, 0.0, -0.5], [2.5, 3.0, 0.5]], ROLE_WALL);
    scene.add_box([[-2.5, 0.0, -0.5], [-2.0, 3.0, 0.5]], ROLE_ROCK);
    scene.add_box([[-0.5, 0.0, 2.0], [0.5, 1.2, 2.5]], ROLE_YARD);
    scene.add_box([[-0.5, 0.0, -2.5], [0.5, 2.5, -2.0]], ROLE_STAIR);

    let env = probe_micro_env(&mut scene, [0.0, 0.0, 0.0]);
    assert!(env.cover_crouched_ratio > env.cover_standing_ratio);
    assert!(env.cover_roles.wall > 0.0);
    assert!(env.cover_roles.rock > 0.0);
    assert!(env.cover_roles.yard > 0.0);
    assert!(env.near_stair_or_balcony);
    assert!(env.local_elevation_delta_m.abs() < 0.05);

    let high_env = probe_micro_env(&mut scene, [0.0, 6.0, 0.0]);
    assert!((high_env.local_elevation_delta_m - 6.0).abs() < 0.05);
}

#[test]
fn exposed_arc_handles_circular_wraparound() {
    let mut scene = MockScene::default();
    // Leave only azimuths 14, 15, 0, 1 exposed (+X wedge), cover the rest.
    for i in 2..14 {
        let theta = i as f32 * (std::f32::consts::TAU / 16.0);
        let cx = 2.0 * theta.cos();
        let cz = 2.0 * theta.sin();
        scene.add_box(
            [[cx - 0.15, 0.0, cz - 0.15], [cx + 0.15, 3.0, cz + 0.15]],
            ROLE_WALL,
        );
    }
    let env = probe_micro_env(&mut scene, [0.0, 0.0, 0.0]);
    assert!((env.max_exposed_arc_deg - 90.0).abs() < 0.1);
}

#[test]
fn relation_los_and_parabolic_arc() {
    let mut low = MockScene::default();
    low.add_box([[4.8, 0.0, -2.0], [5.2, 1.2, 2.0]], ROLE_WALL);
    let r_low = probe_relation(&mut low, [0.0, 0.0, 0.0], [10.0, 0.0, 0.0]);
    assert!(r_low.los_standing && !r_low.los_crouched);
    assert_eq!(Some(ROLE_WALL), r_low.blocker_role);
    assert!(r_low.arc_reachable);

    let mut mid = MockScene::default();
    mid.add_box([[4.8, 0.0, -2.0], [5.2, 2.8, 2.0]], ROLE_WALL);
    let r_mid = probe_relation(&mut mid, [0.0, 0.0, 0.0], [10.0, 0.0, 0.0]);
    assert!(!r_mid.los_standing && !r_mid.los_crouched);
    assert!(r_mid.arc_reachable);

    mid.add_box([[-2.0, 3.2, -2.0], [8.0, 3.5, 2.0]], ROLE_ROOF);
    let r_sealed = probe_relation(&mut mid, [0.0, 0.0, 0.0], [10.0, 0.0, 0.0]);
    assert!(!r_sealed.arc_reachable);

    let mut open = MockScene::default();
    let r_far = probe_relation(&mut open, [0.0, 0.0, 0.0], [70.0, 0.0, 0.0]);
    assert!(!r_far.arc_reachable);
    let r_up = probe_relation(&mut open, [0.0, 0.0, 0.0], [10.0, 10.0, 0.0]);
    assert!((r_up.height_diff_m - 10.0).abs() < 1e-4);
    assert!((r_up.vertical_angle_deg - 45.0).abs() < 0.05);
}

#[test]
fn rotation_exposure_scales_with_cover() {
    let route = RouteSegment::new([0.0, 0.0, 0.0], [16.0, 0.0, 0.0]);
    let enemies = [[8.0, 0.0, 10.0]];

    let mut open = MockScene::default();
    assert!((probe_rotation_exposure(&mut open, route, &enemies) - 1.0).abs() < 1e-5);
    assert_eq!(0.0, probe_rotation_exposure(&mut open, route, &[]));

    let mut half = MockScene::default();
    half.add_box([[-1.0, 0.0, 4.8], [8.0, 3.0, 5.2]], ROLE_WALL);
    assert!((probe_rotation_exposure(&mut half, route, &enemies) - 0.5).abs() < 1e-5);

    let mut full = MockScene::default();
    full.add_box([[-1.0, 0.0, 4.8], [17.0, 3.0, 5.2]], ROLE_WALL);
    assert_eq!(0.0, probe_rotation_exposure(&mut full, route, &enemies));
}

fn sample_observation_enemies() -> [EnemySignal; 5] {
    [
        EnemySignal {
            position: [0.0, 0.0, 3.0],
            audible_cue: false,
            cue_age_sec: 0.0,
        },
        EnemySignal {
            position: [0.0, 0.0, 10.0],
            audible_cue: false,
            cue_age_sec: 0.0,
        },
        EnemySignal {
            position: [-10.0, 0.0, 15.0],
            audible_cue: true,
            cue_age_sec: 2.5,
        },
        EnemySignal {
            position: [-10.0, 0.0, 15.0],
            audible_cue: true,
            cue_age_sec: 12.0,
        },
        EnemySignal {
            position: [-10.0, 0.0, 15.0],
            audible_cue: false,
            cue_age_sec: 0.0,
        },
    ]
}

#[test]
fn honest_observation_mask_filters_correctly() {
    let mut scene = MockScene::default();
    scene.add_box([[-5.0, 0.0, 4.8], [5.0, 3.0, 5.2]], ROLE_WALL);
    scene.add_box([[-13.0, 0.0, 12.0], [-7.0, 3.0, 12.4]], ROLE_WALL);
    scene.add_box([[-7.4, 0.0, 12.0], [-7.0, 3.0, 18.0]], ROLE_WALL);

    let teammates = [[20.0, 0.0, 10.0]];
    let enemies = sample_observation_enemies();
    let ctx = ObservationContext {
        observer: [0.0, 0.0, 0.0],
        teammates: &teammates,
        enemies: &enemies,
    };
    let out = honest_observation_mask(&mut scene, &ctx);
    assert_eq!(5, out.len());
    assert_eq!(
        (true, ObservationSource::SelfLos, 1.0),
        (out[0].known, out[0].source, out[0].confidence)
    );
    assert_eq!(
        (true, ObservationSource::TeammateLos),
        (out[1].known, out[1].source)
    );
    assert!(out[1].confidence > 0.8);
    assert_eq!(
        (true, ObservationSource::AudioCue),
        (out[2].known, out[2].source)
    );
    assert!((out[2].confidence - 0.6).abs() < 1e-4);
    assert_eq!(
        (false, None, ObservationSource::None),
        (out[3].known, out[3].position, out[3].source)
    );
    assert_eq!(
        (false, None, ObservationSource::None),
        (out[4].known, out[4].position, out[4].source)
    );
}

#[test]
fn wallbang_anomaly_detector() {
    let mut solid = MockScene::default();
    solid.add_box([[4.8, 0.0, -2.0], [5.2, 3.0, 2.0]], ROLE_WALL);
    assert!(is_wallbang_anomaly(
        &mut solid,
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0]
    ));

    let mut near_attacker = MockScene::default();
    near_attacker.add_box([[0.4, 0.0, -2.0], [0.6, 3.0, 2.0]], ROLE_WALL);
    assert!(!is_wallbang_anomaly(
        &mut near_attacker,
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0]
    ));

    let mut near_victim = MockScene::default();
    near_victim.add_box([[9.4, 0.0, -2.0], [9.6, 3.0, 2.0]], ROLE_WALL);
    assert!(!is_wallbang_anomaly(
        &mut near_victim,
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0]
    ));

    let mut crouch_only = MockScene::default();
    crouch_only.add_box([[4.8, 0.0, -2.0], [5.2, 1.2, 2.0]], ROLE_WALL);
    assert!(!is_wallbang_anomaly(
        &mut crouch_only,
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0]
    ));

    let mut deck = MockScene::default();
    deck.add_box([[4.8, 0.0, -2.0], [5.2, 3.0, 2.0]], ROLE_DECK);
    assert!(!is_wallbang_anomaly(
        &mut deck,
        [0.0, 0.0, 0.0],
        [10.0, 0.0, 0.0]
    ));
}

#[test]
fn world_raycaster_integration() {
    let name = format!(
        ".tactics-world-{}-{:?}",
        std::process::id(),
        std::thread::current().id()
    );
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(name);
    let folder = root.join("packed/island");
    fs::create_dir_all(&folder).unwrap();
    let origin = [0.0f32, 0.0, 0.0];
    fs::write(folder.join("0_0.ktile"), packet(&wall(origin, 1), 1)).unwrap();
    let meta = json!({"tiles": [{"name": "island/0_0.ktile", "origin": origin, "bounds": [2, 0, 0, 2, 4, 4]}]});
    fs::write(root.join("packing.json"), meta.to_string()).unwrap();

    let mut world = World::open(Source::new(&root, "island", "packed"), 1 << 20).unwrap();
    world.load_tile(Cell(0, 0)).unwrap();

    let rel = probe_relation(&mut world, [0.0, 0.0, 1.0], [5.0, 0.0, 1.0]);
    fs::remove_dir_all(&root).unwrap();

    assert!(!rel.los_standing);
    assert_eq!(Some(ROLE_WALL), rel.blocker_role);
    assert!((rel.blocker_dist_m.unwrap() - 2.0).abs() < 0.05);
}
