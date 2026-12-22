use kybg_map3d::*;
use std::mem::offset_of;

macro_rules! layout {
    ($ty:ty, $size:expr, $($field:ident=$offset:expr),+ $(,)?) => {{
        let got=[size_of::<$ty>(), $(offset_of!($ty,$field)),+];
        assert_eq!([$size, $($offset),+],got,stringify!($ty));
    }};
}

#[test]
fn map_abi() {
    const WORD: usize = size_of::<usize>();
    layout!(
        KybgJob,
        48,
        start = 0,
        finish = 12,
        roles = 24,
        floor = 26,
        state = 28,
        metres = 32,
        triangle = 36,
        span = 40,
        hit_role = 44,
        hit_floor = 46
    );
    layout!(KybgWorldJob, 56, ray = 0, x = 48, z = 52);
    layout!(
        KybgConfig,
        4 * WORD,
        root = 0,
        map = WORD,
        variant = 2 * WORD,
        budget = 3 * WORD
    );
    layout!(KybgFocus, 12, east = 0, south = 4, width = 8);
    layout!(KybgWindow, 2 * WORD, candidates = 0, resident = WORD);
    layout!(
        KybgStats,
        8 * WORD,
        bytes = 0,
        peak = WORD,
        budget = 2 * WORD,
        tiles = 3 * WORD,
        loads = 4 * WORD,
        evictions = 5 * WORD,
        queries = 6 * WORD,
        traversals = 7 * WORD
    );
}

#[test]
fn view_abi() {
    layout!(
        KybgViewDesc,
        32,
        bytes = 0,
        abi = 4,
        child_hwnd = 8,
        video_cap_bytes = 16,
        width_px = 24,
        height_px = 28
    );
    layout!(
        KybgCamera,
        160,
        bytes = 0,
        reserved = 4,
        generation = 8,
        eye_world = 16,
        rotation = 40,
        projection = 88,
        visible_roles = 152,
        visible_floor = 154,
        effects = 156
    );
    layout!(
        KybgTrackPoint,
        32,
        anonymous_id = 0,
        match_us = 8,
        world = 16,
        flags = 28
    );
    layout!(
        KybgFrameStatus,
        40,
        bytes = 0,
        flags = 4,
        resident_bytes = 8,
        reserved_bytes = 16,
        completed_submission = 24,
        generation = 32
    );
}

#[test]
fn shared_abi() {
    layout!(
        KybgShared,
        32,
        bytes = 0,
        abi = 4,
        handle = 8,
        width = 16,
        height = 20,
        generation = 24
    );
}

#[test]
fn overlay_abi() {
    layout!(
        KybgOverlay,
        72,
        bytes = 0,
        flags = 4,
        trail_window_us = 8,
        blue_zone = 16,
        safe_zone = 32,
        los_start = 48,
        los_end = 60
    );
    assert_eq!(i16::MIN, KYBG_FLOOR_UNLEVELLED);
    assert_eq!(0x0F00, KYBG_THEME_MASK);
}
