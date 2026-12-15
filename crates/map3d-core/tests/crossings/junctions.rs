//! Check the Taego interchange and the seams between independently owned road panels.
use super::{BUDGET, DECK, LIFT, detail};
use map3d_core::{Bvh, Point, Query, Segment, Source, Tile, World};
use std::{env, fs, path::Path};

fn point(station: f32, side: f32, height: f32) -> Point {
    [
        1673.97 - 0.8136 * station - 0.5814 * side,
        height - LIFT,
        3751.67 + 0.5814 * station - 0.8136 * side,
    ]
}

fn inspect(world: &mut World, far: &Bvh, station: f32) {
    let origin = far.mesh().origin();
    let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
    for n in -96..=96 {
        let side = 0.25 * n as f32;
        let a = point(station, side, 10.4);
        let b = point(station, side, 7.4);
        let hit =
            detail(world, a, b).unwrap_or_else(|| panic!("missing side road at {station}, {side}"));
        assert_eq!(hit.role, DECK, "{station} {side} {hit:?}");
        let ray = Segment::eyes(local(a), local(b)).unwrap();
        let city = far
            .cast(&ray, Query::default())
            .expect("missing distant side road");
        for h in [city, hit] {
            assert!((h.metres - 2.).abs() < 0.04, "{station} {side} {h:?}");
        }
    }
    let (a, b) = (point(station, -24., 9.5), point(station, 24., 9.5));
    assert!(detail(world, a, b).is_none(), "blocked road at {station}");
    let ray = Segment::eyes(local(a), local(b)).unwrap();
    assert!(far.cast(&ray, Query::default()).is_none());
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn the_western_taego_side_road_runs_below_the_high_bridge() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let root = Path::new(&dir);
    for variant in ["exact_zstd", "zstd"] {
        let mut world = World::open(Source::new(root, "taego", variant), BUDGET).unwrap();
        let path = root.join(variant).join("taego/overview.ktile");
        let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
        for station in [168., 172., 176.] {
            inspect(&mut world, &far, station);
            let hit = detail(&mut world, point(station, 0., 30.), point(station, 0., 27.)).unwrap();
            assert_eq!(hit.role, DECK);
            assert!((hit.metres - 1.15).abs() < 0.04);
        }
    }
}

// East, road elevation, south. The two parallel paths in Deston are at
// different heights. A road elsewhere in the same tile cannot satisfy a probe.
const DESTON: &[Point] = &[
    [5121.57, 32.35, 2830.36],
    [5406.13, 13.345, 5374.89],
    [5649.425, 2.5, 4355.36],
    [6459.665, 5., 4355.645],
    [6488., 2.31, 4366.3],
    [6514., -0.56, 4366.],
    [6425.78, 15.4, 1860.3],
    [6425.78, 15.4, 1953.],
    [6425.78, 21., 1960.],
    [6431.105, 5., 4723.25],
    [6497.535, 5., 4670.34],
    [6417.045, 5., 4729.32],
    [6501.905, 5., 4664.315],
    [6143.175, 5.1, 4864.025],
    [4605.76, 55.24, 2953.525],
    [5712.47, 5.8, 3390.465],
    [5716., 5.8, 3397.245],
    [5755.79, 0., 3325.225],
    [5485.97, 18.6, 3635.57],
    [5491.435, 18.6, 3640.73],
    [5496.915, 18.6, 3645.875],
    [5561.415, 18.6, 3696.6],
    [5567.99, 18.6, 3700.22],
    [5631.34, 18.6, 3722.68],
    [5638.695, 18.6, 3724.2],
    [5646.08, 18.6, 3725.64],
    [5493.975, 11.7, 3672.075],
    [5505.185, 11.7, 3682.44],
    [5604.9, 11.7, 3736.88],
    [5619.465, 11.7, 3741.43],
    [5634.27, 11.7, 3745.23],
    [5584.67, 7., 4667.89],
];

const VIKENDI: &[Point] = &[
    [784.725, 0.2, 4860.695],
    [781.805, 0.2, 4871.94],
    [787.71, 0.2, 4881.7],
    [793.815, 0.2, 4897.29],
];

fn probe(far: &Bvh, a: Point, b: Point) -> Option<map3d_core::Hit> {
    let origin = far.mesh().origin();
    let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
    let ray = Segment::eyes(local(a), local(b)).unwrap();
    far.cast(&ray, Query::default())
}

