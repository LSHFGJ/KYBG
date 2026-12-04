use std::cell::UnsafeCell;
use std::fs::File;
use std::io::{self, Read, Write};
use std::mem::zeroed;
use std::os::windows::io::AsRawHandle;
use std::ptr::{null, null_mut};
use std::time::Instant;

use windows_sys::Win32::Foundation::{
    CloseHandle, ERROR_IO_PENDING, ERROR_PIPE_CONNECTED, HANDLE, WAIT_OBJECT_0, WAIT_TIMEOUT,
};
use windows_sys::Win32::Storage::FileSystem::{ReadFile, WriteFile};
use windows_sys::Win32::System::IO::{CancelIoEx, GetOverlappedResult, OVERLAPPED};
use windows_sys::Win32::System::Pipes::ConnectNamedPipe;
use windows_sys::Win32::System::Threading::{CreateEventW, INFINITE, WaitForSingleObject};

struct Operation {
    // The kernel may mutate this while the operation is pending. After submission,
    // the operation stays at its stack address until completion or cancellation joins.
    overlapped: UnsafeCell<OVERLAPPED>,
    event: HANDLE,
}

impl Operation {
    fn new() -> io::Result<Self> {
        // SAFETY: Null security and name pointers select a private, unnamed event.
        let event = unsafe { CreateEventW(null(), 1, 0, null()) };
        if event.is_null() {
            return Err(io::Error::last_os_error());
        }
        // SAFETY: An all-zero OVERLAPPED with a valid event is valid for pipe I/O.
        let mut overlapped: OVERLAPPED = unsafe { zeroed() };
        overlapped.hEvent = event;
        Ok(Self {
            overlapped: UnsafeCell::new(overlapped),
            event,
        })
    }

    fn finish(&self, pipe: &File, timeout: u32) -> io::Result<u32> {
        let handle = pipe.as_raw_handle();
        // SAFETY: The event and pipe remain open, and the operation remains live until completion.
        let wait = unsafe { WaitForSingleObject(self.event, timeout) };
        if wait != WAIT_OBJECT_0 {
            let error = if wait == WAIT_TIMEOUT {
                io::Error::new(io::ErrorKind::TimedOut, "Connection deadline reached")
            } else {
                io::Error::last_os_error()
            };
            // SAFETY: This exact operation was issued on this handle. Waiting for its completion
            // keeps the OVERLAPPED, event, and caller's buffer alive even if cancellation races.
            unsafe {
                CancelIoEx(handle, self.overlapped.get());
                let mut transferred = 0;
                GetOverlappedResult(handle, self.overlapped.get(), &mut transferred, 1);
            }
            return Err(error);
        }
        let mut transferred = 0;
        // SAFETY: The event signaled completion of this operation and output points to a u32.
        if unsafe { GetOverlappedResult(handle, self.overlapped.get(), &mut transferred, 0) } == 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(transferred)
    }
}

impl Drop for Operation {
    fn drop(&mut self) {
        // SAFETY: All pending I/O has completed before the operation is dropped.
        unsafe {
            CloseHandle(self.event);
        }
    }
}

fn started(result: i32, connected_ok: bool) -> io::Result<bool> {
    if result != 0 {
        return Ok(true);
    }
    let error = io::Error::last_os_error();
    match error.raw_os_error().map(|value| value as u32) {
        Some(ERROR_IO_PENDING) => Ok(true),
        Some(ERROR_PIPE_CONNECTED) if connected_ok => Ok(false),
        _ => Err(error),
    }
}

pub(super) fn connect(pipe: &File) -> io::Result<()> {
    let operation = Operation::new()?;
    // SAFETY: The pipe is overlapped, and operation remains valid through finish.
    let result = unsafe { ConnectNamedPipe(pipe.as_raw_handle(), operation.overlapped.get()) };
    if started(result, true)? {
        operation.finish(pipe, INFINITE)?;
    }
    Ok(())
}

fn remaining(deadline: Instant) -> io::Result<u32> {
    let duration = deadline
        .checked_duration_since(Instant::now())
        .filter(|value| !value.is_zero())
        .ok_or_else(|| io::Error::new(io::ErrorKind::TimedOut, "Connection deadline reached"))?;
    Ok(duration
        .as_millis()
        .saturating_add(1)
        .min((INFINITE - 1) as u128) as u32)
}

pub(super) struct PipeIo<'a> {
    pub pipe: &'a File,
    pub deadline: Instant,
}

impl Read for PipeIo<'_> {
    fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
        if buffer.is_empty() {
            return Ok(0);
        }
        remaining(self.deadline)?;
        let operation = Operation::new()?;
        let length = buffer.len().min(u32::MAX as usize) as u32;
        // SAFETY: The buffer, pipe, and OVERLAPPED stay valid until finish completes or cancels.
        let result = unsafe {
            ReadFile(
                self.pipe.as_raw_handle(),
                buffer.as_mut_ptr(),
                length,
                null_mut(),
                operation.overlapped.get(),
            )
        };
        started(result, false)?;
        operation
            .finish(self.pipe, remaining(self.deadline).unwrap_or(0))
            .map(|n| n as usize)
    }
}

impl Write for PipeIo<'_> {
    fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
        if buffer.is_empty() {
            return Ok(0);
        }
        remaining(self.deadline)?;
        let operation = Operation::new()?;
        let length = buffer.len().min(u32::MAX as usize) as u32;
        // SAFETY: The buffer, pipe, and OVERLAPPED stay valid until finish completes or cancels.
        let result = unsafe {
            WriteFile(
                self.pipe.as_raw_handle(),
                buffer.as_ptr(),
                length,
                null_mut(),
                operation.overlapped.get(),
            )
        };
        started(result, false)?;
        operation
            .finish(self.pipe, remaining(self.deadline).unwrap_or(0))
            .map(|n| n as usize)
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
