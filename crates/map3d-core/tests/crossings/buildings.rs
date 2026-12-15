//! Check the serialized models after merging cross-tile and standalone repairs.
use super::{BUDGET, LIFT, cast, detail};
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
            // The main factory and its water tank no longer share the chimney cap.
            ([6866., 25.44, 4614.], ROOF),
            ([6883.1, 25.83, 4633.2], ROOF),
            ([6231., 29.09, 3754.], ROOF),
            ([6231., 28.34, 3758.], ROOF),
        ],
        "haven" => &[
            ([483.65, 32.9, 832.25], ROOF),
            ([468.65, 32.9, 832.25], ROOF),
            ([483.65, 32.9, 851.25], ROOF),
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
fn roof_profiles_match_in_both_views() {
    let dir = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let root = Path::new(&dir);
    for slug in ["sanhok", "erangel", "haven"] {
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
fn prop_cuts_leave_no_phantom_storey_or_gap_in_floor_numbers() {
    let dir = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let slabs = Query {
        roles: 1 << SLAB,
        floor: None,
    };
    for (slug, x, z, removed, retained) in [
        (
            "deston",
            5577.86,
            5227.04,
            7.38,
            &[(5.29, 1), (9.28, 2)][..],
        ),
        ("rondo", 4035.8, 2684., 12.11, &[(7.33, 0), (10.29, 1)][..]),
        ("haven", 631.09, 608.50, 15.73, &[(11.87, 0)][..]),
        (
            "vikendi",
            5125.57,
            7411.39,
            28.95,
            &[(22.20, 0), (26.11, 1)][..],
        ),
    ] {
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
