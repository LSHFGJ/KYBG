//! Sample the separate roofs and the original gaps after native packing.
use super::{BUDGET, LIFT, detail};
use map3d_core::{Bvh, Point, Query, Segment, Source, Tile, World};
use std::{env, fs, path::Path};

struct Church {
    origin: Point,
    axis: [f32; 2],
}

struct Views {
    near: World,
    far: Bvh,
}

impl Church {
    fn point(&self, [east, south]: [f32; 2], height: f32) -> Point {
        let [x, y, z] = self.origin;
        let [a, b] = self.axis;
        [
            x + a * east - b * south,
            y + height - LIFT,
            z + b * east + a * south,
        ]
    }

    fn sample(&self, views: &mut Views, position: [f32; 2]) -> (f32, u16) {
        let start = self.point(position, 35.);
        let end = self.point(position, 0.);
        let near = detail(&mut views.near, start, end)
            .unwrap_or_else(|| panic!("missing detail {start:?}"));
        let center = views.far.mesh().origin();
        let local = |p: Point| std::array::from_fn(|i| p[i] - center[i]);
        let ray = Segment::eyes(local(start), local(end)).unwrap();
        let skyline = views
            .far
            .cast(&ray, Query::default())
            .unwrap_or_else(|| panic!("missing skyline {start:?}"));
        assert!(
            (near.metres - skyline.metres).abs() < 0.12,
            "mismatched views at {start:?}"
        );
        (35. - near.metres, near.role)
    }
}

#[test]
#[ignore = "requires a local ten-map preview from tools/mapbake"]
fn church_towers_do_not_cap_the_nave() {
    let dir = env::var_os("KYBG_MAP3D_DIR").unwrap();
    let root = Path::new(&dir);
    let churches = [
        Church {
            origin: [3009.67, 6.93, 3140.95],
            axis: [1., 0.],
        },
        Church {
            origin: [3835.26, -0.29, 1257.14],
            axis: [-0.866, 0.501],
        },
        Church {
            origin: [5489.91, 0.39, 2475.11],
            axis: [0., 1.],
        },
    ];
    for variant in ["exact_zstd", "zstd"] {
        let near = World::open(Source::new(root, "erangel", variant), BUDGET).unwrap();
        let bytes = fs::read(root.join(variant).join("erangel/overview.ktile")).unwrap();
        let far = Bvh::new(Tile::decode(&bytes).unwrap());
        let mut views = Views { near, far };
        for site in &churches {
            // The openings expose the ground floor. An extra plate or cap will intercept the ray.
            for (point, target, role) in [
                ([-9., 1.67], 8.19, 3),
                ([-16.08, 1.53], 27.82, 3),
                ([-4.38, -0.33], 0.95, 2),
                ([-4.75, 6.42], 0.95, 2),
                ([6.84, 4.93], 12.43, 2),
            ] {
                let (height, found) = site.sample(&mut views, point);
                assert_eq!(found, role, "{point:?} near {:?}", site.origin);
                assert!(
                    (height - target).abs() < 0.15,
                    "{height} at {point:?} near {:?}",
                    site.origin
                );
            }
        }
    }
}
