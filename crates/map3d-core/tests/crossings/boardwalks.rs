//! Exercise serialized detail and city meshes, including panels repaired after their neighbours.
use super::{BUDGET, DECK, LIFT, cast};
use map3d_core::{Bvh, Point, Query, Segment, Source, Tile, World};
use std::{env, fs, path::Path};

const MASSING: u16 = 1;

fn visit(slug: &str, test: impl Fn(&mut World, &Bvh)) {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let root = Path::new(&dir);
    for variant in ["exact_zstd", "zstd"] {
        let mut near = World::open(Source::new(root, slug, variant), BUDGET).unwrap();
        let path = root.join(variant).join(slug).join("overview.ktile");
        let far = Bvh::new(Tile::decode(&fs::read(path).unwrap()).unwrap());
        test(&mut near, &far);
    }
}

fn surface((near, far): (&mut World, &Bvh), point: Point, role: u16) {
    let [x, y, z] = point;
    let ray = ([x, y + 0.4 - LIFT, z], [x, y - 0.4 - LIFT, z]);
    let query = |id: u16| Query {
        roles: 1 << id,
        floor: None,
    };
    let origin = far.mesh().origin();
    let translate = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
    let short = Segment::eyes(translate(ray.0), translate(ray.1)).unwrap();
    for (view, hit) in [
        ("detail", cast(near, ray, query(role))),
        ("overview", far.cast(&short, query(MASSING))),
    ] {
        let hit = hit.unwrap_or_else(|| panic!("missing {view} surface at {point:?}"));
        assert!((hit.metres - 0.4).abs() < 0.12, "{view} {point:?} {hit:?}");
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn winter_boards_touch_the_repaired_approach_in_both_views() {
    visit("vikendi", |world, far| {
        for p in [
            [793.1, 0.2, 4900.15],
            [791.9, 0.33, 4905.2],
            [790.2, 0.89, 4912.5],
            [6971.75, 31.4, 4872.09],
            [6975.63, 31.4, 4876.02],
            [6979.79, 31.4, 4879.69],
            [6963.34, 31.4, 4888.49],
            [6974.83, 31.4, 4894.8],
            [6992.77, 31.4, 4907.54],
            [6998.09, 31.4, 4892.14],
            [6997.07, 31.4, 4910.95],
            [7001.32, 31.4, 4914.46],
            [7005.49, 31.4, 4918.03],
            [6990.6, 29.6, 5118.07],
            [7006.47, 29.6, 5109.39],
            [6995.96, 29.6, 5111.69],
            [7014.32, 29.6, 5112.43],
            [7020.93, 29.79, 5117.87],
            [7026.37, 30.15, 5124.41],
        ] {
            surface((world, far), p, DECK);
        }
    });
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn deston_roads_follow_the_lower_approach_and_preserve_the_ledge() {
    visit("deston", |world, far| {
        for p in [
            [6194.5, 5.1, 4412.],
            [6194.5, 5.1, 4408.],
            [5592., 17.5, 3375.],
            [5593., 17.5, 3378.],
            [5594.26, 17.5, 3381.],
            [3146., 32.1, 3845.74],
            [3152., 24.35, 3843.5],
            [3163., 24.35, 3839.],
            [3167., 24.35, 3837.],
            [6797.3, 4.45, 4313.6],
            [6805., 5., 4311.],
            [6840., 5., 4302.],
            [6859., 5., 4297.],
            [6868., 21.2, 4295.],
        ] {
            surface((world, far), p, DECK);
        }
    });
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn scaled_bridge_meets_both_landings_across_the_full_route() {
    visit("rondo", |world, far| {
        let [dx, dz] = [0.195, -0.853];
        for lateral in [-5., 0., 5.] {
            for station in 0..=320 {
                let along = station as f32 * 0.25;
                let x = 2976.83 + dx * along - dz * lateral;
                let z = 2059.3 + dz * along + dx * lateral;
                surface((world, far), [x, 5.29, z], DECK);
            }
        }
        for p in [
            [2968.69, 6.30, 2075.26],
            [2972.96, 6.33, 2076.23],
            [2977.22, 6.42, 2077.21],
            [2992.04, 4.65, 1973.15],
            [2996.30, 4.66, 1974.13],
            [3000.57, 4.67, 1975.10],
        ] {
            surface((world, far), p, DECK);
        }
    });
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn garden_bridges_and_gym_roofs_survive_packing() {
    visit("rondo", |world, far| {
        for p in [
            [6512.66, 2.31, 3423.78],
            [3872.46, 10.44, 940.05],
            [3887.03, 10.18, 846.99],
            [3935.05, 10.21, 879.36],
            [3999.09, 10.12, 834.89],
            [3823.99, 10.15, 867.78],
            [5877.13, 1.75, 1569.68],
            [2503.93, 1.35, 3922.82],
            [2701.82, 0.46, 5771.52],
        ] {
            surface((world, far), p, DECK);
        }
        const ROOF: u16 = 3;
        for p in [[2757.11, 18.72, 2685.46], [3875.96, 25.85, 3169.98]] {
            surface((world, far), p, ROOF);
        }
    });
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn old_bridge_has_lateral_supports_and_an_open_central_channel() {
    visit("rondo", |world, far| {
        let shift = |x: f32, z: f32| {
            let scale = std::f32::consts::FRAC_1_SQRT_2;
            [
                2581.26 + (x + z) * scale,
                4.1 - LIFT,
                2614.67 + (z - x) * scale,
            ]
        };
        let origin = far.mesh().origin();
        let local = |p: Point| std::array::from_fn(|i| p[i] - origin[i]);
        for station in [-7.16, -3.355, 0., 3.355, 7.16] {
            let (a, b) = (shift(-4., station), shift(4., station));
            let ray = Segment::eyes(local(a), local(b)).unwrap();
            let hit = cast(world, (a, b), Query::default());
            let city = far.cast(&ray, Query::default());
            for block in [hit, city] {
                assert_eq!(block.is_some(), station != 0., "station {station} m");
            }
        }
    });
}
