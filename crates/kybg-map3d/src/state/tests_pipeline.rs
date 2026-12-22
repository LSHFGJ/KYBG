use super::*;
use crate::{KYBG_FLOOR_ANY, KybgTrackPoint};

fn camera() -> KybgCamera {
    let mut value = KybgCamera {
        bytes: size_of::<KybgCamera>() as u32,
        generation: 1,
        visible_roles: 3,
        visible_floor: KYBG_FLOOR_ANY,
        ..Default::default()
    };
    for i in 0..4 {
        value.projection[5 * i] = 1.;
    }
    value
}

struct PipelinedMock {
    calls: Vec<u32>,
    completed_queue: usize,
}

impl Renderer for PipelinedMock {
    fn ready(&self) -> Api<bool> {
        Ok(self.completed_queue > 0)
    }

    fn max_in_flight(&self) -> usize {
        2
    }

    fn poll_completed(&mut self) -> Api<usize> {
        Ok(std::mem::take(&mut self.completed_queue))
    }

    fn draw(&mut self, frame: &Frame<'_>) -> Api<u64> {
        self.calls.push(frame.flags);
        Ok(456)
    }
}

#[test]
fn double_buffered_in_flight_pipeline_and_clear_tracks() {
    let mut gpu = PipelinedMock {
        calls: Vec::new(),
        completed_queue: 0,
    };
    let mut state = State::new([257, 193]);
    state.set_camera(camera()).unwrap();

    // Frame 1 & Frame 2 submit back-to-back before any GPU completion.
    assert_eq!(KYBG_OK, state.present(None, &mut gpu).unwrap().0);
    state
        .append(&[KybgTrackPoint {
            anonymous_id: 1,
            match_us: 10,
            flags: 1,
            ..Default::default()
        }])
        .unwrap();
    state.seek(10);
    let (code2, st2) = state.present(None, &mut gpu).unwrap();
    assert_eq!((KYBG_OK, 0), (code2, st2.completed_submission));

    // Frame 3 blocks with KYBG_PENDING while 2 frames are in flight.
    state
        .append(&[KybgTrackPoint {
            anonymous_id: 1,
            match_us: 20,
            world: [1., 0., 0.],
            flags: 1,
        }])
        .unwrap();
    state.seek(20);
    let (code3, st3) = state.present(None, &mut gpu).unwrap();
    assert_eq!((KYBG_PENDING, TRACK | IN_FLIGHT), (code3, st3.flags));

    // One frame finishes -> frame 3 submits immediately.
    gpu.completed_queue = 1;
    let (code3b, st3b) = state.present(None, &mut gpu).unwrap();
    assert_eq!((KYBG_OK, 1), (code3b, st3b.completed_submission));

    // Both remaining finish; clear_tracks keeps scene cache intact (TRACK only, not SCENE).
    gpu.completed_queue = 2;
    state.clear_tracks();
    assert!(state.tracks.edges().is_empty());
    assert!(state.tracks.markers().is_empty());
    let (code4, st4) = state.present(None, &mut gpu).unwrap();
    assert_eq!((KYBG_OK, 3), (code4, st4.completed_submission));
    assert_eq!([SCENE | TRACK, TRACK, TRACK, TRACK], gpu.calls.as_slice());
}
