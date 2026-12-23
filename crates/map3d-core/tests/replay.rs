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

#[test]
fn team_flags_validation_and_kind_extraction() {
    let mut track = TrackBuffer::default();
    let mut bad_team = point(1, 1, 0.);
    bad_team.flags = 1 | (3 << 3);
    assert_eq!(Err(Error::Invalid), track.append(&[bad_team]));
    let mut bad_high = point(1, 1, 0.);
    bad_high.flags = 1 | 0x20;
    assert_eq!(Err(Error::Invalid), track.append(&[bad_high]));

    let enemy = point(1, 10, 1.);
    let self_a = TrackPoint {
        flags: 1 | (1 << 3),
        ..point(2, 10, 2.)
    };
    let self_b = TrackPoint {
        flags: 1 | (1 << 3),
        ..point(2, 20, 3.)
    };
    let mate_a = TrackPoint {
        flags: 1 | (2 << 3),
        ..point(3, 20, 4.)
    };
    let mate_b = TrackPoint {
        flags: 1 | (2 << 3),
        ..point(3, 30, 5.)
    };
    track
        .append(&[enemy, self_a, self_b, mate_a, mate_b])
        .unwrap();
    assert!(track.seek(25));
    assert_eq!(1, track.edges()[0].kind);
    assert_eq!(0, track.markers()[0].kind);
    assert_eq!(1, track.markers()[1].kind);
    assert_eq!(2, track.markers()[2].kind);
}

#[test]
fn sliding_window_tracks_edge_cutoffs() {
    let mut track = TrackBuffer::default();
    let self_a = TrackPoint {
        flags: 1 | (1 << 3),
        ..point(2, 10, 2.)
    };
    let self_b = TrackPoint {
        flags: 1 | (1 << 3),
        ..point(2, 20, 3.)
    };
    let mate_a = TrackPoint {
        flags: 1 | (2 << 3),
        ..point(3, 20, 4.)
    };
    let mate_b = TrackPoint {
        flags: 1 | (2 << 3),
        ..point(3, 30, 5.)
    };
    track.append(&[self_a, self_b, mate_a, mate_b]).unwrap();
    assert!(track.seek(30));
    assert_eq!(
        (0, 2),
        (track.edges_window(0).0, track.edges_window(0).1.len())
    );
    assert!(track.seek_window(40, 15));
    let (start, win) = track.edges_window(15);
    assert_eq!((1, 1, 2), (start, win.len(), win[0].kind));
    assert!(track.seek_window(46, 15));
    assert_eq!(
        (2, 0),
        (track.edges_window(15).0, track.edges_window(15).1.len())
    );
    assert!(!track.seek_window(47, 15));
}

#[test]
fn markers_revision_tracks_marker_changes_only() {
    let mut track = TrackBuffer::default();
    assert_eq!(0, track.markers_revision());
    track.append(&[point(1, 0, 0.), point(1, 10, 10.)]).unwrap();
    let rev = track.markers_revision();
    assert!(rev > 0);
    assert!(!track.seek(0));
    assert_eq!(rev, track.markers_revision());
    assert!(track.seek(5));
    assert!(track.markers_revision() > rev);
}
