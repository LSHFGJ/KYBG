use super::*;

fn atlas() -> Atlas {
    Atlas {
        source: Source::new(Path::new("."), "demo", "packed"),
        cells: BTreeMap::new(),
        base: [-256., -256.],
        max: Cell(3, 3),
    }
}

fn exhaustive(atlas: &Atlas, ray: &Segment, ends: [Point; 2]) -> BTreeMap<Cell, f64> {
    let [a, b] = ends.map(|p| atlas.locate([p[0], p[2]]));
    let mut entries = BTreeMap::new();
    for x in a.0.min(b.0)..=a.0.max(b.0) {
        for z in a.1.min(b.1)..=a.1.max(b.1) {
            let cell = Cell(x, z);
            if let Some(t) = atlas.grid_entry(ray, cell) {
                entries.insert(cell, t);
            }
        }
    }
    entries
}

#[test]
fn grid_walk_matches_slab_scan_in_both_directions() {
    let atlas = atlas();
    let coords = [-256., -130., -0.001, 0., 0.001, 150., 255.99, 256., 650.];
    let points: Vec<_> = coords
        .iter()
        .flat_map(|&x| coords.map(|z| [x, 0., z]))
        .collect();
    for &from in &points {
        for &to in &points {
            let Some(ray) = Segment::eyes(from, to) else {
                continue;
            };
            let ends = [from, to];
            let expected = exhaustive(&atlas, &ray, ends);
            assert_eq!(expected, atlas.coverage(&ray, ends).unwrap(), "{ends:?}");
        }
    }
}

#[test]
fn bounds_can_pull_in_a_neighbour_and_sort_by_entry() {
    let mut atlas = atlas();
    atlas.cells.insert(
        Cell(2, 1),
        Meta {
            name: String::new(),
            origin: [384., 0., 128.],
            lo: [244., 1., 120.],
            hi: [280., 2., 150.],
        },
    );
    let ends = [[200., 0., 128.], [250., 0., 128.]];
    let ray = Segment::eyes(ends[0], ends[1]).unwrap();
    let cells = atlas.candidates(&ray, ends).unwrap();
    assert_eq!([(Cell(1, 1), 0.05), (Cell(2, 1), 44.)], cells.as_slice());
}
