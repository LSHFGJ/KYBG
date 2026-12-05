use std::ffi::c_void;
use std::fs::File;
use std::io;
use std::mem::{size_of, zeroed};
use std::os::windows::io::{AsRawHandle, FromRawHandle};
use std::ptr::null_mut;
use std::sync::mpsc::{SyncSender, sync_channel};
use std::thread;
use std::time::{Duration, Instant};

mod overlapped;

#[cfg(test)]
mod expiry_tests;

use windows_sys::Win32::Foundation::{
    CloseHandle, ERROR_NO_DATA, HANDLE, INVALID_HANDLE_VALUE, LocalFree,
};
use windows_sys::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW, SDDL_REVISION_1,
};
use windows_sys::Win32::Security::{
    GetTokenInformation, SECURITY_ATTRIBUTES, TOKEN_QUERY, TOKEN_USER, TokenUser,
};
use windows_sys::Win32::Storage::FileSystem::{
    FILE_FLAG_FIRST_PIPE_INSTANCE, FILE_FLAG_OVERLAPPED, PIPE_ACCESS_DUPLEX,
};
use windows_sys::Win32::System::Pipes::{
    CreateNamedPipeW, DisconnectNamedPipe, PIPE_REJECT_REMOTE_CLIENTS, PIPE_TYPE_BYTE, PIPE_WAIT,
};
use windows_sys::Win32::System::Threading::{GetCurrentProcess, OpenProcessToken};

const PIPE_BUFFER_SIZE: u32 = 65_536 + 4;
const MAX_PIPE_INSTANCES: u32 = 16;
const MAX_CLIENTS: usize = MAX_PIPE_INSTANCES as usize - 1;
const CONNECTION_LIFETIME: Duration = Duration::from_secs(30);

fn failure() -> io::Error {
    io::Error::last_os_error()
}

struct OwnedHandle(HANDLE);
impl Drop for OwnedHandle {
    fn drop(&mut self) {
        unsafe {
            CloseHandle(self.0);
        }
    }
}

struct LocalAllocation(*mut c_void);
impl Drop for LocalAllocation {
    fn drop(&mut self) {
        unsafe {
            LocalFree(self.0);
        }
    }
}

fn wide(value: &str) -> Vec<u16> {
    value.encode_utf16().chain(Some(0)).collect()
}

fn current_user_sid() -> io::Result<String> {
    let mut token = null_mut();
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) } == 0 {
        return Err(failure());
    }
    let token = OwnedHandle(token);
    let mut size = 0;
    unsafe {
        GetTokenInformation(token.0, TokenUser, null_mut(), 0, &mut size);
    }
    if size == 0 {
        return Err(failure());
    }
    let words = (size as usize).div_ceil(size_of::<usize>());
    let mut buffer = vec![0usize; words];
    if unsafe {
        GetTokenInformation(
            token.0,
            TokenUser,
            buffer.as_mut_ptr().cast(),
            size,
            &mut size,
        )
    } == 0
    {
        return Err(failure());
    }
    let user = unsafe { &*buffer.as_ptr().cast::<TOKEN_USER>() };
    let mut sid = null_mut();
    if unsafe { ConvertSidToStringSidW(user.User.Sid, &mut sid) } == 0 {
        return Err(failure());
    }
    let _allocation = LocalAllocation(sid.cast());
    let mut length = 0;
    while unsafe { *sid.add(length) } != 0 {
        length += 1;
    }
    String::from_utf16(unsafe { std::slice::from_raw_parts(sid, length) })
        .map_err(|_| io::Error::new(io::ErrorKind::InvalidData, "Invalid user SID"))
}

fn security(sid: &str) -> io::Result<LocalAllocation> {
    let descriptor = wide(&format!("D:P(A;;GA;;;{sid})"));
    let mut result = null_mut();
    if unsafe {
        ConvertStringSecurityDescriptorToSecurityDescriptorW(
            descriptor.as_ptr(),
            SDDL_REVISION_1,
            &mut result,
            null_mut(),
        )
    } == 0
    {
        return Err(failure());
    }
    Ok(LocalAllocation(result))
}

fn create_pipe(name: &str, descriptor: &LocalAllocation, first: bool) -> io::Result<File> {
    let name = wide(&format!(r"\\.\pipe\{name}"));
    let mut attributes: SECURITY_ATTRIBUTES = unsafe { zeroed() };
    attributes.nLength = size_of::<SECURITY_ATTRIBUTES>() as u32;
    attributes.lpSecurityDescriptor = descriptor.0;
    let handle = unsafe {
        CreateNamedPipeW(
            name.as_ptr(),
            PIPE_ACCESS_DUPLEX
                | FILE_FLAG_OVERLAPPED
                | if first {
                    FILE_FLAG_FIRST_PIPE_INSTANCE
                } else {
                    0
                },
            PIPE_TYPE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
            MAX_PIPE_INSTANCES,
            PIPE_BUFFER_SIZE,
            PIPE_BUFFER_SIZE,
            0,
            &attributes,
        )
    };
    if handle == INVALID_HANDLE_VALUE {
        return Err(failure());
    }
    Ok(unsafe { File::from_raw_handle(handle) })
}

