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

#[derive(Default)]
struct Mock {
    calls: Vec<u32>,
    complete: bool,
}

impl Renderer for Mock {
    fn ready(&self) -> Api<bool> {
        Ok(self.complete)
    }
    fn draw(&mut self, frame: &Frame<'_>) -> Api<u64> {
        assert_eq!([257, 193], frame.state.size);
        assert!(frame.world.is_none());
        self.calls.push(frame.flags);
        Ok(123)
    }
}

#[test]
fn idle_has_no_submission_and_tracks_reuse_scene() {
    let mut gpu = Mock::default();
    let mut s = State::new([257, 193]);
    assert_eq!(Ok(KYBG_PENDING), s.present(None, &mut gpu).map(|r| r.0));
    s.set_camera(camera()).unwrap();
    assert_eq!(Ok(KYBG_OK), s.present(None, &mut gpu).map(|r| r.0));
    assert_eq!(Ok(KYBG_PENDING), s.present(None, &mut gpu).map(|r| r.0));
    gpu.complete = true;
    s.set_camera(camera()).unwrap();
    let (result, out) = s.present(None, &mut gpu).unwrap();
    assert_eq!(KYBG_IDLE, result);
    assert_eq!(
        (1, 0, 123),
        (out.completed_submission, out.flags, out.resident_bytes)
    );
    s.append(&[KybgTrackPoint {
        flags: 1,
        ..Default::default()
    }])
    .unwrap();
    assert_eq!(Ok(KYBG_OK), s.present(None, &mut gpu).map(|r| r.0));
    assert_eq!([SCENE | TRACK, TRACK], gpu.calls.as_slice());
}

#[test]
fn scene_filters_and_viewport_invalidate_cache() {
    let mut s = State::new([257, 193]);
    let mut camera = camera();
    s.set_camera(camera).unwrap();
    s.cached = Some(key(&camera, s.size, None));
    s.track_dirty = false;
    assert_eq!(0, s.flags(&camera, None));
    camera.visible_floor = 3;
    assert_eq!(SCENE | TRACK, s.flags(&camera, None));
    camera.visible_floor = KYBG_FLOOR_ANY;
    camera.effects = 1;
    assert_eq!(SCENE | TRACK, s.flags(&camera, None));
    camera.effects = 0;
    s.size = [0, 0];
    assert_eq!(SCENE | TRACK, s.flags(&camera, None));
}

#[test]
fn projection_inverse_handles_column_major_translation() {
    let mut p = camera().projection;
    p[0] = 2.;
    p[12] = 4.;
    let mut expected = camera().projection;
    expected[0] = 0.5;
    expected[12] = -2.;
    assert_eq!(Ok(expected), inverse(p));
    assert_eq!(Err(KYBG_INVALID), inverse([0.; 16]));
}

#[test]
fn changing_generation_camera_or_residency_invalidates_scene() {
    let mut state = State::new([257, 193]);
    let base = camera();
    state.cached = Some(key(&base, state.size, None));
    let mut next = base;
    next.generation += 1;
    assert_eq!(SCENE | TRACK, state.flags(&next, None));
    next = base;
    next.eye_world[1] = 1.4;
    assert_eq!(SCENE | TRACK, state.flags(&next, None));
    next = base;
    next.visible_roles = 0;
    assert_eq!(SCENE | TRACK, state.flags(&next, None));
    state
        .cached
        .as_mut()
        .unwrap()
        .residents
        .push((map3d_core::Cell(2, 3), 7));
    assert_eq!(SCENE | TRACK, state.flags(&base, None));
}

#[test]
fn suspended_view_and_invalid_camera_do_not_submit() {
    let mut gpu = Mock::default();
    let mut state = State::new([0, 193]);
    let mut desc = camera();
    state.set_camera(desc).unwrap();
    desc.eye_world[0] = f64::NAN;
    assert_eq!(Err(KYBG_INVALID), state.set_camera(desc));
    assert_eq!(KYBG_IDLE, state.present(None, &mut gpu).unwrap().0);
    assert!(gpu.calls.is_empty());
    state.size = [257, 193];
    let (status, frame) = state.present(None, &mut gpu).unwrap();
    assert_eq!(
        (KYBG_OK, 1, SCENE | TRACK | IN_FLIGHT),
        (status, frame.generation, frame.flags)
    );
}