fn joint(world: &mut World, far: &Bvh, edge: Point) {
    let [x, y, z] = edge;
    // Sample around the join to check both sides without relying on an
    // individual triangle boundary surviving vertex compression.
    for [dx, dz] in [[0.4, 0.], [0., 0.4], [0.3, 0.3], [0.3, -0.3]] {
        let p = |side: f32, up: f32| [x + side * dx, y + up - LIFT, z + side * dz];
        for side in [-1., 1.] {
            let (a, b) = (p(side, 1.), p(side, -0.8));
            let near = detail(world, a, b);
            assert_eq!(
                near.map(|hit| hit.role),
                Some(DECK),
                "{edge:?} {a:?} {near:?}"
            );
            for hit in [near, probe(far, a, b)] {
                assert!(
                    hit.is_some_and(|h| (h.metres - 1.).abs() < 0.1),
                    "{edge:?} {a:?} {hit:?}"
                );
            }
        }
        let (a, b) = (p(-2., 1.2), p(2., 1.2));
        for hit in [detail(world, a, b), probe(far, a, b)] {
            assert!(hit.is_none(), "blocked at {edge:?} {hit:?}");
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn road_panels_join_on_both_sides_of_shared_edges() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let root = Path::new(&dir);
    let sites = [
        ("deston", DESTON),
        ("vikendi", VIKENDI),
        ("taego", &[[5658.23, 3.6, 2043.525]]),
        (
            "rondo",
            &[
                [6916.255, 2.7, 6238.94],
                [6925., 3.53, 6240.],
                [6956.37, 5.2, 6248.85],
            ],
        ),
    ];
    for (slug, samples) in sites {
        for variant in ["exact_zstd", "zstd"] {
            let mut world = World::open(Source::new(root, slug, variant), BUDGET).unwrap();
            let path = root.join(variant).join(slug).join("overview.ktile");
            let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
            for &sample in samples {
                joint(&mut world, &far, sample);
            }
        }
    }
}

// Surveyed approach pivots plus 2 m into each approach. Each tuple gives
// the centre, the longitudinal unit vector and the half length to probe.
const CHANNELS: &[(Point, [f32; 2], f32)] = &[
    ([3696.05, 10.12, 943.63], [-0.3419, 0.9397], 20.7),
    (
        [2581.26, 5.39, 2614.67],
        [std::f32::consts::FRAC_1_SQRT_2; 2],
        14.35,
    ),
    ([2622.33, 5.46, 2587.42], [0.423, 0.9061], 14.35),
    ([7800.02, 6.24, 2659.72], [0.1737, 0.9848], 15.59),
    ([1799.21, 1.51, 2371.32], [0., -1.], 20.7),
    ([1921.86, 2.01, 2314.27], [1., 0.], 20.7),
    ([2122.77, 0.32, 714.17], [-0.9848, -0.174], 20.7),
    ([2849.14, 23.18, 542.44], [0.9321, 0.3623], 24.43),
    ([2529.91, 5.24, 2689.52], [0.6429, 0.7659], 14.36),
    ([6235.82, 6.5, 2577.67], [-0.9397, -0.3419], 25.3),
    ([6389.53, 8.05, 2559.94], [-0.9397, -0.3419], 25.3),
];

fn channel(world: &mut World, far: &Bvh, site: &(Point, [f32; 2], f32)) {
    let &([x, y, z], [dx, dz], half) = site;
    let count = (half * 8.).ceil() as u32;
    for lateral in [-1.8, 0., 1.8] {
        let p = |s: f32, up: f32| {
            [
                x + s * dx + lateral * dz,
                y + up - LIFT,
                z + s * dz - lateral * dx,
            ]
        };
        for i in 0..=count {
            let s = half * (2. * i as f32 / count as f32 - 1.);
            let (a, b) = (p(s, 1.5), p(s, -1.));
            let near = detail(world, a, b);
            assert_eq!(
                near.map(|h| h.role),
                Some(DECK),
                "no deck at {a:?} {near:?}"
            );
            for hit in [near, probe(far, a, b)] {
                assert!(
                    hit.is_some_and(|h| (h.metres - 1.5).abs() < 0.65),
                    "bad height at {a:?} {hit:?}"
                );
            }
        }
        let (a, b) = (p(-half, 1.2), p(half, 1.2));
        for hit in [detail(world, a, b), probe(far, a, b)] {
            assert!(hit.is_none(), "blocked channel {a:?} {b:?} {hit:?}");
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn town_channels_have_three_clear_paths() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let root = Path::new(&dir);
    for variant in ["exact_zstd", "zstd"] {
        let path = root.join(variant).join("rondo/overview.ktile");
        let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
        let mut world = World::open(Source::new(root, "rondo", variant), BUDGET).unwrap();
        for site in CHANNELS {
            channel(&mut world, &far, site);
        }
    }
}
