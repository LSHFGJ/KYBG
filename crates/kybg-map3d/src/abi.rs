pub use map3d_core::{Stats as KybgStats, TrackPoint as KybgTrackPoint, Window as KybgWindow};
use std::ffi::c_char;

pub const KYBG_OK: i32 = 0;
pub const KYBG_PENDING: i32 = 1;
pub const KYBG_IDLE: i32 = 2;
pub const KYBG_INVALID: i32 = -1;
pub const KYBG_FORMAT: i32 = -2;
pub const KYBG_PANIC: i32 = -3;
pub const KYBG_MISSING: i32 = -4;
pub const KYBG_BUDGET: i32 = -5;
pub const KYBG_IO: i32 = -6;
pub const KYBG_UNSUPPORTED: i32 = -7;
pub const KYBG_JOB_BLOCKED: i32 = 1;
pub const KYBG_FLOOR_ANY: i16 = map3d_core::FLOOR_ANY;
pub const KYBG_SOLIDS: u16 = map3d_core::SOLIDS;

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
