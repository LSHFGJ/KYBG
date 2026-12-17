use map3d_core::{Cell, FLOOR_UNLEVELLED, Point, Source, Tile, World};
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet};
use std::{env, fs, path::Path};

const VARIANTS: [&str; 2] = ["exact_zstd", "zstd"];
const MAPS: [&str; 10] = [
    "deston", "erangel", "haven", "karakin", "miramar", "paramo", "rondo", "sanhok", "taego",
    "vikendi",
];
const OPTIONAL_DATASET: &str = "m3-fixed";
const TILE_SIDE_M: f32 = 256.0;
const MAX_GRID: i32 = 4096;
const ROLE_COUNT: u16 = 12;
const ROLE_GROUND: u16 = 0;
const ROLE_WALL: u16 = 1;
const WORLD_BUDGET_BYTES: usize = 128 << 20;
const BOUNDS_SLACK_M: f32 = 0.002;
const OVERVIEW_FILE: &str = "overview.ktile";

type Res<T> = Result<T, String>;

struct Row {
    name: String,
    origin: Point,
    bounds: [f32; 6],
}

type MapTiles = BTreeMap<Cell, Row>;

fn parse_nums<const N: usize>(value: &Value, label: &str) -> Res<[f32; N]> {
    let arr = value.as_array().ok_or_else(|| format!("{label}: !arr"))?;
    if arr.len() != N {
        return Err(format!("{label}: len {} != {N}", arr.len()));
    }
    let mut out = [0.0f32; N];
    for (dst, src) in out.iter_mut().zip(arr) {
        let v = src.as_f64().ok_or_else(|| format!("{label}: !num"))? as f32;
        if !v.is_finite() {
            return Err(format!("{label}: non-finite"));
        }
        *dst = v;
    }
    Ok(out)
}

fn parse_cell(stem: &str, label: &str) -> Res<Cell> {
    let (xs, zs) = stem
        .split_once('_')
        .ok_or_else(|| format!("{label}: cell"))?;
    let axis = |s: &str| {
        s.parse::<i32>()
            .ok()
            .filter(|v| (0..MAX_GRID).contains(v))
            .ok_or_else(|| format!("{label}: {s}"))
    };
    let cell = Cell(axis(xs)?, axis(zs)?);
    if format!("{}_{}", cell.0, cell.1) != stem {
        return Err(format!("{label}: non-canonical {stem}"));
    }
    Ok(cell)
}

fn parse_row(row: &Value, seen: &mut BTreeSet<String>) -> Res<Option<(String, Cell, Row)>> {
    let name = row["name"].as_str().ok_or("row missing name")?;
    if !seen.insert(name.to_owned()) {
        return Err(format!("duplicate manifest name: {name}"));
    }
    let (slug, file) = name
        .split_once('/')
        .ok_or_else(|| format!("{name}: !'/'"))?;
    if row["slug"].as_str().is_some_and(|tag| tag != slug) {
        return Err(format!("{name}: slug mismatch"));
    }
    let origin: Point = parse_nums(&row["origin"], name)?;
    let bounds: [f32; 6] = parse_nums(&row["bounds"], name)?;
    if (0..3).any(|i| bounds[i] > bounds[i + 3]) {
        return Err(format!("{name}: inverted bounds"));
    }
    if slug == OPTIONAL_DATASET {
        return Ok(None);
    }
    if !MAPS.contains(&slug) {
        return Err(format!("{name}: unexpected slug {slug}"));
    }
    let stem = file
        .strip_suffix(".ktile")
        .ok_or_else(|| format!("{name}: !ktile"))?;
    let cell = parse_cell(stem, name)?;
    let item = Row {
        name: name.into(),
        origin,
        bounds,
    };
    Ok(Some((slug.into(), cell, item)))
}

