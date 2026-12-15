use super::{BUDGET, LIFT, Road, detail, routes::path};
use map3d_core::{Bvh, Query, Segment, Source, Tile, World};
use std::{env, fs, path::Path};

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn the_rondo_bay_walks_leave_the_cross_street_open() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let root = Path::new(&dir);
    for variant in ["exact_zstd", "zstd"] {
        let mut world = World::open(Source::new(root, "rondo", variant), BUDGET).unwrap();
        let path = root.join(variant).join("rondo/overview.ktile");
        let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
        let origin = far.mesh().origin();
        // Probe across both pedestrian railings on the retained road at the south bank.
        for offset in [-0.7_f32, 0., 0.7] {
            let across = |z: f32| {
                [
                    6958.4 - 0.98651 * z - 0.16373 * offset,
                    5.8 - LIFT,
                    6236.62 - 0.16373 * z + 0.98651 * offset,
                ]
            };
            let (a, b) = (across(-13.), across(13.));
            let hit = detail(&mut world, a, b);
            assert!(hit.is_none(), "{variant} {offset} m blocked by {hit:?}");
            let local = |p: [f32; 3]| std::array::from_fn(|i| p[i] - origin[i]);
            let ray = Segment::eyes(local(a), local(b)).unwrap();
            assert!(far.cast(&ray, Query::default()).is_none());
        }
    }
}

fn rondo() -> Vec<Road> {
    let mut roads = path(
        "Riverside village",
        &[
            [6521.647, 3541.342, 2.10],
            [6520.61, 3545.20, 2.47],
            [6516.47, 3560.65, 2.47],
            [6512.33, 3576.10, 2.47],
            [6511.29, 3579.97, 2.57],
            [6510.25, 3583.83, 2.69],
            [6509.22, 3587.69, 2.78],
            [6508.186, 3591.549, 2.78],
        ],
    );
    roads.extend(path(
        "Northern cable bridge",
        &[
            [5339.43, 2339.77, 16.39],
            [5373.06, 2333.84, 16.52],
            [5747.19, 2267.88, 16.52],
            [5780.82, 2261.95, 15.08],
        ],
    ));
    roads.extend(path(
        "Wide north",
        &[[4523.87, 3379.33, 32.22], [4523.87, 3447.33, 32.22]],
    ));
    roads.extend(path(
        "Wide south",
        &[[4523.86, 3812.86, 32.22], [4523.86, 3744.86, 32.22]],
    ));
    roads.extend(construction());
    roads.extend(tributaries());
    roads.extend(village_intersections());
    roads
}

fn village_intersections() -> Vec<Road> {
    // Survey the open lane 2 m south of the shrubs. Keep the fence to the north.
    let mut roads = path(
        "Village junction",
        &[
            [6521.23, 3527.99, 2.15],
            [6524.71, 3528.29, 2.47],
            [6598.43, 3534.73, 2.56],
            [6599.93, 3534.86, 2.70],
        ],
    );
    roads.extend(path(
        "Waterfront intersection",
        &[
            [7017.59, 5880.00, 2.57],
            [7012.02, 5913.54, 5.22],
            [6955.04, 6256.84, 5.20],
            [6950.79, 6282.49, 2.52],
        ],
    ));
    roads
}

fn tributaries() -> Vec<Road> {
    // Three tracks across each diagonal exit, including its narrower bank.
    let mut roads = Vec::new();
    for (a, b) in [
        ([4544.834, 3433.349], [4547.356, 3447.628]),
        ([4542.47, 3433.766], [4544.714, 3446.47]),
        ([4540.107, 3434.184], [4542.072, 3445.311]),
        ([4544.824, 3758.841], [4547.346, 3744.562]),
        ([4542.46, 3758.424], [4544.704, 3745.72]),
        ([4540.097, 3758.006], [4542.062, 3746.879]),
    ] {
        roads.push(Road {
            name: "Wide exit",
            start: a,
            end: b,
            height: [32.28; 2],
        });
    }
    roads.extend(path(
        "West canal",
        &[[6415.661, 3432.454, 3.37], [6398.579, 3444.426, 3.37]],
    ));
    roads.extend(path(
        "East canal",
        &[[6496.003, 3377.835, 2.68], [6477.517, 3389.925, 2.68]],
    ));
    roads.extend(path(
        "Canal bend",
        &[
            [4436.84, 3286.70, 32.28],
            [4429.41, 3288.69, 32.28],
            [4423.98, 3294.13, 32.28],
        ],
    ));
    roads.extend(path(
        "East path",
        &[
            [4448.75, 1729.98, 7.61],
            [4446.54, 1726.82, 9.59],
            [4429.34, 1702.25, 9.59],
            [4424.75, 1695.69, 9.07],
            [4401.81, 1662.93, 9.07],
            [4397.22, 1656.37, 9.59],
            [4380.02, 1631.80, 9.59],
            [4377.81, 1628.64, 8.17],
        ],
    ));
    roads
}

