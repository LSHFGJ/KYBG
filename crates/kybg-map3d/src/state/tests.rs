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

#[test]
fn camera_effects_validate_themes_and_invalidate_scene() {
    let mut state = State::new([257, 193]);
    let mut cam = camera();
    for theme in 0..=KYBG_THEME_URBAN {
        cam.effects = KYBG_EFFECT_CREASE
            | KYBG_EFFECT_SSAO
            | KYBG_EFFECT_BASEMAP
            | (theme << KYBG_THEME_SHIFT);
        assert_eq!(Ok(()), state.set_camera(cam));
    }
    cam.effects = (KYBG_THEME_URBAN + 1) << KYBG_THEME_SHIFT;
    assert_eq!(Err(KYBG_INVALID), state.set_camera(cam));
    cam.effects = 8;
    assert_eq!(Err(KYBG_INVALID), state.set_camera(cam));
    cam.effects = 1 << 12;
    assert_eq!(Err(KYBG_INVALID), state.set_camera(cam));
    state.cached = Some(key(&camera(), state.size, None));
    cam.effects = KYBG_EFFECT_BASEMAP | (KYBG_THEME_VOLCANIC << KYBG_THEME_SHIFT);
    assert_eq!(KYBG_THEME_VOLCANIC as usize, theme_id(cam.effects));
    assert_eq!(SCENE | TRACK, state.flags(&cam, None));
}

#[test]
fn overlay_validation_rejects_bad_inputs_and_ignores_inactive_slots() {
    let mut state = State::new([257, 193]);
    let base = KybgOverlay {
        bytes: size_of::<KybgOverlay>() as u32,
        blue_zone: [f32::NAN; 4],
        safe_zone: [0.; 4],
        los_start: [f32::INFINITY; 3],
        los_end: [0.; 3],
        ..Default::default()
    };
    assert_eq!(Ok(()), state.set_overlay(base));
    let cases = [
        KybgOverlay {
            flags: 0x10,
            ..base
        },
        KybgOverlay {
            flags: KYBG_OVERLAY_LOS_CLEAR | KYBG_OVERLAY_LOS_BLOCKED,
            ..base
        },
        KybgOverlay {
            trail_window_us: -1,
            ..base
        },
        KybgOverlay {
            flags: KYBG_OVERLAY_BLUE_ZONE,
            blue_zone: [0., 0., 0., 0.],
            ..base
        },
        KybgOverlay {
            flags: KYBG_OVERLAY_SAFE_ZONE,
            safe_zone: [0., 0., f32::NAN, 10.],
            ..base
        },
        KybgOverlay {
            flags: KYBG_OVERLAY_LOS_CLEAR,
            ..base
        },
    ];
    for bad in cases {
        assert_eq!(Err(KYBG_INVALID), state.set_overlay(bad));
    }
}

#[test]
fn overlay_and_sliding_window_drive_track_dirty_without_breaking_idle() {
    let mut gpu = Mock {
        complete: true,
        ..Default::default()
    };
    let mut state = State::new([257, 193]);
    state.set_camera(camera()).unwrap();
    state
        .append(&[
            KybgTrackPoint {
                anonymous_id: 1,
                match_us: 10,
                flags: 1 | KYBG_TRACK_TEAM_SELF,
                ..Default::default()
            },
            KybgTrackPoint {
                anonymous_id: 1,
                match_us: 20,
                world: [5., 0., 0.],
                flags: 1 | KYBG_TRACK_TEAM_SELF,
            },
        ])
        .unwrap();
    state.seek(20);
    assert_eq!(KYBG_OK, state.present(None, &mut gpu).unwrap().0);
    let overlay = KybgOverlay {
        bytes: size_of::<KybgOverlay>() as u32,
        flags: KYBG_OVERLAY_BLUE_ZONE,
        trail_window_us: 10,
        blue_zone: [10., 0., 10., 50.],
        ..Default::default()
    };
    state.set_overlay(overlay).unwrap();
    assert_eq!(KYBG_OK, state.present(None, &mut gpu).unwrap().0);
    state.set_overlay(overlay).unwrap();
    assert_eq!(KYBG_IDLE, state.present(None, &mut gpu).unwrap().0);
    state.seek(35);
    assert_eq!(KYBG_OK, state.present(None, &mut gpu).unwrap().0);
    state.seek(36);
    assert_eq!(KYBG_IDLE, state.present(None, &mut gpu).unwrap().0);
    assert_eq!([SCENE | TRACK, TRACK, TRACK], gpu.calls.as_slice());
}

#[test]
fn floor_cutaway_filters_ground_roofs_and_underground_correctly() {
    let mut cam = camera();
    cam.visible_roles = 0x0fff;
    assert!(batch_visible(&cam, 3, 2));
    cam.visible_floor = 0;
    let above_ground = [
        (3, 0, false),
        (0, KYBG_FLOOR_UNLEVELLED, true),
        (1, 0, true),
        (1, -1, true),
        (1, 1, false),
    ];
    for (role, floor, want) in above_ground {
        assert_eq!(
            want,
            batch_visible(&cam, role, floor),
            "1F ({role},{floor})"
        );
    }
    cam.visible_floor = -1;
    let basement = [
        (0, KYBG_FLOOR_UNLEVELLED, false),
        (3, -1, false),
        (9, KYBG_FLOOR_UNLEVELLED, false),
        (11, KYBG_FLOOR_UNLEVELLED, false),
        (1, KYBG_FLOOR_UNLEVELLED, true),
        (1, -1, true),
        (1, -2, true),
        (1, 0, false),
    ];
    for (role, floor, want) in basement {
        assert_eq!(
            want,
            batch_visible(&cam, role, floor),
            "B1 ({role},{floor})"
        );
    }
}
