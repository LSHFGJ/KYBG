use crate::{abi::*, boundary::*};
use map3d_core::{Cell, Source, World, WorldResult};
use std::{
    ffi::{CStr, c_char},
    path::Path,
    sync::{Arc, Mutex},
};

#[derive(Clone)]
pub struct KybgWorld(pub(crate) Arc<Mutex<World>>);

unsafe fn string<'a>(p: *const c_char) -> Api<&'a str> {
    validate(p)?;
    unsafe { CStr::from_ptr(p) }
        .to_str()
        .map_err(|_| KYBG_INVALID)
}

unsafe fn with_world(p: *const KybgWorld, call: impl FnOnce(&mut World) -> Api<()>) -> i32 {
    guard(|| {
        let world = unsafe { input(p)? };
        let mut lock = world.0.lock().map_err(|_| KYBG_PANIC)?;
        call(&mut lock)?;
        Ok(KYBG_OK)
    })
}

/// # Safety
/// Supply borrowed NUL-terminated strings and a separate writable handle slot.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_world_open(
    config: *const KybgConfig,
    out: *mut *mut KybgWorld,
) -> i32 {
    unsafe {
        open(out, || {
            let cfg = input(config)?;
            let source = Source::new(
                Path::new(string(cfg.root)?),
                string(cfg.map)?,
                string(cfg.variant)?,
            );
            let world = World::open(source, cfg.budget).map_err(status)?;
            Ok(KybgWorld(Arc::new(Mutex::new(world))))
        })
    }
}

/// # Safety
/// Keep the world handle live until return.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_load_tile(world: *mut KybgWorld, x: i32, z: i32) -> i32 {
    unsafe { with_world(world, |w| w.load_tile(Cell(x, z)).map_err(status)) }
}

/// # Safety
/// Keep the world handle live until return.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_evict(world: *mut KybgWorld, x: i32, z: i32) -> i32 {
    unsafe {
        with_world(world, |w| {
            w.evict(Cell(x, z)).then_some(()).ok_or(KYBG_MISSING)
        })
    }
}

/// # Safety
/// Supply a live world, a borrowed focus and disjoint writable window storage.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_neighborhood(
    world: *mut KybgWorld,
    focus: *const KybgFocus,
    out: *mut KybgWindow,
) -> i32 {
    unsafe {
        with_world(world, |w| {
            let f = input(focus)?;
            output(out)?.write(w.neighborhood([f.east, f.south], f.width).map_err(status)?);
            Ok(())
        })
    }
}

/// # Safety
/// Supply a live world and disjoint writable stats storage.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_world_stats(
    world: *mut KybgWorld,
    out: *mut KybgStats,
) -> i32 {
    unsafe {
        with_world(world, |w| {
            output(out)?.write(w.stats());
            Ok(())
        })
    }
}

impl KybgWorldJob {
    fn cast(&mut self, w: &mut World) {
        let cell = match w.query_ray_world(self.ray.prepare()) {
            WorldResult::Blocked(cell, hit) => {
                self.ray.block(hit);
                cell
            }
            WorldResult::Missing(cell) => {
                self.ray.state = KYBG_MISSING;
                cell
            }
            WorldResult::Invalid => {
                self.ray.state = KYBG_INVALID;
                Cell(-1, -1)
            }
            WorldResult::Clear => Cell(-1, -1),
        };
        (self.x, self.z) = (cell.0, cell.1);
    }
}

/// # Safety
/// Supply a live world and an exclusive array of count initialized records.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_query_ray_world(
    world: *mut KybgWorld,
    data: *mut KybgWorldJob,
    count: usize,
) -> i32 {
    unsafe {
        with_world(world, |w| {
            for job in jobs(data, count)? {
                job.cast(w);
            }
            Ok(())
        })
    }
}

/// # Safety
/// Keep the world handle live until return.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_world_clear(world: *mut KybgWorld) -> i32 {
    unsafe {
        with_world(world, |w| {
            w.clear();
            Ok(())
        })
    }
}

/// # Safety
/// Pass null or an owning world once after all handle borrows end.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_map3d_v1_world_close(world: *mut KybgWorld) {
    unsafe { close(world) }
}
