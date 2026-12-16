//! Check the serialized models after merging cross-tile and standalone repairs.
use super::{BUDGET, DECK, LIFT, cast, detail};
use map3d_core::{Bvh, Point, Query, Segment, Source, Tile, World};
use std::{env, fs, path::Path};

const ROOF: u16 = 3;
const SLAB: u16 = 2;
const MASSING: u16 = 1;
const ERROR_M: f32 = 0.20;
const DROP_M: f32 = 15.;

fn top_surfaces(slug: &str) -> &'static [(Point, u16)] {
    match slug {
        "sanhok" => &[
            ([3271., 8.99, 3541.], ROOF),
            ([1155., 15.31, 3269.], ROOF),
            ([2668., 11.95, 3213.4], ROOF),
            ([2604.8, 9.68, 2976.5], ROOF),
            ([2565.6, 12.41, 2976.8], ROOF),
            // The second pitch is lower. The gap on the west slope exposes the platform.
            ([1459.63, 49.82, 3328.16], ROOF),
            ([1459.63, 48.83, 3338.16], ROOF),
            ([1466.63, 45.01, 3328.16], ROOF),
            ([1455.63, 39.39, 3328.16], SLAB),
        ],
        "erangel" => &[
            ([4629., 11.27, 6413.], ROOF),
            ([4679., 11.34, 6463.], ROOF),
            ([2963.5, 19.61, 5042.2], ROOF),
            ([5621.63, 5.72, 2435.42], ROOF),
            ([4642.4, 16.92, 6291.87], ROOF),
            ([4690.67, 8.25, 6308.4], ROOF),
            ([2644.93, 3.71, 5982.], super::DECK),
            // The main factory and its water tank no longer share the chimney cap.
            ([6866., 25.44, 4614.], ROOF),
            ([6883.1, 25.83, 4633.2], ROOF),
            ([6231., 29.09, 3754.], ROOF),
            ([6231., 28.34, 3758.], ROOF),
            // The school and the swimming pool share one source group.
            ([4200., 16.87, 3250.], ROOF),
            ([4235., 16.87, 3245.], ROOF),
        ],
        "miramar" => &[([3553.5, -4.35, 7549.7], ROOF)],
        "taego" => &[([2871.4, 35.06, 3703.1], ROOF)],
        "haven" => &[
            ([483.65, 32.9, 832.25], ROOF),
            ([468.65, 32.9, 832.25], ROOF),
            ([483.65, 32.9, 851.25], ROOF),
        ],
        "rondo" => &[
            // Confirm each pylon cap independently of the road below.
            ([3005.67, 78.03, 7338.04], MASSING),
            ([2723.40, 78.03, 7488.61], MASSING),
            ([2864.53, 78.03, 7413.32], MASSING),
            ([5461.65, 69.84, 2318.22], MASSING),
            ([5658.59, 69.84, 2283.50], MASSING),
            ([6997.29, 58.54, 6002.29], MASSING),
            ([6971.10, 58.54, 6160.11], MASSING),
        ],
        _ => unreachable!(),
    }
}

