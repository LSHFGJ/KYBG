use map3d_core::{Bvh, Hit, Point, Query, Segment, Source, Tile, World, WorldRay, WorldResult};
use std::{collections::BTreeSet, env, fs, path::Path};

const DECK: u16 = 8;
const LIFT: f32 = 1.4;
const TOLERANCE: f32 = 0.6;
const STEP: f32 = 0.25;
const BUDGET: usize = 256 << 20;

struct Road {
    name: &'static str,
    start: [f32; 2],
    end: [f32; 2],
    height: f32,
}

// Interior approach points in world metres. The damaged western span is
// sampled along its intact eastern lane. No player observations are required.
const ROADS: [Road; 10] = [
    Road {
        name: "Georgopol",
        start: [1625.5, 2260.],
        end: [1531., 2709.],
        height: 10.1,
    },
    Road {
        name: "West river",
        start: [2348., 2600.],
        end: [2310., 2657.],
        height: 9.75,
    },
    Road {
        name: "East river",
        start: [2759., 2649.],
        end: [2717., 2701.],
        height: 11.3,
    },
    Road {
        name: "Ruins",
        start: [3186., 2794.],
        end: [3247., 2833.],
        height: 7.,
    },
    Road {
        name: "Boatyard",
        start: [3430., 2947.],
        end: [3484., 2989.],
        height: 4.95,
    },
    Road {
        name: "West island",
        start: [3366., 5485.],
        end: [3712., 5897.],
        height: 14.25,
    },
    Road {
        name: "Rozhok",
        start: [4065., 2627.],
        end: [4087., 2702.],
        height: 9.,
    },
    Road {
        name: "School river",
        start: [4453., 2697.],
        end: [4460., 2779.],
        height: 10.1,
    },
    Road {
        name: "North river",
        start: [4648., 2382.],
        end: [4713., 2399.],
        height: 11.8,
    },
    Road {
        name: "East island",
        start: [5518., 5329.],
        end: [5518., 5791.],
        height: 13.45,
    },
];

fn detail(world: &mut World, from: Point, to: Point) -> Option<Hit> {
    let request = WorldRay {
        from,
        to,
        query: Query::default(),
    };
    let mut loaded = BTreeSet::new();
    loop {
        match world.query_ray_world(request) {
            WorldResult::Missing(cell) => {
                assert!(loaded.insert(cell), "probe exceeds cache budget");
                world.load_tile(cell).unwrap();
            }
            WorldResult::Blocked(_, hit) => return Some(hit),
            WorldResult::Clear => return None,
            WorldResult::Invalid => panic!("invalid probe at {from:?}"),
        }
    }
}

fn overview(far: &Bvh, from: Point, to: Point) -> bool {
    let origin = far.mesh().origin();
    let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
    let ray = Segment::eyes(local(from), local(to)).unwrap();
    far.cast(&ray, Query::default())
        .is_some_and(|hit| hit.role == 1 && (hit.metres - 2.).abs() < TOLERANCE)
}

fn check(world: &mut World, far: &Bvh, road: &Road) -> usize {
    let [x, z] = road.start;
    let [dx, dz] = [road.end[0] - x, road.end[1] - z];
    let count = (dx.hypot(dz) / STEP).ceil() as usize;
    let mut misses = [0; 2];
    for i in 0..=count {
        let t = i as f32 / count as f32;
        let p = |offset: f32| [x + t * dx, road.height + offset - LIFT, z + t * dz];
        let (from, to) = (p(2.), p(-2.));
        let deck = detail(world, from, to)
            .is_some_and(|hit| hit.role == DECK && (hit.metres - 2.).abs() < TOLERANCE);
        misses[0] += usize::from(!deck);
        misses[1] += usize::from(!overview(far, from, to));
    }
    println!(
        "{} · {} samples · misses (detail, overview) {misses:?}",
        road.name,
        count + 1
    );
    misses.iter().sum()
}

#[test]
#[ignore = "requires a local Erangel map preview from tools/mapbake"]
fn road_spans_connect_in_both_views() {
    let root = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let root = Path::new(&root);
    let mut failed = 0;
    for variant in ["exact_zstd", "zstd"] {
        println!("{variant}");
        let bytes = fs::read(root.join(variant).join("erangel/overview.ktile")).unwrap();
        let far = Bvh::new(Tile::decode(&bytes).unwrap());
        let mut world = World::open(Source::new(root, "erangel", variant), BUDGET).unwrap();
        for road in &ROADS {
            failed += check(&mut world, &far, road);
        }
    }
    assert_eq!(0, failed);
}

#[test]
#[ignore = "requires a local Erangel map preview from tools/mapbake"]
fn boatyard_halls_and_damaged_span_keep_their_openings() {
    let root = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let root = Path::new(&root);
    for variant in ["exact_zstd", "zstd"] {
        let mut world = World::open(Source::new(root, "erangel", variant), BUDGET).unwrap();
        // From inside each hall the first overhead surface must be its roof.
        for (x, z, peak) in [
            (3393.73, 3221.70, 15.48),
            (3421.60, 3245.14, 15.48),
            (3432.57, 3067.42, 10.97),
            (3496.08, 3261.76, 10.92),
            (3513.08, 3221.34, 10.92),
        ] {
            let p = |y: f32| [x, y - LIFT, z];
            let hit = detail(&mut world, p(2.), p(19.)).expect("missing roof");
            assert_eq!((hit.role, hit.floor), (3, 0), "at {x}, {z}");
            assert!((2. + hit.metres - peak).abs() < TOLERANCE);
        }
        // The intact lane is tested above. Don't pave over the adjacent gap.
        let gap = |y: f32| [3573.55, y - LIFT, 5755.15];
        assert!(detail(&mut world, gap(16.), gap(13.)).is_none());
    }
}