fn load_manifests(root: &Path) -> Res<BTreeMap<String, MapTiles>> {
    let bytes = fs::read(root.join("packing.json")).map_err(|e| format!("packing.json: {e}"))?;
    let doc: Value = serde_json::from_slice(&bytes).map_err(|e| format!("packing.json: {e}"))?;
    let rows = doc["tiles"]
        .as_array()
        .ok_or("packing.json missing tiles")?;
    let (mut seen, mut bases, mut maps) = (BTreeSet::new(), BTreeMap::new(), BTreeMap::new());
    for row in rows {
        let Some((slug, cell, item)) = parse_row(row, &mut seen)? else {
            continue;
        };
        let [ox, _, oz] = item.origin;
        let base = [
            ox - TILE_SIDE_M * (0.5 + cell.0 as f32),
            oz - TILE_SIDE_M * (0.5 + cell.1 as f32),
        ];
        if *bases.entry(slug.clone()).or_insert(base) != base {
            return Err(format!("{}: origin {:?} off-grid", item.name, item.origin));
        }
        let tiles: &mut MapTiles = maps.entry(slug).or_default();
        if tiles.insert(cell, item).is_some() {
            return Err(format!("duplicate cell {cell:?}"));
        }
    }
    for slug in MAPS {
        if maps.get(slug).is_none_or(BTreeMap::is_empty) {
            return Err(format!("packing.json missing/empty map {slug}"));
        }
    }
    Ok(maps)
}

fn check_tile_structure(tile: &Tile, label: &str) -> Res<()> {
    let fin = |vals: &[f32]| vals.iter().all(|v| v.is_finite());
    let ok = fin(&tile.origin())
        && tile.pages().iter().all(|p| fin(p))
        && tile.positions().iter().all(|p| fin(p))
        && tile
            .lines()
            .iter()
            .all(|l| l.positions.iter().all(|p| fin(p)));
    if !ok || tile.batches().is_empty() || tile.spans().is_empty() {
        return Err(format!("{label}: non-finite coord or empty batches/spans"));
    }
    let (mut tri_end, mut span_end, mut prev) = (0usize, 0usize, None::<(i16, u16)>);
    for (idx, b) in tile.batches().iter().enumerate() {
        let key = (b.floor, b.role);
        let range_ok = b.triangles.start == tri_end
            && b.spans.start == span_end
            && !b.triangles.is_empty()
            && !b.spans.is_empty();
        let spans_ok = tile.spans()[b.spans.clone()].iter().all(|s| s.batch == idx);
        if b.role >= ROLE_COUNT || prev.is_some_and(|p| p >= key) || !range_ok || !spans_ok {
            return Err(format!("{label}: invalid batch {key:?}"));
        }
        (tri_end, span_end, prev) = (b.triangles.end, b.spans.end, Some(key));
    }
    if tri_end != tile.indices().len() || span_end != tile.spans().len() {
        return Err(format!("{label}: batch totals mismatch"));
    }
    Ok(())
}

fn check_variant_parity(exact: &Tile, zstd: &Tile, label: &str) -> Res<()> {
    let geom_ok = exact.origin() == zstd.origin()
        && exact.positions().len() == zstd.positions().len()
        && exact.indices() == zstd.indices();
    let batch_ok = exact.batches().len() == zstd.batches().len()
        && exact.batches().iter().zip(zstd.batches()).all(|(e, z)| {
            (e.floor, e.role, &e.triangles, &e.spans) == (z.floor, z.role, &z.triangles, &z.spans)
        });
    let span_ok = exact.spans().len() == zstd.spans().len()
        && exact.spans().iter().zip(zstd.spans()).all(|(e, z)| {
            (&e.name, e.batch, &e.vertices, &e.triangles)
                == (&z.name, z.batch, &z.vertices, &z.triangles)
        });
    if !geom_ok || !batch_ok || !span_ok {
        return Err(format!("{label}: variant mismatch"));
    }
    Ok(())
}

