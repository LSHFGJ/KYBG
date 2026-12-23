pub use map3d_core::{Stats as KybgStats, TrackPoint as KybgTrackPoint, Window as KybgWindow};
use std::ffi::c_char;

pub const KYBG_OK: i32 = 0;
pub const KYBG_PENDING: i32 = 1;
pub const KYBG_IDLE: i32 = 2;
pub const KYBG_FRAME_STREAMING: u32 = 8;
pub const KYBG_INVALID: i32 = -1;
pub const KYBG_FORMAT: i32 = -2;
pub const KYBG_PANIC: i32 = -3;
pub const KYBG_MISSING: i32 = -4;
pub const KYBG_BUDGET: i32 = -5;
pub const KYBG_IO: i32 = -6;
pub const KYBG_UNSUPPORTED: i32 = -7;
pub const KYBG_JOB_BLOCKED: i32 = 1;
pub const KYBG_FLOOR_ANY: i16 = map3d_core::FLOOR_ANY;
pub const KYBG_FLOOR_UNLEVELLED: i16 = map3d_core::FLOOR_UNLEVELLED;
pub const KYBG_SOLIDS: u16 = map3d_core::SOLIDS;

pub const KYBG_OVERLAY_BLUE_ZONE: u32 = 1;
pub const KYBG_OVERLAY_SAFE_ZONE: u32 = 2;
pub const KYBG_OVERLAY_LOS_CLEAR: u32 = 4;
pub const KYBG_OVERLAY_LOS_BLOCKED: u32 = 8;

pub const KYBG_EFFECT_CREASE: u32 = 1;
pub const KYBG_EFFECT_SSAO: u32 = 2;
pub const KYBG_EFFECT_BASEMAP: u32 = 4;
pub const KYBG_THEME_SHIFT: u32 = 8;
pub const KYBG_THEME_MASK: u32 = 0x0F00;
pub const KYBG_THEME_TEMPERATE: u32 = 0;
pub const KYBG_THEME_DESERT: u32 = 1;
pub const KYBG_THEME_JUNGLE: u32 = 2;
pub const KYBG_THEME_SNOW: u32 = 3;
pub const KYBG_THEME_VOLCANIC: u32 = 4;
pub const KYBG_THEME_URBAN: u32 = 5;

pub const KYBG_TRACK_SAMPLE: u32 = 1;
pub const KYBG_TRACK_INTERPOLATED: u32 = 2;
pub const KYBG_TRACK_BREAK: u32 = 4;
pub const KYBG_TRACK_TEAM_ENEMY: u32 = 0;
pub const KYBG_TRACK_TEAM_SELF: u32 = 1 << 3;
pub const KYBG_TRACK_TEAM_MATE: u32 = 2 << 3;

#[repr(C)]
#[derive(Clone, Copy, Default, Debug)]
pub struct KybgJob {
    pub start: [f32; 3],
    pub finish: [f32; 3],
    pub roles: u16,
    pub floor: i16,
    pub state: i32,
    pub metres: f32,
    pub triangle: u32,
    pub span: u32,
    pub hit_role: u16,
    pub hit_floor: i16,
}

#[repr(C)]
#[derive(Clone, Copy, Default, Debug)]
pub struct KybgWorldJob {
    pub ray: KybgJob,
    pub x: i32,
    pub z: i32,
}

#[repr(C)]
pub struct KybgConfig {
    pub root: *const c_char,
    pub map: *const c_char,
    pub variant: *const c_char,
    pub budget: usize,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct KybgFocus {
    pub east: f32,
    pub south: f32,
    pub width: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct KybgViewDesc {
    pub bytes: u32,
    pub abi: u32,
    /// Unused in headless shared-texture mode; may be 0.
    pub child_hwnd: usize,
    pub video_cap_bytes: u64,
    pub width_px: u32,
    pub height_px: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default)]
pub struct KybgCamera {
    pub bytes: u32,
    pub reserved: u32,
    pub generation: u64,
    pub eye_world: [f64; 3],
    pub rotation: [f32; 12],
    pub projection: [f32; 16],
    pub visible_roles: u16,
    pub visible_floor: i16,
    pub effects: u32,
}

#[repr(C)]
#[derive(Clone, Copy, Default, Debug)]
pub struct KybgFrameStatus {
    pub bytes: u32,
    pub flags: u32,
    pub resident_bytes: u64,
    pub reserved_bytes: u64,
    pub completed_submission: u64,
    pub generation: u64,
}

#[repr(C)]
#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
pub struct KybgShared {
    pub bytes: u32,
    pub abi: u32,
    pub handle: u64,
    pub width: u32,
    pub height: u32,
    pub generation: u64,
}

#[repr(C)]
#[derive(Clone, Copy, Default, Debug, PartialEq)]
pub struct KybgOverlay {
    pub bytes: u32,
    pub flags: u32,
    pub trail_window_us: i64,
    pub blue_zone: [f32; 4],
    pub safe_zone: [f32; 4],
    pub los_start: [f32; 3],
    pub los_end: [f32; 3],
}
