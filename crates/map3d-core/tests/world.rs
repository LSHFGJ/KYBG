mod support;
use map3d_core::{Cell, Error, Query, Source, World, WorldRay, WorldResult};
use serde_json::json;
use std::{fs, path::PathBuf};
use support::{packet, wall};

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        let name = format!(
            ".map-test-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        );
        let fixture = Self(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(name));
        fs::create_dir(&fixture.0).unwrap();
        let folder = fixture.0.join("packed/island");
        fs::create_dir_all(&folder).unwrap();
        let mut tiles = Vec::new();
        for x in 0..5 {
            let east = x as f32 * 256. - 128.;
            let origin = [east, 0., 0.];
            let name = format!("{x}_0.ktile");
            tiles.push(json!({"name":format!("island/{name}"),"origin":origin,
                "bounds":[east+2.,0.,0.,east+2.,4.,4.]}));
            fs::write(folder.join(name), packet(&wall(origin, 1), 1)).unwrap();
        }
        fs::write(
            fixture.0.join("packing.json"),
            json!({"tiles":tiles}).to_string(),
        )
        .unwrap();
        fixture
    }

    fn open(&self, budget: usize) -> World {
        World::open(Source::new(&self.0, "island", "packed"), budget).unwrap()
    }

    fn named(map: &str) -> Self {
        let name = format!(
            ".map-test-{map}-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        );
        let fixture = Self(PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(name));
        let folder = fixture.0.join(format!("packed/{map}"));
        fs::create_dir_all(&folder).unwrap();
        let origin = [0., 0., 0.];
        fs::write(folder.join("0_0.ktile"), packet(&wall(origin, 1), 1)).unwrap();
        let rows = json!({"tiles": [{"name": format!("{map}/0_0.ktile"), "origin": origin, "bounds": [2,0,0,2,4,4]}]});
        fs::write(fixture.0.join("packing.json"), rows.to_string()).unwrap();
        fixture
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn ray() -> WorldRay {
    WorldRay {
        from: [-127., 0., 1.],
        to: [400., 0., 1.],
        query: Query::default(),
    }
}

#[test]
fn strict_coverage_even_past_nearest_hit_or_high_above() {
    let fixture = Fixture::new();
    let mut world = fixture.open(1 << 20);
    let window = world.neighborhood([128., 1.], 3).unwrap();
    assert_eq!(3, window.resident);
    let WorldResult::Blocked(cell, hit) = world.query_ray_world(ray()) else {
        panic!()
    };
    assert_eq!(Cell(0, 0), cell);
    assert_eq!(1., hit.metres);
    assert_eq!(1, world.stats().traversals);
    assert!(world.evict(Cell(2, 0)));
    assert_eq!(
        WorldResult::Missing(Cell(2, 0)),
        world.query_ray_world(ray())
    );
    let mut high = ray();
    high.from[1] = 500.;
    high.to[1] = 500.;
    assert_eq!(
        WorldResult::Missing(Cell(2, 0)),
        world.query_ray_world(high)
    );
    world.load_tile(Cell(2, 0)).unwrap();
    assert_eq!(WorldResult::Clear, world.query_ray_world(high));
    world.clear();
    assert_eq!((0, 4), (world.stats().bytes, world.stats().queries));
}

#[test]
fn budget_pins_nearest_and_evicts_least_recent() {
    let fixture = Fixture::new();
    let mut probe = fixture.open(1 << 20);
    probe.load_tile(Cell(0, 0)).unwrap();
    let cost = probe.stats().bytes;
    let mut world = fixture.open(cost * 2);
    let window = world.neighborhood([384., 1.], 5).unwrap();
    assert_eq!((5, 2), (window.candidates, window.resident));
    assert!(world.mesh(Cell(2, 0)).is_some());
    assert!(world.mesh(Cell(1, 0)).is_some());
    world.load_tile(Cell(2, 0)).unwrap();
    world.load_tile(Cell(4, 0)).unwrap();
    assert!(world.mesh(Cell(1, 0)).is_none());
    assert_eq!(cost * 2, world.stats().peak);
    assert_eq!(1, world.stats().evictions);
    assert_eq!(
        Err(Error::Budget),
        fixture.open(cost - 1).load_tile(Cell(1, 0))
    );
    assert_eq!(Err(Error::Invalid), world.neighborhood([0.; 2], 4));
}

#[test]
fn neighborhood_supports_wider_streaming_windows() {
    let fixture = Fixture::new();
    let mut world = fixture.open(1 << 20);
    assert_eq!(Err(Error::Invalid), world.neighborhood([0.; 2], 4));
    assert_eq!(Err(Error::Invalid), world.neighborhood([0.; 2], 11));
    assert_eq!(5, world.neighborhood([384., 1.], 7).unwrap().candidates);
    assert_eq!(5, world.neighborhood([384., 1.], 9).unwrap().candidates);
}

#[test]
fn optional_overview_and_sea_levels() {
    let fixture = Fixture::new();
    let without = fixture.open(1 << 20);
    assert!(without.overview().is_none());

    let origin = [0., 0., 0.];
    fs::write(
        fixture.0.join("packed/island/overview.ktile"),
        packet(&wall(origin, 1), 1),
    )
    .unwrap();
    let mut with_overview = fixture.open(1 << 20);
    assert_eq!(Some(origin), with_overview.overview().map(|t| t.origin()));
    assert_eq!(0, with_overview.stats().bytes);
    with_overview.clear();
    assert!(with_overview.overview().is_some());

    for (slug, want) in [
        ("erangel", Some(-2.2)),
        ("miramar", Some(-15.0)),
        ("paramo", None),
        ("haven", Some(0.0)),
    ] {
        let map_fix = Fixture::named(slug);
        let world = World::open(Source::new(&map_fix.0, slug, "packed"), 1 << 20).unwrap();
        assert_eq!(want, world.sea_level(), "{slug}");
    }
}

#[test]
fn paths_cannot_escape_the_map() {
    let fixture = Fixture::new();
    for (name, variant) in [("../island", "packed"), ("island", ".."), ("a\\b", "exact")] {
        let source = Source::new(&fixture.0, name, variant);
        assert_eq!(Some(Error::Invalid), World::open(source, 0).err());
    }
    let rows = json!({"tiles":[{"name":"island/../0_0.ktile"}]});
    fs::write(fixture.0.join("packing.json"), rows.to_string()).unwrap();
    let source = Source::new(&fixture.0, "island", "packed");
    assert_eq!(Some(Error::Format), World::open(source, 0).err());
}

#[test]
fn optional_basemap_loads_without_touching_budget() {
    use ruzstd::encoding::{CompressionLevel, compress_to_vec};

    let fixture = Fixture::new();
    assert!(fixture.open(1 << 20).basemap().is_none());

    let raw = vec![0x3Cu8; 32 + 8 + 8 + 8];
    let zstd = compress_to_vec(raw.as_slice(), CompressionLevel::Fastest);
    let mut kbm = b"KBM1\x01\x00\x01\x00".to_vec();
    for w in [8u32, 8] {
        kbm.extend(w.to_le_bytes());
    }
    for s in [4u16, 2] {
        kbm.extend(s.to_le_bytes());
    }
    for w in [raw.len() as u32, zstd.len() as u32, crc32fast::hash(&raw)] {
        kbm.extend(w.to_le_bytes());
    }
    for f in [0f32, 0., 8160., 8160.] {
        kbm.extend(f.to_le_bytes());
    }
    kbm.extend(0u32.to_le_bytes());
    kbm.extend(zstd);

    fs::create_dir_all(fixture.0.join("basemaps")).unwrap();
    fs::write(fixture.0.join("basemaps/island.kbm"), kbm).unwrap();

    let mut world = fixture.open(1 << 20);
    let bm = world.basemap().expect("basemap loaded");
    assert_eq!((8, 8, 4), (bm.width(), bm.height(), bm.mip_levels()));
    assert_eq!([0., 0., 8160., 8160.], bm.bounds());
    assert_eq!(0, world.stats().bytes);
    world.clear();
    assert!(world.basemap().is_some());
}

#[test]
fn lazy_bvh_charges_only_traversed_cells_and_evicts_cleanly() {
    let fixture = Fixture::new();
    let mut world = fixture.open(1 << 20);
    assert_eq!(3, world.neighborhood([128., 1.], 3).unwrap().resident);
    let before = world.stats().bytes;
    let snap = world.snapshot();
    assert!(world.tile(Cell(0, 0)).is_some());
    assert!(snap.mesh(Cell(0, 0)).is_some());
    assert_eq!(before, world.stats().bytes);

    let WorldResult::Blocked(cell, _) = world.query_ray_world(ray()) else {
        panic!("expected hit on Cell(0, 0)");
    };
    assert_eq!(Cell(0, 0), cell);
    let after = world.stats().bytes;
    let tree = world.mesh(Cell(0, 0)).unwrap().tree_bytes();
    assert!(tree > 0);
    assert_eq!(before + tree, after);
    assert!(world.evict(Cell(0, 0)));
    world.clear();
    assert_eq!(0, world.stats().bytes);
}