fn measure(world: &mut World, far: &Bvh, (p, role): (Point, u16)) {
    let point = |dy: f32| [p[0], p[1] - LIFT + dy, p[2]];
    let (from, to) = (point(DROP_M), point(-DROP_M));
    let near = detail(world, from, to).unwrap_or_else(|| panic!("missing detail at {p:?}"));
    let origin = far.mesh().origin();
    let local = |q: Point| std::array::from_fn(|i| q[i] - origin[i]);
    let segment = Segment::eyes(local(from), local(to)).unwrap();
    let distant = far
        .cast(&segment, Query::default())
        .unwrap_or_else(|| panic!("missing overview at {p:?}"));
    for (hit, expected) in [(near, role), (distant, MASSING)] {
        assert_eq!(expected, hit.role, "wrong surface above {p:?}");
        let actual = p[1] + DROP_M - hit.metres;
        assert!((actual - p[1]).abs() < ERROR_M, "at {p:?}, got {actual}");
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn the_lighthouse_road_stops_above_its_surveyed_platform() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    for variant in ["exact_zstd", "zstd"] {
        let mut world =
            World::open(Source::new(Path::new(&dir), "erangel", variant), BUDGET).unwrap();
        for x in [2641., 2644.93, 2649.] {
            let crossing = |y| ([x, y - LIFT, 5981.], [x, y - LIFT, 5978.]);
            let contact = cast(&mut world, crossing(4.2), Query::default()).unwrap();
            assert_eq!(contact.role, super::DECK);
            assert!((contact.metres - 1.06).abs() < 0.05);
            assert!(cast(&mut world, crossing(4.85), Query::default()).is_none());
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn the_taego_lighthouse_cap_stays_over_the_tower() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let root = Path::new(&dir);
    for variant in ["exact_zstd", "zstd"] {
        let mut world = World::open(Source::new(root, "taego", variant), BUDGET).unwrap();
        let path = root.join(variant).join("taego/overview.ktile");
        let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
        measure(&mut world, &far, ([5232.6, 35., 1091.66], ROOF));
        measure(&mut world, &far, ([5292.5, 37.73, 1326.], MASSING));
        measure(&mut world, &far, ([1007.46, 28.88, 2385.22], ROOF));
        let origin = far.mesh().origin();
        for i in 0..15 {
            let x = 5158.51 + i as f32 * 12.;
            measure(&mut world, &far, ([x, 3.3, 1326.], DECK));
            let a = [x, 36. - LIFT, 1326.];
            let b = [x, 7.6 - LIFT, 1326.];
            assert!(detail(&mut world, a, b).is_none(), "high surface at x={x}");
            let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
            let ray = Segment::eyes(local(a), local(b)).unwrap();
            assert!(
                far.cast(&ray, Query::default()).is_none(),
                "high skyline at x={x}"
            );
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn the_two_wide_exits_leave_room_below_the_deck() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    for variant in ["exact_zstd", "zstd"] {
        let mut world =
            World::open(Source::new(Path::new(&dir), "rondo", variant), BUDGET).unwrap();
        let bytes = fs::read(Path::new(&dir).join(variant).join("rondo/overview.ktile")).unwrap();
        let far = Bvh::new(Tile::decode(&bytes).unwrap());
        let origin = far.mesh().origin();
        for (x, z) in [(4541.87, 3423.33), (4541.86, 3768.86)] {
            let a = [x, 31.5 - LIFT, z];
            let b = [x, 27. - LIFT, z];
            let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
            let ray = Segment::eyes(local(a), local(b)).unwrap();
            assert!(detail(&mut world, a, b).is_none());
            assert!(far.cast(&ray, Query::default()).is_none());
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn roof_profiles_match_in_both_views() {
    let dir = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let root = Path::new(&dir);
    for slug in ["sanhok", "erangel", "haven", "rondo", "miramar", "taego"] {
        for variant in ["exact_zstd", "zstd"] {
            let path = root.join(variant).join(slug).join("overview.ktile");
            let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
            let mut world = World::open(Source::new(root, slug, variant), BUDGET).unwrap();
            for &surface in top_surfaces(slug) {
                measure(&mut world, &far, surface);
            }
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn stairs_open_onto_the_village_platform() {
    let dir = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    for variant in ["exact_zstd", "zstd"] {
        let mut world =
            World::open(Source::new(Path::new(&dir), "sanhok", variant), BUDGET).unwrap();
        let landing = |z| [1465.83, 40.5 - LIFT, z];
        assert!(detail(&mut world, landing(3342.), landing(3339.)).is_none());
        let floor = detail(&mut world, landing(3340.), [1465.83, 37. - LIFT, 3340.]).unwrap();
        assert_eq!((SLAB, 0), (floor.role, floor.floor));
        assert!((floor.metres - 1.11).abs() < ERROR_M);
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn restored_frame_supports_the_ridge_without_blocking_the_hall() {
    let dir = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let root = Path::new(&dir);
    for variant in ["exact_zstd", "zstd"] {
        let mut world = World::open(Source::new(root, "sanhok", variant), BUDGET).unwrap();
        let path = root.join(variant).join("sanhok/overview.ktile");
        let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
        let origin = far.mesh().origin();
        let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
        for (x, z, post) in [
            (2663.24, 3215.40, true),
            (2673.12, 3213.66, true),
            (2668., 3213.40, false),
        ] {
            for height in [3.7, 6.7] {
                let a = [x - 0.6, height - LIFT, z];
                let b = [x + 0.6, height - LIFT, z];
                let ray = Segment::eyes(local(a), local(b)).unwrap();
                assert_eq!(detail(&mut world, a, b).is_some(), post);
                assert_eq!(far.cast(&ray, Query::default()).is_some(), post);
            }
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn independent_fork_columns_meet_both_decks_from_below() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let wall = Query {
        roles: 1 << MASSING,
        floor: None,
    };
    for variant in ["exact_zstd", "zstd"] {
        let root = Path::new(&dir);
        let mut world = World::open(Source::new(root, "rondo", variant), BUDGET).unwrap();
        let bytes = fs::read(root.join(variant).join("rondo/overview.ktile")).unwrap();
        let far = Bvh::new(Tile::decode(&bytes).unwrap());
        for (x, z) in [
            (4517.10, 3393.04),
            (4530.93, 3393.04),
            (4542.88, 3436.23),
            (4516.93, 3796.85),
            (4530.46, 3796.85),
            (4542.87, 3755.98),
        ] {
            let p = |y| [x, y - LIFT, z];
            let top = cast(&mut world, (p(34.28), p(29.)), wall).unwrap();
            assert!((top.metres - 2.21).abs() < 0.045, "column at {x}, {z}");
            measure(&mut world, &far, ([x, 32.28, z], super::DECK));
        }
    }
}

type StoreyProbe = (&'static str, f32, f32, f32, &'static [(f32, i16)]);

const STOREYS: &[StoreyProbe] = &[
    ("erangel", 2963.5, 5042.2, 16.43, &[(10.98, 0)]),
    ("haven", 270.2, 373., 23.15, &[(18.30, 2)]),
    ("haven", 270.2, 373., 20.20, &[(14.94, 1)]),
    ("paramo", 700.6, 2293., -115.36, &[(-120.31, 0)]),
    ("taego", 5848.7, 1417.7, 14.19, &[(2.79, 0)]),
    ("vikendi", 2654.4, 4403.2, 60.76, &[(54.41, 0)]),
    ("vikendi", 4727.57, 1628.5, 49.29, &[(45.19, 0)]),
    ("vikendi", 5847.06, 2482.42, 74.34, &[(67.99, 0)]),
    ("vikendi", 3215.9, 2746.3, 51.31, &[(47.88, 2)]),
    ("deston", 5577.86, 5227.04, 7.38, &[(5.29, 1), (9.28, 2)]),
    ("rondo", 4035.8, 2684., 12.11, &[(7.33, 0), (10.29, 1)]),
    ("haven", 631.09, 608.50, 15.73, &[(11.87, 0)]),
    (
        "vikendi",
        5791.81,
        6500.05,
        57.05,
        &[(44.60, 0), (48.09, 1), (51.54, 2), (54.54, 3)],
    ),
    (
        "vikendi",
        5862.36,
        6529.60,
        55.15,
        &[(42.70, 0), (46.19, 1), (49.64, 2), (52.64, 3)],
    ),
    (
        "vikendi",
        5125.57,
        7411.39,
        28.95,
        &[(22.20, 0), (26.11, 1)],
    ),
];

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn prop_cuts_leave_no_phantom_storey_or_gap_in_floor_numbers() {
    let dir = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let slabs = Query {
        roles: 1 << SLAB,
        floor: None,
    };
    for &(slug, x, z, removed, retained) in STOREYS {
        for variant in ["exact_zstd", "zstd"] {
            let mut world =
                World::open(Source::new(Path::new(&dir), slug, variant), BUDGET).unwrap();
            let point = |y: f32| [x, y - LIFT, z];
            let mut plate = |y: f32| cast(&mut world, (point(y + 0.6), point(y - 0.6)), slabs);
            assert!(
                plate(removed).is_none(),
                "{slug} still has slab at {removed}"
            );
            for &(height, level) in retained {
                let hit =
                    plate(height).unwrap_or_else(|| panic!("{slug} lost the slab at {height}"));
                assert_eq!(hit.floor, level, "{slug} at {height}");
                assert!((hit.metres - 0.6).abs() < ERROR_M);
            }
        }
    }
}