fn check_disk_entries(dir: &Path, expected: &MapTiles) -> Res<()> {
    let entries = fs::read_dir(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    let (mut seen, mut has_overview) = (BTreeSet::new(), false);
    for entry in entries {
        let path = entry.map_err(|e| format!("{}: {e}", dir.display()))?.path();
        let name = path.file_name().and_then(|s| s.to_str()).unwrap_or("");
        if path.is_dir() || name.is_empty() {
            return Err(format!("{}: bad entry {}", dir.display(), path.display()));
        }
        if name == OVERVIEW_FILE {
            has_overview = true;
            continue;
        }
        let stem = name
            .strip_suffix(".ktile")
            .ok_or_else(|| format!("{name}: !ktile"))?;
        let cell = parse_cell(stem, name)?;
        if !expected.contains_key(&cell) || !seen.insert(cell) {
            return Err(format!("{}: extra/dup tile {name}", dir.display()));
        }
    }
    if !has_overview || seen.len() != expected.len() {
        return Err(format!("{}: missing overview/tiles", dir.display()));
    }
    Ok(())
}

fn check_overview_tile(tile: &Tile, expected: &MapTiles, label: &str) -> Res<()> {
    check_tile_structure(tile, label)?;
    let mut seen = [BTreeSet::new(), BTreeSet::new()];
    for span in tile.spans() {
        let batch = &tile.batches()[span.batch];
        if batch.floor != FLOOR_UNLEVELLED {
            return Err(format!("{label}: overview floor {}", batch.floor));
        }
        let (role, rest) = if let Some(r) = span.name.strip_prefix("Low_") {
            (ROLE_GROUND, r)
        } else if let Some(r) = span.name.strip_prefix("City_") {
            (ROLE_WALL, r)
        } else {
            return Err(format!("{label}: bad span {}", span.name));
        };
        let cell = parse_cell(rest, &span.name)?;
        if batch.role != role || !expected.contains_key(&cell) {
            return Err(format!("{label}: invalid span {}", span.name));
        }
        if !seen[usize::from(role != ROLE_GROUND)].insert(cell) {
            return Err(format!("{label}: duplicate span {}", span.name));
        }
    }
    if seen[0].len() != expected.len() {
        return Err(format!("{label}: Low_ count != detail count"));
    }
    Ok(())
}

fn check_detail_pair(root: &Path, row: &Row) -> Res<()> {
    let decode = |v: &str| -> Res<Tile> {
        let bytes =
            fs::read(root.join(v).join(&row.name)).map_err(|e| format!("{v}/{}: {e}", row.name))?;
        Tile::decode(&bytes).map_err(|e| format!("{v}/{}: {e:?}", row.name))
    };
    let (exact, zstd) = (decode(VARIANTS[0])?, decode(VARIANTS[1])?);
    let src = exact.source_position(0);
    if src.is_none_or(|p| p.iter().any(|v| !v.is_finite())) || zstd.source_position(0).is_some() {
        return Err(format!("{}: source_position mismatch", row.name));
    }
    for (v, tile) in [(VARIANTS[0], &exact), (VARIANTS[1], &zstd)] {
        let label = format!("{v}/{}", row.name);
        if tile.origin() != row.origin {
            return Err(format!("{label}: origin mismatch"));
        }
        check_tile_structure(tile, &label)?;
        let ok =
            |i, w| w >= row.bounds[i] - BOUNDS_SLACK_M && w <= row.bounds[i + 3] + BOUNDS_SLACK_M;
        if tile
            .positions()
            .iter()
            .any(|p| !(0..3).all(|i| ok(i, p[i] + row.origin[i])))
        {
            return Err(format!("{label}: vertex outside bounds"));
        }
    }
    check_variant_parity(&exact, &zstd, &row.name)
}

fn check_map(root: &Path, slug: &str, expected: &MapTiles) -> Res<()> {
    let first = *expected.keys().next().ok_or("empty tile manifest")?;
    {
        let mut worlds = Vec::with_capacity(VARIANTS.len());
        for variant in VARIANTS {
            check_disk_entries(&root.join(variant).join(slug), expected)?;
            let mut world = World::open(Source::new(root, slug, variant), WORLD_BUDGET_BYTES)
                .map_err(|e| format!("{slug}/{variant}: World::open {e:?}"))?;
            let ov = world.overview().ok_or("missing overview")?;
            check_overview_tile(ov, expected, &format!("{slug}/{variant}/overview"))?;
            world
                .load_tile(first)
                .map_err(|e| format!("{slug}: {e:?}"))?;
            worlds.push(world);
        }
        let (ov0, ov1) = (worlds[0].overview().unwrap(), worlds[1].overview().unwrap());
        check_variant_parity(ov0, ov1, slug)?;
    }
    for row in expected.values() {
        check_detail_pair(root, row)?;
    }
    Ok(())
}

#[test]
#[ignore = "requires KYBG_MAP3D_DIR pointing to a 10-map pack"]
fn ten_map_pack_passes_integrity_checks() {
    let root = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR");
    let manifests = load_manifests(Path::new(&root)).unwrap_or_else(|e| panic!("{e}"));
    for slug in MAPS {
        check_map(Path::new(&root), slug, &manifests[slug]).unwrap_or_else(|e| panic!("{e}"));
        println!("{slug}: {} tiles + ov OK", manifests[slug].len());
    }
}
