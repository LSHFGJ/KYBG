use crate::{
    KybgWorld,
    abi::*,
    boundary::*,
    state::{Renderer, State},
};
use std::{
    slice,
    sync::Arc,
    thread::{self, ThreadId},
};

pub struct KybgView {
    owner: ThreadId,
    state: State,
    renderer: Box<dyn Renderer>,
    world: Option<KybgWorld>,
}

#[cfg(not(windows))]
fn create_renderer(_: KybgViewDesc) -> Api<Box<dyn Renderer>> {
    Err(KYBG_UNSUPPORTED)
}

#[cfg(windows)]
use crate::d3d::create_renderer;

fn viewport(width: u32, height: u32) -> Api<[u32; 2]> {
    const MAX_DIMENSION: u32 = 16384;
    if width.max(height) > MAX_DIMENSION {
        return Err(KYBG_INVALID);
    }
    Ok([width, height])
}

// Both versioned inputs start with their byte size.
unsafe fn descriptor<T: Copy>(p: *const T) -> Api<T> {
    validate(p)?;
    if unsafe { p.cast::<u32>().read() } as usize != size_of::<T>() {
        return Err(KYBG_INVALID);
    }
    Ok(unsafe { p.read() })
}

unsafe fn with_view(view: *mut KybgView, call: impl FnOnce(&mut KybgView) -> Api<i32>) -> i32 {
    guard(|| {
        validate(view)?;
        let view = unsafe { &mut *view };
        if view.owner != thread::current().id() {
            return Err(KYBG_INVALID);
        }
        call(view)
    })
}

/// # Safety
/// Supply a readable descriptor and disjoint output storage.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_create(
    desc: *const KybgViewDesc,
    out: *mut *mut KybgView,
) -> i32 {
    unsafe {
        open(out, || {
            let d = descriptor(desc)?;
            if d.abi != 1 {
                return Err(KYBG_INVALID);
            }
            let size = viewport(d.width_px, d.height_px)?;
            Ok(KybgView {
                owner: thread::current().id(),
                state: State::new(size),
                renderer: create_renderer(d)?,
                world: None,
            })
        })
    }
}

/// # Safety
/// Exclusively borrow the view on its UI thread and borrow a live world for this call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_bind_world(
    view: *mut KybgView,
    world: *const KybgWorld,
) -> i32 {
    unsafe {
        with_view(view, |v| {
            let w = input(world)?;
            if v.world
                .as_ref()
                .is_none_or(|old| !Arc::ptr_eq(&old.0, &w.0))
            {
                v.world = Some(w.clone());
                v.state.rebind();
            }
            Ok(KYBG_OK)
        })
    }
}

/// # Safety
/// Exclusively borrow the live view on its UI thread.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_resize(view: *mut KybgView, width: u32, height: u32) -> i32 {
    unsafe {
        with_view(view, |v| {
            v.state.size = viewport(width, height)?;
            Ok(KYBG_OK)
        })
    }
}

/// # Safety
/// Exclusively borrow the view on its UI thread and supply a readable camera.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_camera(
    view: *mut KybgView,
    camera: *const KybgCamera,
) -> i32 {
    unsafe {
        with_view(view, |v| {
            v.state.set_camera(descriptor(camera)?)?;
            Ok(KYBG_OK)
        })
    }
}

/// # Safety
/// Exclusively borrow the view on its UI thread and provide len readable samples.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_append(
    view: *mut KybgView,
    points: *const KybgTrackPoint,
    len: usize,
) -> i32 {
    unsafe {
        with_view(view, |v| {
            validate(points)?;
            if len == 0 || len > isize::MAX as usize / size_of::<KybgTrackPoint>() {
                return Err(KYBG_INVALID);
            }
            v.state.append(slice::from_raw_parts(points, len))?;
            Ok(KYBG_OK)
        })
    }
}

/// # Safety
/// Exclusively borrow the live view on its UI thread.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_seek(view: *mut KybgView, match_us: i64) -> i32 {
    unsafe {
        with_view(view, |v| {
            v.state.seek(match_us);
            Ok(KYBG_OK)
        })
    }
}

/// # Safety
/// Exclusively borrow the view on its UI thread and supply a readable overlay.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_set_overlay(
    view: *mut KybgView,
    overlay: *const KybgOverlay,
) -> i32 {
    unsafe {
        with_view(view, |v| {
            v.state.set_overlay(descriptor(overlay)?)?;
            Ok(KYBG_OK)
        })
    }
}

/// # Safety
/// Exclusively borrow the live view on its UI thread.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_clear_tracks(view: *mut KybgView) -> i32 {
    unsafe {
        with_view(view, |v| {
            v.state.clear_tracks();
            Ok(KYBG_OK)
        })
    }
}

/// # Safety
/// Exclusively borrow the view on its UI thread with disjoint writable status storage.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_present_if_dirty(
    view: *mut KybgView,
    out: *mut KybgFrameStatus,
) -> i32 {
    unsafe {
        with_view(view, |v| {
            let out = output(out)?.write(KybgFrameStatus::default());
            let snapshot = v
                .world
                .as_ref()
                .map(|w| w.0.lock().map(|guard| guard.snapshot()))
                .transpose()
                .map_err(|_| KYBG_PANIC)?;
            let (code, frame) = v.state.present(snapshot.as_ref(), v.renderer.as_mut())?;
            *out = frame;
            Ok(code)
        })
    }
}

/// # Safety
/// Exclusively borrow the view on its UI thread with disjoint writable output storage.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_shared(view: *mut KybgView, out: *mut KybgShared) -> i32 {
    unsafe {
        with_view(view, |v| {
            output(out)?.write(v.renderer.shared());
            Ok(KYBG_OK)
        })
    }
}

/// # Safety
/// Consume the sole view handle on its UI thread before destroying the HWND.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn kybg_view_v1_destroy(view: *mut KybgView) {
    unsafe { close(view) }
}
