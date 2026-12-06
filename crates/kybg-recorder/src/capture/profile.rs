use windows::Win32::Foundation::{E_NOINTERFACE, HWND};
use windows::Win32::Graphics::Dxgi::Common::{
    DXGI_COLOR_SPACE_RGB_FULL_G22_NONE_P709, DXGI_COLOR_SPACE_RGB_FULL_G2084_NONE_P2020,
};
use windows::Win32::Graphics::Dxgi::{
    CreateDXGIFactory1, DXGI_ERROR_NOT_FOUND, IDXGIAdapter1, IDXGIFactory1, IDXGIOutput,
    IDXGIOutput6,
};
use windows::Win32::Graphics::Gdi::{HMONITOR, MONITOR_DEFAULTTONEAREST, MonitorFromWindow};
use windows::Win32::UI::WindowsAndMessaging::{GetWindowThreadProcessId, IsWindow};
use windows::core::Interface;

use super::{ColorProfile, Result, Target};

pub(super) struct DisplayProfile {
    target: Target,
    factory: IDXGIFactory1,
    monitor: HMONITOR,
    output: Option<DisplayOutput>,
    hdr: bool,
}

struct DisplayOutput {
    base: IDXGIOutput,
    advanced: Option<IDXGIOutput6>,
}

impl DisplayProfile {
    pub(super) fn open(target: Target) -> Result<Self> {
        let monitor = window_monitor(target)?;
        let factory = unsafe { CreateDXGIFactory1()? };
        let output = find_output(&factory, monitor)?;
        let hdr = output.is_hdr(monitor)?;
        Ok(Self {
            target,
            factory,
            monitor,
            output: Some(output),
            hdr,
        })
    }

    pub(super) fn current(&mut self) -> Result<ColorProfile> {
        let monitor = window_monitor(self.target)?;
        let stale = !unsafe { self.factory.IsCurrent().as_bool() };
        if stale || monitor != self.monitor || self.output.is_none() {
            let factory = if stale {
                unsafe { CreateDXGIFactory1()? }
            } else {
                self.factory.clone()
            };
            let output = find_output(&factory, monitor)?;
            self.factory = factory;
            self.monitor = monitor;
            self.output = Some(output);
        }
        let result = self
            .output
            .as_ref()
            .ok_or("Display output is unavailable")?
            .is_hdr(monitor);
        match result {
            Ok(hdr) => self.hdr = hdr,
            Err(error) => {
                self.output = None;
                return Err(error);
            }
        }
        Ok(if self.hdr {
            ColorProfile::Hdr
        } else {
            ColorProfile::Sdr
        })
    }
}

fn window_monitor(target: Target) -> Result<HMONITOR> {
    let hwnd = HWND(target.hwnd as *mut _);
    let mut pid = 0;
    unsafe {
        if target.hwnd == 0
            || target.pid == 0
            || !IsWindow(Some(hwnd)).as_bool()
            || GetWindowThreadProcessId(hwnd, Some(&mut pid)) == 0
            || pid != target.pid
        {
            return Err("Target window is unavailable or belongs to another process".into());
        }
        let monitor = MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST);
        if monitor.is_invalid() {
            return Err("No monitor is associated with the target window".into());
        }
        Ok(monitor)
    }
}

fn find_output(factory: &IDXGIFactory1, monitor: HMONITOR) -> Result<DisplayOutput> {
    let mut index = 0;
    loop {
        let adapter = match unsafe { factory.EnumAdapters1(index) } {
            Ok(adapter) => adapter,
            Err(error) if error.code() == DXGI_ERROR_NOT_FOUND => break,
            Err(error) => return Err(error.into()),
        };
        if let Some(output) = output_on_adapter(&adapter, monitor)? {
            return DisplayOutput::new(output);
        }
        index += 1;
    }
    Err("The target monitor has no active DXGI output".into())
}

fn output_on_adapter(adapter: &IDXGIAdapter1, monitor: HMONITOR) -> Result<Option<IDXGIOutput>> {
    let mut index = 0;
    loop {
        let output = match unsafe { adapter.EnumOutputs(index) } {
            Ok(output) => output,
            Err(error) if error.code() == DXGI_ERROR_NOT_FOUND => return Ok(None),
            Err(error) => return Err(error.into()),
        };
        let description = unsafe { output.GetDesc()? };
        if description.AttachedToDesktop.as_bool() && description.Monitor == monitor {
            return Ok(Some(output));
        }
        index += 1;
    }
}

impl DisplayOutput {
    fn new(base: IDXGIOutput) -> Result<Self> {
        let advanced = match base.cast() {
            Ok(output) => Some(output),
            Err(error) if error.code() == E_NOINTERFACE => None,
            Err(error) => return Err(error.into()),
        };
        Ok(Self { base, advanced })
    }

    fn is_hdr(&self, monitor: HMONITOR) -> Result<bool> {
        let Some(output) = &self.advanced else {
            let info = unsafe { self.base.GetDesc()? };
            if !info.AttachedToDesktop.as_bool() || info.Monitor != monitor {
                return Err("The target monitor output is no longer active".into());
            }
            return Ok(false);
        };
        let info = unsafe { output.GetDesc1()? };
        if !info.AttachedToDesktop.as_bool() || info.Monitor != monitor {
            return Err("The target monitor output is no longer active".into());
        }
        match info.ColorSpace {
            DXGI_COLOR_SPACE_RGB_FULL_G2084_NONE_P2020 => Ok(true),
            DXGI_COLOR_SPACE_RGB_FULL_G22_NONE_P709 => Ok(false),
            _ => Err("The target monitor reports an unsupported color space".into()),
        }
    }
}
