use map3d_core::{Bvh, Hit, Point, Query, Segment, Source, Tile, World, WorldRay, WorldResult};
use std::{collections::BTreeSet, env, fs, path::Path};

#[path = "crossings/approaches.rs"]
mod approaches;
#[path = "crossings/boardwalks.rs"]
mod boardwalks;
#[path = "crossings/buildings.rs"]
mod buildings;
#[path = "crossings/churches.rs"]
mod churches;
#[path = "crossings/junctions.rs"]
mod junctions;
#[path = "crossings/routes.rs"]
mod routes;
#[path = "crossings/sites.rs"]
mod sites;

const DECK: u16 = 8;
const LIFT: f32 = 1.4;
const TOLERANCE: f32 = 0.6;
const STEP: f32 = 0.25;
const BUDGET: usize = 256 << 20;

struct Road {
    name: &'static str,
    start: [f32; 2],
    end: [f32; 2],
    height: [f32; 2],
}

// Interior approach points in world metres. The damaged western span is
// sampled along its intact eastern lane. No player observations are required.
const ROADS: [Road; 11] = [
    Road {
        name: "Lighthouse causeway",
        start: [2644.93, 5799.],
        end: [2644.93, 5979.7],
        height: [4.72; 2],
    },
    Road {
        name: "Georgopol",
        start: [1625.5, 2260.],
        end: [1531., 2709.],
        height: [10.1; 2],
    },
    Road {
        name: "West river",
        start: [2348., 2600.],
        end: [2310., 2657.],
        height: [9.75; 2],
    },
    Road {
        name: "East river",
        start: [2759., 2649.],
        end: [2717., 2701.],
        height: [11.3; 2],
    },
    Road {
        name: "Ruins",
        start: [3186., 2794.],
        end: [3247., 2833.],
        height: [7.; 2],
    },
    Road {
        name: "Boatyard",
        start: [3430., 2947.],
        end: [3484., 2989.],
        height: [4.95; 2],
    },
    Road {
        name: "West island",
        start: [3366., 5485.],
        end: [3712., 5897.],
        height: [14.25; 2],
    },
    Road {
        name: "Rozhok",
        start: [4065., 2627.],
        end: [4087., 2702.],
        height: [9.; 2],
    },
    Road {
        name: "School river",
        start: [4453., 2697.],
        end: [4460., 2779.],
        height: [10.1; 2],
    },
    Road {
        name: "North river",
        start: [4648., 2382.],
        end: [4713., 2399.],
        height: [11.8; 2],
    },
    Road {
        name: "East island",
        start: [5518., 5329.],
        end: [5518., 5791.],
        height: [13.45; 2],
    },
];

fn detail(world: &mut World, from: Point, to: Point) -> Option<Hit> {
    cast(world, (from, to), Query::default())
}

fn cast(world: &mut World, (from, to): (Point, Point), query: Query) -> Option<Hit> {
    let request = WorldRay { from, to, query };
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
    skyline(far, (from, to), false)
}

fn skyline(far: &Bvh, (from, to): (Point, Point), bank: bool) -> bool {
    let origin = far.mesh().origin();
    let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
    let ray = Segment::eyes(local(from), local(to)).unwrap();
    approaches::surface(1, bank, |query| far.cast(&ray, query))
}

