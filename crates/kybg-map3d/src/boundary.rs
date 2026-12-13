use crate::abi::*;
use map3d_core::Error;
use std::{
    mem::MaybeUninit,
    panic::{AssertUnwindSafe, catch_unwind},
    ptr, slice,
};

pub type Api<T> = Result<T, i32>;
const MAX_JOBS: usize = 65_536;

pub fn status(e: Error) -> i32 {
    match e {
        Error::Invalid => KYBG_INVALID,
        Error::Format => KYBG_FORMAT,
        Error::Missing => KYBG_MISSING,
        Error::Budget => KYBG_BUDGET,
        Error::Io => KYBG_IO,
    }
}

pub fn guard(call: impl FnOnce() -> Api<i32>) -> i32 {
    match catch_unwind(AssertUnwindSafe(call)) {
        Ok(Ok(code) | Err(code)) => code,
        Err(_) => KYBG_PANIC,
    }
}

pub fn validate<T>(p: *const T) -> Api<()> {
    if p.is_null() || !p.is_aligned() {
        return Err(KYBG_INVALID);
    }
    Ok(())
}

// SAFETY: non-null foreign pointers must be valid for the entire call.
// Output storage may be uninitialized and must be disjoint from the inputs.
pub unsafe fn output<'a, T>(p: *mut T) -> Api<&'a mut MaybeUninit<T>> {
    validate(p)?;
    Ok(unsafe { &mut *p.cast() })
}

pub unsafe fn input<'a, T>(p: *const T) -> Api<&'a T> {
    validate(p)?;
    Ok(unsafe { &*p })
}

pub unsafe fn jobs<'a, T>(p: *mut T, len: usize) -> Api<&'a mut [T]> {
    validate(p)?;
    if !(1..=MAX_JOBS).contains(&len) {
        return Err(KYBG_INVALID);
    }
    Ok(unsafe { slice::from_raw_parts_mut(p, len) })
}

pub unsafe fn open<T>(out: *mut *mut T, create: impl FnOnce() -> Api<T>) -> i32 {
    guard(|| {
        let slot = unsafe { output(out)? };
        slot.write(ptr::null_mut());
        slot.write(Box::into_raw(Box::new(create()?)));
        Ok(KYBG_OK)
    })
}

pub unsafe fn close<T>(p: *mut T) {
    let _ = guard(|| {
        validate(p)?;
        // SAFETY: close consumes the sole handle allocated by open.
        drop(unsafe { Box::from_raw(p) });
        Ok(KYBG_OK)
    });
}

#[test]
fn panic_becomes_status() {
    assert_eq!(KYBG_PANIC, guard(|| panic!("boundary")));
}
