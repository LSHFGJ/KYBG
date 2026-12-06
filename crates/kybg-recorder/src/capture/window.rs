use std::io;
use std::num::NonZeroU32;
use std::sync::{Arc, Condvar, Mutex};
use std::time::{Duration, Instant};

use windows::Foundation::TypedEventHandler;
use windows::Graphics::Capture::{
    Direct3D11CaptureFrame, Direct3D11CaptureFramePool, GraphicsCaptureItem, GraphicsCaptureSession,
};
use windows::Graphics::DirectX::Direct3D11::IDirect3DDevice;
use windows::Graphics::DirectX::DirectXPixelFormat;
use windows::Graphics::SizeInt32;
use windows::Win32::Foundation::HWND;
use windows::Win32::Graphics::Direct3D11::{ID3D11Device, ID3D11Texture2D};
use windows::Win32::Graphics::Dxgi::IDXGIDevice;
use windows::Win32::System::WinRT::Direct3D11::{
    CreateDirect3D11DeviceFromDXGIDevice, IDirect3DDxgiInterfaceAccess,
};
use windows::Win32::System::WinRT::Graphics::Capture::IGraphicsCaptureItemInterop;
use windows::core::{Interface, factory};

mod target;

use super::{Result, Size, Target};
use target::{
    accept_frame, checked_size, configure_interval, is_visible, validate, validate_identity,
    wait_hidden,
};

const BUFFER_COUNT: i32 = 2;
const CHECK_INTERVAL: Duration = Duration::from_millis(100);
const FORMAT: DirectXPixelFormat = DirectXPixelFormat::R16G16B16A16Float;

type Signal = Arc<(Mutex<State>, Condvar)>;

#[derive(Default)]
struct State {
    arrived: bool,
    closed: bool,
    outstanding: usize,
}

pub struct Frame {
    pub texture: ID3D11Texture2D,
    pub size: Size,
    pub ticks: i64,
    frame: Option<Direct3D11CaptureFrame>,
    signal: Signal,
    _resources: Arc<Resources>,
}

impl Drop for Frame {
    fn drop(&mut self) {
        if let Some(frame) = self.frame.take() {
            let _ = frame.Close();
        }
        let (lock, wake) = &*self.signal;
        let mut state = lock.lock().unwrap_or_else(|e| e.into_inner());
        state.outstanding -= 1;
        wake.notify_all();
    }
}

struct Resources {
    pool: Direct3D11CaptureFramePool,
    session: GraphicsCaptureSession,
}

impl Drop for Resources {
    fn drop(&mut self) {
        let _ = self.session.Close();
        let _ = self.pool.Close();
    }
}

pub struct WindowFrames {
    target: Target,
    device: IDirect3DDevice,
    item: GraphicsCaptureItem,
    resources: Arc<Resources>,
    signal: Signal,
    arrived_token: Option<i64>,
    closed_token: Option<i64>,
    size: Size,
    pending_size: Option<SizeInt32>,
    started: bool,
}

fn error(message: &'static str) -> Box<dyn std::error::Error + Send + Sync> {
    io::Error::other(message).into()
}

impl WindowFrames {
    pub fn open(target: Target, device: &ID3D11Device) -> Result<Self> {
        validate(target)?;
        if !GraphicsCaptureSession::IsSupported()? {
            return Err(error("Window capture is not supported"));
        }
        let interop = factory::<GraphicsCaptureItem, IGraphicsCaptureItemInterop>()?;
        let item: GraphicsCaptureItem =
            unsafe { interop.CreateForWindow(HWND(target.hwnd as *mut _))? };
        validate(target)?;
        let initial = item.Size()?;
        let size = checked_size(initial)?;
        let dxgi: IDXGIDevice = device.cast()?;
        let device: IDirect3DDevice =
            unsafe { CreateDirect3D11DeviceFromDXGIDevice(&dxgi)? }.cast()?;
        let pool =
            Direct3D11CaptureFramePool::CreateFreeThreaded(&device, FORMAT, BUFFER_COUNT, initial)?;
        let session = pool.CreateCaptureSession(&item)?;
        let mut capture = Self {
            target,
            device,
            item,
            resources: Arc::new(Resources { pool, session }),
            signal: Arc::default(),
            arrived_token: None,
            closed_token: None,
            size,
            pending_size: None,
            started: false,
        };
        capture.subscribe()?;
        // Older Windows versions do not expose this optional session property.
        if let Err(err) = capture.resources.session.SetIsCursorCaptureEnabled(false) {
            match err.code().0 as u32 {
                0x80004001 | 0x80004002 | 0x80070032 => {}
                _ => return Err(err.into()),
            }
        }
        Ok(capture)
    }

