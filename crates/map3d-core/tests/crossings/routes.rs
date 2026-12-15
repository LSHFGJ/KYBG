// Regression anchors for the multi-cell structures in the local replay viewer.
// Points give east, south and deck height in metres, including changes in grade.
use super::{BUDGET, LIFT, Road, detail, overview};
use map3d_core::{Bvh, Point, Query, Segment, Source, Tile, World};
use std::{env, fs, path::Path};

pub(super) fn path(name: &'static str, points: &[[f32; 3]]) -> Vec<Road> {
    points
        .windows(2)
        .map(|pair| Road {
            name,
            start: [pair[0][0], pair[0][1]],
            end: [pair[1][0], pair[1][1]],
            height: [pair[0][2], pair[1][2]],
        })
        .collect()
}

fn taego() -> Vec<Road> {
    let mut roads = path(
        "West truss",
        &[
            [1787.45, 3670.57, 27.26],
            [1779.32, 3676.39, 29.89],
            [1758.98, 3690.92, 29.89],
            [1757.35, 3692.08, 28.85],
            [1419.70, 3933.37, 28.85],
            [1417.26, 3935.11, 29.71],
            [1398.55, 3948.49, 29.89],
            [1391.22, 3953.72, 27.93],
        ],
    );
    roads.extend(path(
        "East truss",
        &[
            [4281.55, 2717.64, 15.44],
            [4282.03, 2727.23, 17.24],
            [4283.16, 2750.20, 17.24],
            [4283.26, 2752.20, 16.20],
            [4296.86, 3027.86, 16.20],
            [4296.96, 3029.86, 17.05],
            [4298.10, 3052.83, 17.24],
            [4298.56, 3062.12, 15.70],
        ],
    ));
    roads.extend(path(
        "Short crossing",
        &[[5695., 4241.19, 5.49], [5801., 4241.19, 5.49]],
    ));
    roads.extend(path(
        "Medium crossing",
        &[
            [6071.62, 3306., 5.31],
            [6088.73, 3300.42, 5.74],
            [6199.96, 3264.13, 5.74],
            [6217.08, 3258.54, 5.52],
        ],
    ));
    roads.extend(taego_lower_roads());
    roads
}

