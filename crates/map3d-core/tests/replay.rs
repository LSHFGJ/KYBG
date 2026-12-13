use map3d_core::{Error, TrackBuffer, TrackPoint};

fn point(id: u64, t: i64, x: f32) -> TrackPoint {
    TrackPoint {
        anonymous_id: id,
        match_us: t,
        world: [x, 0., 0.],
        flags: 1,
    }
}

#[test]
fn seek_interpolates_only_within_a_segment() {
    let mut track = TrackBuffer::default();
    let mut gap = point(1, 20, 50.);
    gap.flags |= 4;
    track
        .append(&[
            point(1, 0, 0.),
            point(1, 10, 10.),
            gap,
            point(1, 20_000_000, 100.),
        ])
        .unwrap();
    assert!(track.seek(5));
    assert_eq!([5., 0., 0.], track.markers()[0].position);
    assert!(!track.seek(5));
    assert!(track.seek(15));
    assert!(track.markers().is_empty());
    assert_eq!(1, track.edges().len());
    track.seek(19_999_999);
    assert_eq!(1, track.edges().len());
    track.seek(-1);
    assert!(track.edges().is_empty());
}

#[test]
fn rejects_bad_batches_without_partial_append() {
    let mut track = TrackBuffer::default();
    let a = point(2, 1, 0.);
    assert_eq!(Err(Error::Invalid), track.append(&[a, a]));
    assert_eq!(Err(Error::Invalid), track.append(&[point(1, 1, f32::NAN)]));
    track
        .append(&[a, point(3, 1, 2.), point(3, 7, 8.), point(2, 5, 2.)])
        .unwrap();
    track.seek(6);
    assert_eq!(2, track.markers().len());
    assert_eq!(1, track.edges().len());
    assert!(!track.append(&[point(4, 20, 1.)]).unwrap());
    assert!(track.append(&[point(1, 0, 1.), point(1, 2, 3.)]).unwrap());
    assert_eq!(2, track.edges().len());
}