fn construction() -> Vec<Road> {
    let mut roads = path(
        "Rondo coastal viaduct",
        &[[6527.42, 5446.30, 5.67], [6155.02, 5481.20, 5.67]],
    );
    roads.extend(path(
        "Rondo northern viaduct",
        &[[6888.72, 254.96, 15.91], [7058.44, 267.02, 15.91]],
    ));
    roads.extend(path(
        "Rondo short viaduct",
        &[[4599.88, 6360.60, 57.27], [4606.30, 6282.80, 57.27]],
    ));
    roads
}

fn castles() -> Vec<Road> {
    let mut roads = path(
        "Castle east",
        &[[3245., 1317.40, 34.24], [3462., 1306.04, 34.24]],
    );
    roads.extend(path(
        "Southern gate",
        &[[5212.27, 5265.62, 53.13], [5298.95, 5250.34, 53.13]],
    ));
    roads.extend(path(
        "Eastern gate",
        &[[5413.21, 4966.22, 52.27], [5405.55, 4878.56, 52.27]],
    ));
    roads.extend(path(
        "Warehouse road",
        &[
            [2421.46, 6395.99, 46.90],
            [2411.66, 6414.19, 46.85],
            [2401.86, 6432.39, 46.69],
        ],
    ));
    roads
}

pub(super) fn surveyed(slug: &str) -> Vec<Road> {
    match slug {
        "taego" => path(
            "Unfinished span",
            &[
                [3584.40, 3144.56, 19.43],
                [3599.26, 3149.18, 21.62],
                [3621.73, 3156.16, 21.62],
                [3623.64, 3156.76, 20.58],
                [3753.50, 3197.10, 20.58],
                [3755.41, 3197.70, 21.62],
                [3758.80, 3198.74, 21.62],
            ],
        ),
        "vikendi" => castles(),
        "rondo" => rondo(),
        _ => vec![],
    }
}

pub(super) fn bank(road: &Road, distance: f32, remaining: f32) -> bool {
    match road.name {
        "Wide north" | "Wide south" => distance.min(remaining) <= 3.,
        "Wide exit" => remaining <= 3.,
        "Snow road south" => remaining <= 1.6,
        _ => false,
    }
}

// At these approaches the deck is intentionally embedded in the bank.
// Require both surfaces locally, even if terrain wins the first ray.
pub(super) fn surface(
    role: u16,
    bank: bool,
    mut probe: impl FnMut(Query) -> Option<map3d_core::Hit>,
) -> bool {
    let Some(hit) = probe(Query::default()) else {
        return false;
    };
    if hit.role == role {
        return (hit.metres - 2.).abs() < super::TOLERANCE;
    }
    if !bank || hit.role != 0 || (hit.metres - 2.).abs() > 0.16 {
        return false;
    }
    let buried = Query {
        roles: 1 << role,
        floor: None,
    };
    probe(buried).is_some_and(|deck| {
        deck.role == role && (-0.001..=0.16).contains(&(deck.metres - hit.metres))
    })
}

#[test]
fn contact_requires_a_deck_just_below_the_bank() {
    let hit = |role, metres| map3d_core::Hit {
        role,
        metres,
        triangle: 0,
        floor: 0,
        span: 0,
    };
    let bank = |query: Query| {
        if query.roles == 1 << super::DECK {
            Some(hit(super::DECK, 2.05))
        } else {
            Some(hit(0, 1.96))
        }
    };
    assert!(surface(super::DECK, true, bank));
    assert!(!surface(super::DECK, false, bank));
    assert!(!surface(super::DECK, true, |_| Some(hit(0, 1.96))));
    assert!(!surface(1, true, |q| (q.roles != 2).then(|| hit(0, 2.))));
    assert!(!surface(1, true, |q| Some(if q.roles == 2 {
        hit(1, 2.4)
    } else {
        hit(0, 1.95)
    })));
    assert!(!surface(1, true, |q| Some(if q.roles == 2 {
        hit(1, 2.)
    } else {
        hit(6, 1.95)
    })));
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn the_unfinished_span_still_ends_before_the_gap() {
    let root = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let root = Path::new(&root);
    for variant in ["exact_zstd", "zstd"] {
        let mut world = World::open(Source::new(root, "taego", variant), BUDGET).unwrap();
        let bytes = fs::read(root.join(variant).join("taego/overview.ktile")).unwrap();
        let far = Bvh::new(Tile::decode(&bytes).unwrap());
        let origin = far.mesh().origin();
        // Two metres past the construction end, including the outer lanes.
        for offset in [-9., 0., 9.] {
            let point = |h| {
                [
                    3760.86 - offset * 0.2967,
                    h - LIFT,
                    3199.38 + offset * 0.955,
                ]
            };
            let (a, b) = (point(23.), point(19.));
            assert!(detail(&mut world, a, b).is_none());
            let local = |p: [f32; 3]| std::array::from_fn(|i| p[i] - origin[i]);
            let ray = Segment::eyes(local(a), local(b)).unwrap();
            assert!(far.cast(&ray, Query::default()).is_none());
        }
    }
}