fn taego_lower_roads() -> Vec<Road> {
    let mut roads = path(
        "Lower crossing",
        &[
            [1685.57, 3743.38, 8.25],
            [1673.97, 3751.67, 8.60],
            [1531.18, 3853.71, 8.60],
            [1516.04, 3864.53, 8.51],
        ],
    );
    roads.extend(path(
        "Lower junction",
        &[[1677.05, 3765.45, 8.50], [1661.94, 3744.29, 8.50]],
    ));
    roads
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn upper_piers_leave_the_lower_taego_crossing_open() {
    let root = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let root = Path::new(&root);
    for variant in ["exact_zstd", "zstd"] {
        let path = root.join(variant).join("taego/overview.ktile");
        let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
        let origin = far.mesh().origin();
        let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
        let mut world = World::open(Source::new(root, "taego", variant), BUDGET).unwrap();
        for side in [-1.8_f32, 0., 1.8] {
            let point = |x: f32, z: f32| [x - 0.5814 * side, 10.3 - LIFT, z - 0.8136 * side];
            let a = point(1685.57, 3743.38);
            let b = point(1516.04, 3864.53);
            let hit = detail(&mut world, a, b);
            assert!(hit.is_none(), "{variant} {side} m, blocked by {hit:?}");
            let ray = Segment::eyes(local(a), local(b)).unwrap();
            assert!(far.cast(&ray, Query::default()).is_none());
            // The retained transverse road passes under the long viaduct.
            // A continuous railing on the lower bridge would cut it in two.
            let across = |z: f32| {
                [
                    1669.49 - 0.8136 * side - 0.5814 * z,
                    9.5 - LIFT,
                    3754.87 + 0.5814 * side - 0.8136 * z,
                ]
            };
            let (a, b) = (across(-13.), across(13.));
            let hit = detail(&mut world, a, b);
            assert!(
                hit.is_none(),
                "{variant}: lower junction {side} blocked by {hit:?}"
            );
            let ray = Segment::eyes(local(a), local(b)).unwrap();
            assert!(far.cast(&ray, Query::default()).is_none());
        }
    }
}

fn city() -> Vec<Road> {
    path(
        "City bridge",
        &[
            [7128.00, 6356.76, 2.62],
            [7158.82, 6338.66, 5.62],
            [7451.94, 6166.60, 5.62],
            [7482.76, 6148.51, 2.98],
        ],
    )
}

fn western_crossings() -> Vec<Road> {
    let mut roads = path(
        "West viaduct",
        &[
            [2141.99, 6460.57, 12.60],
            [2143.58, 6461.15, 12.69],
            [2174.09, 6472.22, 14.43],
            [2418.43, 6560.86, 14.43],
            [2448.93, 6571.92, 13.03],
            [2450.53, 6572.50, 12.96],
        ],
    );
    roads.extend(path(
        "Village crossing",
        &[
            [2273.71, 3782.13, 3.19],
            [2269.56, 3797.58, 1.85],
            [2263.09, 3821.73, 1.85],
            [2256.62, 3845.88, 1.85],
            [2252.47, 3861.33, 1.41],
        ],
    ));
    roads
}

fn rondo() -> Vec<Road> {
    let mut roads = path(
        "East town",
        &[
            [6652.45, 3516.32, 2.48],
            [6658.37, 3529.01, 4.04],
            [6687.99, 3592.43, 4.04],
            [6693.91, 3605.12, 3.44],
        ],
    );
    roads.extend(path(
        "North town",
        &[
            [6321.08, 2649.77, 8.90],
            [6335.02, 2650.98, 9.04],
            [6404.76, 2657.08, 9.04],
            [6418.70, 2658.29, 10.61],
        ],
    ));
    roads.extend(path(
        "Narrow crossing",
        &[
            [3050.64, 3209.31, 1.59],
            [3043.64, 3221.43, 1.97],
            [3013.64, 3273.39, 1.97],
            [3006.64, 3285.51, 1.49],
        ],
    ));
    roads.extend(path(
        "Old crossing",
        &[
            [7851.59, 2571.82, 5.69],
            [7865.59, 2571.82, 5.81],
            [7905.59, 2571.82, 5.81],
            [7919.59, 2571.82, 6.276],
        ],
    ));
    roads.extend(city());
    roads.extend(western_crossings());
    roads
}

fn vikendi() -> Vec<Road> {
    let mut roads = path(
        "Lucerne south",
        &[[5780.54, 7009.74, 41.69], [5869.52, 7047.13, 41.59]],
    );
    roads.extend(path(
        "Lucerne north",
        &[[5792.74, 6967.52, 41.06], [5889.27, 6979.76, 41.08]],
    ));
    roads.extend(path(
        "Lucerne west",
        &[[5639.19, 6813.61, 37.89], [5700.43, 6795.39, 37.89]],
    ));
    roads.extend(path(
        "Lucerne short",
        &[[5872.85, 6670.37, 42.42], [5901.68, 6656.69, 42.57]],
    ));
    roads.extend(path(
        "Castle",
        &[[1594.68, 2818.22, 34.24], [1585.73, 2647.40, 34.24]],
    ));
    roads.extend(path(
        "Snow road north",
        &[[6993.06, 4882.45, 31.38], [6978.16, 4903.75, 30.97]],
    ));
    roads.extend(path(
        "Snow road south",
        &[[7041.90, 5086.39, 26.07], [7015.90, 5086.39, 26.10]],
    ));
    roads
}

fn deston() -> Vec<Road> {
    let mut roads = path(
        "Northern crossing",
        &[[5343.12, 1047.23, 6.27], [5414.60, 1084.34, 6.27]],
    );
    roads.extend(path(
        "Transition",
        &[[5279.20, 3994.59, 8.96], [5270.21, 3982.60, 8.96]],
    ));
    roads.extend(path(
        "Southern transition",
        &[[6337.10, 5512.10, 28.79], [6352.50, 5511.41, 28.79]],
    ));
    roads
}

pub(super) fn surveyed(slug: &str) -> Vec<Road> {
    match slug {
        "taego" => taego(),
        "rondo" => rondo(),
        "vikendi" => vikendi(),
        "deston" => deston(),
        _ => vec![],
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn stairs_join_the_lucerne_decks_in_both_views() {
    let root = env::var_os("KYBG_MAP3D_DIR").expect("set KYBG_MAP3D_DIR to the preview pack");
    let root = Path::new(&root);
    for variant in ["exact_zstd", "zstd"] {
        let path = root.join(variant).join("vikendi/overview.ktile");
        let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
        let mut world = World::open(Source::new(root, "vikendi", variant), BUDGET).unwrap();
        // Top step, bearing towards the bank, and rise per metre.
        for ([x, z, top], [dx, dz], pitch) in [
            ([5869.522, 7047.132, 41.59], [0.92191, 0.38740], 0.665),
            ([5639.1895, 6813.6113, 37.89], [-0.95847, 0.28519], 0.65),
            ([5700.426, 6795.3906, 37.89], [0.95847, -0.28519], 0.66),
        ] {
            for side in [-1., 0., 1.] {
                for offset in [-0.1_f32, 0., 0.003, 0.01, 0.1, 0.5, 1., 1.5] {
                    let slope = top - pitch * offset.max(0.);
                    let p = |dy| {
                        [
                            x + dx * offset - dz * side,
                            slope + dy - LIFT,
                            z + dz * offset + dx * side,
                        ]
                    };
                    let (from, to) = (p(2.), p(-2.));
                    let near = detail(&mut world, from, to).expect("missing landing");
                    assert!(
                        matches!(near.role, 4 | 8),
                        "wrong landing at {from:?} {near:?}"
                    );
                    assert!((near.metres - 2.).abs() < 0.24, "discontinuity at {from:?}");
                    assert!(
                        overview(&far, from, to),
                        "missing distant landing at {from:?}"
                    );
                }
            }
        }
    }
}
