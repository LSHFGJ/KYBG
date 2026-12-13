use crate::{abi::*, boundary::*};
use map3d_core::{Bvh, Hit, MAX_FILE, Query, Segment, Tile, WorldRay};
use std::{panic::catch_unwind, ptr, slice};

pub struct KybgTile(Bvh);

impl KybgJob {
    pub(crate) fn prepare(&mut self) -> WorldRay {
        self.state = 0;
        self.metres = 0.;
        self.triangle = u32::MAX;
        self.span = u32::MAX;
        self.hit_role = u16::MAX;
        self.hit_floor = KYBG_FLOOR_ANY;
        WorldRay {
            from: self.start,
            to: self.finish,
            query: Query {
                roles: self.roles,
                floor: (self.floor != KYBG_FLOOR_ANY).then_some(self.floor),
            },
        }
    }

    pub(crate) fn block(&mut self, hit: Hit) {
        self.state = KYBG_JOB_BLOCKED;
        self.metres = hit.metres;
        self.triangle = hit.triangle;
        self.span = hit.span;
        self.hit_role = hit.role;
        self.hit_floor = hit.floor;
    }

    fn cast(&mut self, bvh: &Bvh) {
        let request = self.prepare();
        let Some(ray) = Segment::eyes(request.from, request.to) else {
            self.state = KYBG_INVALID;
            return;
        };
        if let Some(hit) = bvh.cast(&ray, request.query) {
            self.block(hit);
        }
    }
}

/// # Safety
/// Provide len readable bytes and a disjoint writable handle slot.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_open(
    bytes: *const u8,
    len: usize,
    out: *mut *mut KybgTile,
) -> i32 {
    unsafe {
        open(out, || {
            validate(bytes)?;
            if !(24..=MAX_FILE).contains(&len) {
                return Err(KYBG_INVALID);
            }
            let tile = Tile::decode(slice::from_raw_parts(bytes, len)).map_err(status)?;
            Ok(KybgTile(Bvh::new(tile)))
        })
    }
}

/// # Safety
/// Borrow a live handle and an exclusive array of count initialized records.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_cast(
    tile: *const KybgTile,
    data: *mut KybgJob,
    count: usize,
) -> i32 {
    guard(|| {
        let tile = unsafe { input(tile)? };
        for job in unsafe { jobs(data, count)? } {
            job.cast(&tile.0);
        }
        Ok(KYBG_OK)
    })
}

/// # Safety
/// The slot must be writable. Copy the returned bytes before closing the tile.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_name(
    tile: *const KybgTile,
    span: u32,
    out: *mut *const u8,
) -> usize {
    catch_unwind(|| {
        let slot = unsafe { output(out).ok()? };
        slot.write(ptr::null());
        let bvh = &unsafe { input(tile).ok()? }.0;
        let name = &bvh.mesh().spans().get(span as usize)?.name;
        slot.write(name.as_ptr());
        Some(name.len())
    })
    .ok()
    .flatten()
    .unwrap_or(0)
}

/// # Safety
/// Pass null or an owning tile once after all borrows end.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_close(tile: *mut KybgTile) {
    unsafe { close(tile) }
}