struct Permit(SyncSender<()>);

impl Drop for Permit {
    fn drop(&mut self) {
        let _ = self.0.send(());
    }
}

fn connect(pipe: &File) -> io::Result<()> {
    let handle = pipe.as_raw_handle();
    loop {
        match overlapped::connect(pipe) {
            Ok(()) => return Ok(()),
            Err(error) if error.raw_os_error() == Some(ERROR_NO_DATA as i32) => unsafe {
                DisconnectNamedPipe(handle);
            },
            Err(error) => return Err(error),
        }
    }
}

fn serve_client(pipe: File, permit: Permit, deadline: Instant) {
    let mut reader = overlapped::PipeIo {
        pipe: &pipe,
        deadline,
    };
    let mut writer = overlapped::PipeIo {
        pipe: &pipe,
        deadline,
    };
    let _ = super::serve(&mut reader, &mut writer);
    unsafe {
        DisconnectNamedPipe(pipe.as_raw_handle());
    }
    drop(pipe);
    drop(permit);
}

pub fn run(name: Option<&str>) -> io::Result<()> {
    run_with_lifetime(name, CONNECTION_LIFETIME)
}

fn run_with_lifetime(name: Option<&str>, lifetime: Duration) -> io::Result<()> {
    let sid = current_user_sid()?;
    let default_name = format!("kybg-recorder-{sid}");
    let descriptor = security(&sid)?;
    let name = name.unwrap_or(&default_name);
    let first = create_pipe(name, &descriptor, true)?;
    let _exclusive = first.try_clone()?;
    let mut first = Some(first);
    let (sender, receiver) = sync_channel(MAX_CLIENTS);
    for _ in 0..MAX_CLIENTS {
        sender.send(()).map_err(|_| io::ErrorKind::BrokenPipe)?;
    }
    loop {
        receiver.recv().map_err(|_| io::ErrorKind::BrokenPipe)?;
        let permit = Permit(sender.clone());
        let pipe = match first.take() {
            Some(pipe) => pipe,
            None => create_pipe(name, &descriptor, false)?,
        };
        connect(&pipe)?;
        let deadline = Instant::now() + lifetime;
        thread::Builder::new().spawn(move || serve_client(pipe, permit, deadline))?;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs::OpenOptions;
    use std::io::Write;
    use std::sync::mpsc;
    use std::time::{Duration, Instant};

    const TIMEOUT: Duration = Duration::from_secs(5);
    const RETRY_INTERVAL: Duration = Duration::from_millis(10);

    pub(super) fn open_client(name: &str) -> io::Result<File> {
        let deadline = Instant::now() + TIMEOUT;
        let path = format!(r"\\.\pipe\{name}");
        loop {
            match OpenOptions::new().read(true).write(true).open(&path) {
                Ok(pipe) => return Ok(pipe),
                Err(error) if Instant::now() >= deadline => return Err(error),
                Err(_) => thread::sleep(RETRY_INTERVAL),
            }
        }
    }

    pub(super) fn request(name: &str, method: &str) -> io::Result<Vec<u8>> {
        let mut pipe = open_client(name)?;
        let request = format!(r#"{{"version":1,"id":"test-1","method":"{method}"}}"#);
        recording_core::write_frame(&mut pipe, request.as_bytes())?;
        recording_core::read_frame(&mut pipe)?
            .ok_or_else(|| io::Error::new(io::ErrorKind::UnexpectedEof, "Missing response"))
    }

    #[test]
    fn stalled_client_does_not_block_other_clients() {
        let name = format!("kybg-test-{}", std::process::id());
        let server_name = name.clone();
        thread::spawn(move || {
            let _ = run(Some(&server_name));
        });
        let mut stalled = open_client(&name).unwrap();
        stalled.write_all(&[10, 0]).unwrap();
        let descriptor = security(&current_user_sid().unwrap()).unwrap();
        assert!(create_pipe(&name, &descriptor, true).is_err());
        let (sender, receiver) = mpsc::channel();
        thread::spawn(move || {
            let result = request(&name, "hello")
                .and_then(|hello| request(&name, "status").map(|status| (hello, status)));
            let _ = sender.send(result);
        });
        let (hello, status) = receiver.recv_timeout(TIMEOUT).unwrap().unwrap();
        assert!(String::from_utf8(hello).unwrap().contains("capabilities"));
        assert!(String::from_utf8(status).unwrap().contains("idle"));
    }
}
