use std::num::NonZeroU32;
use std::time::Duration;

use windows::Foundation::TimeSpan;
use windows::Graphics::Capture::GraphicsCaptureSession;
use windows::Graphics::SizeInt32;
use windows::Win32::Foundation::HWND;
use windows::Win32::UI::WindowsAndMessaging::{
    GetWindowThreadProcessId, IsIconic, IsWindow, IsWindowVisible,
};

use super::{Frame, Result, Signal, Size, Target, error};

pub(super) fn validate(target: Target) -> Result<()> {
    validate_identity(target)?;
    if !is_visible(target) {
        return Err(error(
            "Target window is unavailable or no longer belongs to the selected process",
        ));
    }
    Ok(())
}

pub(super) fn validate_identity(target: Target) -> Result<()> {
    let hwnd = HWND(target.hwnd as *mut _);
    let mut pid = 0;
    unsafe {
        if target.hwnd == 0
            || target.pid == 0
            || !IsWindow(Some(hwnd)).as_bool()
            || GetWindowThreadProcessId(hwnd, Some(&mut pid)) == 0
            || pid != target.pid
        {
            return Err(error(
                "Target window is unavailable or no longer belongs to the selected process",
            ));
        }
    }
    Ok(())
}

pub(super) fn is_visible(target: Target) -> bool {
    let hwnd = HWND(target.hwnd as *mut _);
    unsafe { IsWindowVisible(hwnd).as_bool() && !IsIconic(hwnd).as_bool() }
}

pub(super) fn checked_size(size: SizeInt32) -> Result<Size> {
    if size.Width <= 0 || size.Height <= 0 {
        return Err(error("Capture window has an invalid size"));
    }
    Ok(Size {
        width: size.Width as u32,
        height: size.Height as u32,
    })
}

pub(super) fn accept_frame(target: Target, signal: &Signal, frame: Frame) -> Result<Option<Frame>> {
    // Notifications may coalesce while another frame remains queued.
    {
        let mut state = signal.0.lock().unwrap_or_else(|e| e.into_inner());
        if state.closed {
            return Err(error("Capture window was closed"));
        }
        state.arrived = true;
    }
    validate_identity(target)?;
    if is_visible(target) {
        Ok(Some(frame))
    } else {
        Ok(None)
    }
}

pub(super) fn wait_hidden(signal: &Signal, timeout: Duration) {
    let (lock, wake) = &**signal;
    let state = lock.lock().unwrap_or_else(|e| e.into_inner());
    let _ = wake
        .wait_timeout_while(state, timeout, |state| !state.closed)
        .unwrap_or_else(|e| e.into_inner());
}

// Request twice the output cadence to tolerate capture jitter without unlimited updates.
pub(super) fn configure_interval(session: &GraphicsCaptureSession, rate: NonZeroU32) -> Result<()> {
    const TICKS_PER_SECOND: u64 = 10_000_000;
    let ticks = (TICKS_PER_SECOND / (u64::from(rate.get()) * 2)).max(1);
    let interval = TimeSpan {
        duration: ticks as i64,
    };
    if let Err(err) = session.SetMinUpdateInterval(interval) {
        match err.code().0 as u32 {
            0x80004001 | 0x80004002 | 0x80070032 => {}
            _ => return Err(err.into()),
        }
    }
    Ok(())
}
