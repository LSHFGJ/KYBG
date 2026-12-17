//! Exercise the actual rounded vertices, tile ownership and role assignments.
use super::{BUDGET, DECK, LIFT, detail};
use map3d_core::{Bvh, Point, Query, Segment, Source, Tile, World};
use std::{env, fs, path::Path};

const GROUND: u16 = 0;
const MASSING: u16 = 1;
const SLAB: u16 = 2;
const ROOF: u16 = 3;

fn surfaces(root: &Path, slug: &str, variant: &str) -> (World, Bvh) {
    let world = World::open(Source::new(root, slug, variant), BUDGET).unwrap();
    let path = root.join(variant).join(slug).join("overview.ktile");
    let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
    (world, far)
}

fn distant(far: &Bvh, from: Point, to: Point) -> Option<u16> {
    let origin = far.mesh().origin();
    let relative = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
    let segment = Segment::eyes(relative(from), relative(to)).unwrap();
    far.cast(&segment, Query::default()).map(|hit| hit.role)
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn caps_do_not_span_the_space_between_structures() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    // For each removed cap, require a nearby retained top at its own height.
    let sites = [
        ("deston", [3495.1, 12.48, 6836.29], [3507.7, 12.48, 6842.8]),
        ("erangel", [4666.2, 16.94, 6298.8], [4690.67, 8.25, 6308.4]),
        ("karakin", [490.5, 22.25, 722.1], [455.96, 22.21, 756.43]),
    ];
    for (slug, gap, top) in sites {
        for variant in ["exact_zstd", "zstd"] {
            let (mut world, far) = surfaces(Path::new(&dir), slug, variant);
            for ([x, y, z], expected) in [(gap, None), (top, Some(ROOF))] {
                let from = [x, y - LIFT + 0.6, z];
                let to = [x, y - LIFT - 0.6, z];
                let near = detail(&mut world, from, to);
                assert_eq!(near.map(|h| h.role), expected, "{slug} at {x}, {z}");
                assert_eq!(
                    distant(&far, from, to),
                    expected.map(|_| MASSING),
                    "{slug} overview at {x}, {z}"
                );
            }
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn the_sanhok_warehouse_floor_survives_the_roof_cutaway() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    for variant in ["exact_zstd", "zstd"] {
        let mut world =
            World::open(Source::new(Path::new(&dir), "sanhok", variant), BUDGET).unwrap();
        for (x, z, y) in [(1155., 3269., 7.14), (3273.4, 3520.3, 1.1)] {
            let p = |h: f32| [x, h - LIFT, z];
            let hit = detail(&mut world, p(y + 1.), p(y - 1.)).unwrap();
            assert_eq!((hit.role, hit.floor), (SLAB, 0));
            assert!((hit.metres - 1.).abs() < 0.05, "pad at {x}, {z}");
        }
    }
}

fn check_lane(world: &mut World, far: &Bvh, offset: f32) {
    let (dx, dz) = (0.446814, 0.894627);
    let mut last = None;
    for i in -200..=290 {
        let distance = i as f32 * 0.1;
        let x = 5443.8 + distance * dx + offset * dz;
        let z = 5022.34 + distance * dz - offset * dx;
        let point = |y: f32| [x, y - LIFT, z];
        let hit = detail(world, point(19.), point(15.)).unwrap();
        let level = 19. - hit.metres;
        assert!((16.0..17.1).contains(&level), "{x}, {z} at {level}");
        if let Some(previous) = last {
            let step: f32 = level - previous;
            assert!(step.abs() < 0.08, "step of {step} at {x}, {z}");
        }
        last = Some(level);
        // Include both bank seams. Terrain can be the upper surface there.
        if (-160..=250).contains(&i) {
            assert_eq!(hit.role, DECK, "missing deck at {x}, {z}");
            assert_eq!(distant(far, point(19.), point(15.)), Some(MASSING));
        } else {
            assert!(matches!(hit.role, GROUND | DECK));
        }
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn the_rondo_canal_deck_meets_both_banks_across_three_lanes() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    for variant in ["exact_zstd", "zstd"] {
        let (mut world, far) = surfaces(Path::new(&dir), "rondo", variant);
        for offset in [-3., 0., 3.] {
            check_lane(&mut world, &far, offset);
        }
    }
}
