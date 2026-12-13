mod support;
use map3d_core::{Bvh, Query, Segment, Tile};
use support::{packet, wall};

const ROLES: u32 = 12;
const VERTICES: u32 = 3 * ROLES;

fn corridor() -> Vec<u8> {
    let template = wall([0.; 3], 1);
    let mut data = template[..12].to_vec();
    for count in [1, VERTICES, ROLES, ROLES, ROLES] {
        data.extend(count.to_le_bytes());
    }
    data.extend([0; 16]);
    for role in 0..ROLES {
        let x = (ROLES - role) as u16 * 1000;
        for vertex in template[48..72].as_chunks::<8>().0 {
            data.extend(x.to_le_bytes());
            data.extend(&vertex[2..]);
        }
    }
    for _ in 0..VERTICES {
        data.extend(0x80ffu16.to_le_bytes());
    }
    for id in 0..VERTICES {
        data.extend(u32::from(id != 0).to_le_bytes());
    }
    for role in 0..ROLES {
        data.extend((-1i16).to_le_bytes());
        data.extend((role as u16).to_le_bytes());
        data.extend(&template[96..]);
    }
    data
}

#[test]
fn binned_splits_keep_every_role_and_span() {
    let data = packet(&corridor(), 2);
    let bvh = Bvh::new(Tile::decode(&data).unwrap());
    let ray = Segment::eyes([0., 0., 1.], [14., 0., 1.]).unwrap();
    assert_eq!(4., bvh.cast(&ray, Query::default()).unwrap().metres);
    for role in 0..ROLES {
        let hit = bvh
            .cast(
                &ray,
                Query {
                    roles: 1 << role,
                    floor: Some(-1),
                },
            )
            .unwrap();
        assert_eq!((role, role), (hit.triangle, hit.span));
        assert_eq!((ROLES - role) as f32, hit.metres);
        assert_eq!(role as u16, hit.role);
    }
}

#[test]
fn duplicate_unsorted_and_cross_span_data_are_rejected() {
    let data = corridor();
    let first_index = 48 + VERTICES as usize * 10;
    let first_batch = first_index + VERTICES as usize * 4;
    for (at, value) in [(first_index, 3), (first_batch + 2, 1), (first_batch + 2, 5)] {
        let mut bad = data.clone();
        bad[at] = value;
        assert!(Tile::decode(&packet(&bad, 1)).is_err());
    }
}