fn check(world: &mut World, far: &Bvh, road: &Road) -> usize {
    let [x, z] = road.start;
    let [dx, dz] = [road.end[0] - x, road.end[1] - z];
    let length = dx.hypot(dz);
    let count = (length / STEP).ceil() as usize;
    let mut misses = [0; 2];
    for i in 0..=count {
        let t = i as f32 / count as f32;
        let height = road.height[0] + (road.height[1] - road.height[0]) * t;
        let p = |offset: f32| [x + t * dx, height + offset - LIFT, z + t * dz];
        let (from, to) = (p(2.), p(-2.));
        // A placed vehicle can cover a complete deck. Test its surface
        // separately on the two Miramar centres with parked trucks.
        let bank = approaches::bank(road, length * t, length * (1. - t));
        let deck = approaches::surface(DECK, bank, |mut query| {
            if road.name == "Miramar truck" {
                query.roles = 1 << DECK;
            }
            cast(world, (from, to), query)
        });
        if !deck && misses[0] < 2 {
            eprintln!("deck failure {from:?} {:?}", detail(world, from, to));
        }
        misses[0] += usize::from(!deck);
        misses[1] += usize::from(!skyline(far, (from, to), bank));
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

// Extra segments follow the changes of grade between the truss and the bank.
// The sampled endpoints remain inside the road edges.
fn other_spans(slug: &str) -> Vec<Road> {
    let lane = |start, end, height| Road {
        name: "crossing",
        start,
        end,
        height,
    };
    match slug {
        "sanhok" => vec![
            lane([1738.47, 1275.41], [1538.50, 1257.93], [10.30; 2]),
            lane([1049.70, 2472.83], [915.61, 2240.69], [9.60; 2]),
            lane([1777.50, 1847.09], [1588.69, 1778.90], [7.15; 2]),
            lane([1662.05, 2550.94], [1771.06, 2474.56], [9.35; 2]),
            lane([2453.25, 3187.78], [2339.78, 3257.35], [8.76; 2]),
        ],
        "miramar" => vec![
            Road {
                name: "Miramar truck",
                ..lane([1378.60, 6400.4], [1349.895, 5887.437], [29.95; 2])
            },
            lane([1349.895, 5887.437], [1348.84, 5868.634], [29.95, 24.10]),
            lane([2558.714, 6977.226], [2556.556, 7183.174], [-8.84; 2]),
            lane([2556.556, 7183.174], [2556.349, 7202.014], [-8.84, -10.62]),
            lane([2558.714, 6977.226], [2558.921, 6958.386], [-8.84, -9.48]),
            Road {
                name: "Miramar truck",
                ..lane([3636.982, 6792.941], [3653.268, 7134.059], [3.36; 2])
            },
            lane([3636.982, 6792.941], [3636.077, 6774.119], [3.36, 4.25]),
            lane([3653.268, 7134.059], [3654.173, 7152.881], [3.36, -1.65]),
        ],
        "rondo" => vec![
            lane([3115.91, 7279.22], [2617.56, 7545.08], [24.87, 24.71]),
            lane([2617.56, 7545.08], [2612.6, 7547.70], [24.71, 24.2]),
        ],
        "taego" => vec![lane([5846.87, 1738.52], [5346.45, 1738.52], [16.19; 2])],
        "vikendi" => vec![
            lane([1864.16, 3500.96], [1897.20, 3509.82], [51.59, 51.49]),
            lane([2162.02, 6301.44], [2132.26, 6318.34], [47.84, 47.66]),
            lane([2200.90, 6372.80], [2206.56, 6406.54], [48.63, 47.05]),
            lane([5728.44, 7027.99], [5716.88, 7060.21], [40.67, 39.79]),
            lane([5963.47, 6722.01], [5996.03, 6711.51], [37.23, 38.12]),
            lane([5549.0, 7021.28], [5586.5, 7021.28], [37.60, 38.50]),
        ],
        "deston" => vec![],
        _ => panic!("unexpected map {slug}"),
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn atlas_crossings_connect_in_both_views() {
    let root = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let root = Path::new(&root);
    let mut failed = 0;
    for slug in ["sanhok", "miramar", "rondo", "taego", "vikendi", "deston"] {
        for variant in ["exact_zstd", "zstd"] {
            let bytes = fs::read(root.join(variant).join(slug).join("overview.ktile")).unwrap();
            let far = Bvh::new(Tile::decode(&bytes).unwrap());
            let mut world = World::open(Source::new(root, slug, variant), BUDGET).unwrap();
            for road in other_spans(slug)
                .into_iter()
                .chain(routes::surveyed(slug))
                .chain(approaches::surveyed(slug))
            {
                print!("{slug} {variant} {:?} ", road.start);
                failed += check(&mut world, &far, &road);
            }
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
