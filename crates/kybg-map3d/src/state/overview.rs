use map3d_core::{Cell, Tile};
use std::{collections::BTreeMap, ops::Range};

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct OverviewSpan {
    pub cell: Option<Cell>,
    pub triangles: Range<usize>,
}

pub fn span_cell(name: &str) -> Option<Cell> {
    let rest = name
        .strip_prefix("Low_")
        .or_else(|| name.strip_prefix("City_"))
        .or_else(|| name.strip_prefix("Water_"))?;
    let (x, z) = rest.split_once('_')?;
    Some(Cell(x.parse().ok()?, z.parse().ok()?))
}

pub fn overview_spans(tile: &Tile) -> Vec<OverviewSpan> {
    tile.spans()
        .iter()
        .map(|s| OverviewSpan {
            cell: span_cell(&s.name),
            triangles: s.triangles.clone(),
        })
        .collect()
}

pub fn overview_runs(spans: &[OverviewSpan], active: &BTreeMap<Cell, u64>) -> Vec<Range<usize>> {
    let mut runs: Vec<Range<usize>> = Vec::new();
    for span in spans {
        if span.cell.is_some_and(|c| active.contains_key(&c)) {
            continue;
        }
        if let Some(last) = runs.last_mut()
            && last.end == span.triangles.start
        {
            last.end = span.triangles.end;
        } else {
            runs.push(span.triangles.clone());
        }
    }
    runs
}

#[cfg(test)]
mod tests {
    use super::*;

    const WALL: &[u8] = &[
        75, 84, 76, 49, 1, 0, 1, 0, 114, 0, 0, 0, 48, 0, 0, 0, 246, 22, 192, 101, 0, 0, 0, 0, 120,
        156, 99, 96, 64, 0, 70, 32, 102, 134, 210, 48, 140, 14, 46, 176, 195, 232, 5, 252, 48, 62,
        136, 245, 191, 1, 4, 17, 230, 128, 240, 255, 255, 140, 40, 102, 178, 48, 148, 39, 230, 228,
        0, 0, 188, 142, 12, 34,
    ];

    #[test]
    fn overview_span_parsing_and_run_coalescing() {
        assert_eq!(Some(Cell(12, 3)), span_cell("Low_12_3"));
        assert_eq!(Some(Cell(0, 31)), span_cell("City_0_31"));
        assert_eq!(Some(Cell(5, 9)), span_cell("Water_5_9"));
        assert_eq!(None, span_cell("Ground"));
        assert_eq!(None, span_cell("Low_12"));
        assert_eq!(None, span_cell("Low_a_3"));

        let tile = Tile::decode(WALL).unwrap();
        assert_eq!(
            vec![OverviewSpan {
                cell: None,
                triangles: 0..1,
            }],
            overview_spans(&tile),
        );

        let spans = [
            OverviewSpan {
                cell: Some(Cell(0, 0)),
                triangles: 0..10,
            },
            OverviewSpan {
                cell: Some(Cell(0, 1)),
                triangles: 10..25,
            },
            OverviewSpan {
                cell: Some(Cell(0, 2)),
                triangles: 25..40,
            },
            OverviewSpan {
                cell: Some(Cell(0, 3)),
                triangles: 40..55,
            },
            OverviewSpan {
                cell: None,
                triangles: 55..60,
            },
        ];
        let mut active = BTreeMap::new();
        active.insert(Cell(0, 2), 1);
        assert_eq!(vec![0..25, 40..60], overview_runs(&spans, &active));
        active.insert(Cell(0, 0), 2);
        active.insert(Cell(0, 1), 3);
        active.insert(Cell(0, 3), 4);
        assert_eq!(vec![55..60], overview_runs(&spans, &active));
    }
}
