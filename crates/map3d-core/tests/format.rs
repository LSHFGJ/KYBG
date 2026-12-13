mod support;
use map3d_core::{Bvh, Query, Segment, Tile};
use support::{packet, wall};

#[test]
fn both_codecs_recover_packed_geometry() {
    for codec in [1, 2] {
        let data = packet(&wall([1., 2., 3.], 2), codec);
        let tile = Tile::decode(&data).unwrap();
        assert_eq!([1., 2., 3.], tile.origin());
        assert_eq!([2., 4., 0.], tile.positions()[1]);
        assert_eq!([0, 1, 2], tile.indices()[1]);
        assert_eq!("wall", tile.spans()[0].name);
        assert!(tile.normal(0).unwrap()[0] > 0.99);
        assert_eq!(None, tile.source_position(0));
    }
}

#[test]
fn rejects_truncation_and_bad_headers() {
    for codec in [1, 2] {
        let data = packet(&wall([0.; 3], 2), codec);
        for len in 0..data.len() {
            assert!(Tile::decode(&data[..len]).is_err());
        }
        for index in [0, 4, 6, 8, 12, 16, 20, 24] {
            let mut damaged = data.clone();
            damaged[index] ^= 0x80;
            assert!(Tile::decode(&damaged).is_err());
        }
    }
}

#[test]
fn malformed_arrays_and_trailers_fail() {
    let data = wall([0.; 3], 1);
    for i in [
        12, 16, 20, 24, 28, 44, 49, 54, 78, 80, 94, 96, 100, 104, 108, 110,
    ] {
        let mut copy = data.clone();
        copy[i] = 255;
        assert!(Tile::decode(&packet(&copy, 1)).is_err(), "byte {i}");
    }
    for tag in [b"XOR1", b"SRC1", b"LIN1", b"junk"] {
        assert!(Tile::decode(&packet(&[data.as_slice(), tag].concat(), 1)).is_err());
    }
}

#[test]
fn exact_positions_and_auxiliary_lines_are_separate() {
    let mut data = wall([0.; 3], 1);
    let exact = 2.0001f32;
    data.extend(b"XOR1");
    for byte in (exact.to_bits() ^ 2f32.to_bits()).to_le_bytes() {
        data.push(byte);
        data.extend([0; 8]);
    }
    let tile = Tile::decode(&packet(&data, 2)).unwrap();
    assert_eq!(exact.to_bits(), tile.positions()[0][0].to_bits());
    assert_eq!([2000, 0, 0, 0], tile.packed()[0]);
    data.extend(b"SRC1");
    data.extend([0; 12]);
    for n in [1, 1, (-0f32).to_bits()] {
        data.extend(n.to_le_bytes());
    }
    data.extend(b"LIN1");
    for n in [1u32, 2, 2, 0, 0, 0, 0, 0, 1f32.to_bits(), 0, 1] {
        data.extend(n.to_le_bytes());
    }
    let tile = Tile::decode(&packet(&data, 1)).unwrap();
    assert_eq!(
        (-0f32).to_bits(),
        tile.source_position(0).unwrap()[1].to_bits()
    );
    assert_eq!([0, 1], tile.lines()[0].indices.as_slice());
    assert_eq!(1, tile.indices().len());
    data.push(0);
    assert!(Tile::decode(&packet(&data, 1)).is_err());
}

#[test]
fn rays_use_eyes_both_sides_filters_and_endpoint_exclusions() {
    let tile = Tile::decode(&packet(&wall([0.; 3], 100), 1)).unwrap();
    let bvh = Bvh::new(tile);
    let cast = |a, b, q| bvh.cast(&Segment::eyes([a, 0., 1.], [b, 0., 1.]).unwrap(), q);
    let query = Query::default();
    for (a, b) in [(0., 4.), (4., 0.)] {
        let hit = cast(a, b, query).unwrap();
        assert_eq!(2., hit.metres);
        assert_eq!(0, hit.triangle);
        assert_eq!(-1, hit.floor);
    }
    assert!(cast(1.98, 4., query).is_none());
    assert!(cast(0., 2.02, query).is_none());
    assert!(cast(0., 4., Query { roles: 0, ..query }).is_none());
    assert!(
        cast(
            0.,
            4.,
            Query {
                floor: Some(1),
                ..query
            }
        )
        .is_none()
    );
}

#[test]
fn invalid_rays_are_rejected() {
    assert!(Segment::eyes([0.; 3], [0.; 3]).is_none());
    assert!(Segment::eyes([0.; 3], [f32::NAN; 3]).is_none());
}

#[test]
fn declared_lengths_cannot_hide_stream_trailers_or_oversized_output() {
    for codec in [1, 2] {
        let mut input = packet(&wall([0.; 3], 1), codec);
        input.push(0);
        let stored = (input.len() - 24) as u32;
        input[12..16].copy_from_slice(&stored.to_le_bytes());
        assert!(Tile::decode(&input).is_err());
        let mut input = packet(&wall([0.; 3], 1), codec);
        input[8..12].copy_from_slice(&((128u32 << 20) + 1).to_le_bytes());
        assert!(Tile::decode(&input).is_err());
    }
}