    fn subscribe(&mut self) -> Result<()> {
        let signal = self.signal.clone();
        self.arrived_token = Some(self.resources.pool.FrameArrived(&TypedEventHandler::new(
            move |_, _| {
                let (lock, wake) = &*signal;
                lock.lock().unwrap_or_else(|e| e.into_inner()).arrived = true;
                wake.notify_all();
                Ok(())
            },
        ))?);
        let signal = self.signal.clone();
        self.closed_token = Some(self.item.Closed(&TypedEventHandler::new(move |_, _| {
            let (lock, wake) = &*signal;
            lock.lock().unwrap_or_else(|e| e.into_inner()).closed = true;
            wake.notify_all();
            Ok(())
        }))?);
        Ok(())
    }

    pub fn start(&mut self, rate: NonZeroU32) -> Result<()> {
        if self.started {
            return Err(error("Capture has already started"));
        }
        validate(self.target)?;
        if self
            .signal
            .0
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .closed
        {
            return Err(error("Capture window was closed"));
        }
        configure_interval(&self.resources.session, rate)?;
        self.resources.session.StartCapture()?;
        self.started = true;
        Ok(())
    }

    pub fn size(&self) -> Size {
        self.size
    }

    pub fn ended(&self) -> bool {
        self.signal
            .0
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .closed
            || validate_identity(self.target).is_err()
    }

    pub fn next(&mut self, timeout: Duration) -> Result<Option<Frame>> {
        if !self.started {
            return Err(error("Capture has not started"));
        }
        self.next_started(timeout)
    }

    fn next_started(&mut self, timeout: Duration) -> Result<Option<Frame>> {
        let start = Instant::now();
        let mut first = true;
        loop {
            if !first && start.elapsed() >= timeout {
                return Ok(None);
            }
            first = false;
            validate_identity(self.target)?;
            let (lock, wake) = &*self.signal;
            let mut state = lock.lock().unwrap_or_else(|e| e.into_inner());
            if state.closed {
                return Err(error("Capture window was closed"));
            }
            if !is_visible(self.target) {
                drop(state);
                wait_hidden(
                    &self.signal,
                    timeout.saturating_sub(start.elapsed()).min(CHECK_INTERVAL),
                );
                continue;
            }
            if let Some(size) = self.pending_size {
                if state.outstanding == 0 {
                    state.arrived = false;
                    drop(state);
                    self.resources
                        .pool
                        .Recreate(&self.device, FORMAT, BUFFER_COUNT, size)?;
                    self.size = checked_size(size)?;
                    self.pending_size = None;
                    continue;
                }
            } else if state.arrived {
                state.arrived = false;
                drop(state);
                if let Some(frame) = self.take_frame()?
                    && let Some(frame) = accept_frame(self.target, &self.signal, frame)?
                {
                    return Ok(Some(frame));
                }
                continue;
            }
            let remaining = timeout.saturating_sub(start.elapsed());
            if remaining.is_zero() {
                return Ok(None);
            }
            let _ = wake
                .wait_timeout(state, remaining.min(CHECK_INTERVAL))
                .unwrap_or_else(|e| e.into_inner());
        }
    }

    fn take_frame(&mut self) -> Result<Option<Frame>> {
        let frame = match self.resources.pool.TryGetNextFrame() {
            Ok(frame) => frame,
            // The projection maps a successful null interface to Error::empty() (S_OK).
            Err(err) if err.code().0 == 0 => return Ok(None),
            Err(err) => return Err(err.into()),
        };
        let cleanup = frame.clone();
        let result = self.convert_frame(frame);
        if result.is_err() {
            let _ = cleanup.Close();
        }
        result
    }

    fn convert_frame(&mut self, frame: Direct3D11CaptureFrame) -> Result<Option<Frame>> {
        let content = frame.ContentSize()?;
        let size = checked_size(content)?;
        if size.width != self.size.width || size.height != self.size.height {
            frame.Close()?;
            self.pending_size = Some(content);
            return Ok(None);
        }
        let ticks = frame.SystemRelativeTime()?.duration;
        let access: IDirect3DDxgiInterfaceAccess = frame.Surface()?.cast()?;
        let texture = unsafe { access.GetInterface()? };
        self.signal
            .0
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .outstanding += 1;
        Ok(Some(Frame {
            texture,
            size,
            ticks,
            frame: Some(frame),
            signal: self.signal.clone(),
            _resources: self.resources.clone(),
        }))
    }
}

impl Drop for WindowFrames {
    fn drop(&mut self) {
        if let Some(token) = self.arrived_token.take() {
            let _ = self.resources.pool.RemoveFrameArrived(token);
        }
        if let Some(token) = self.closed_token.take() {
            let _ = self.item.RemoveClosed(token);
        }
    }
}
