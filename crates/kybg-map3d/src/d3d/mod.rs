mod device;
mod mesh;
mod overlay;
mod palette;
mod shader;
mod targets;

use crate::{
    abi::*,
    boundary::Api,
    state::{Frame, Renderer, SCENE},
};
use device::Device;
use mesh::Meshes;
use overlay::Overlay;
use targets::Targets;
use windows::{
    Win32::{
        Foundation::{E_FAIL, E_OUTOFMEMORY, HWND},
        Graphics::{
            Direct3D::*,
            Direct3D11::*,
            Dxgi::{Common::*, *},
        },
        UI::WindowsAndMessaging::{GWL_STYLE, GetWindowLongW, IsWindow, WS_CHILD},
    },
    core::Result as Win,
};

const COLOR: DXGI_FORMAT = DXGI_FORMAT_R8G8B8A8_UNORM;
const ONE: DXGI_SAMPLE_DESC = DXGI_SAMPLE_DESC {
    Count: 1,
    Quality: 0,
};
type Uniform = [f32; 44];

fn required<T>(value: Option<T>) -> Win<T> {
    value.ok_or_else(|| E_FAIL.into())
}

fn error(e: windows::core::Error) -> i32 {
    if e.code() == E_OUTOFMEMORY {
        KYBG_BUDGET
    } else {
        KYBG_IO
    }
}

struct Native {
    gpu: Device,
    targets: Option<Targets>,
    meshes: Meshes,
    overlay: Overlay,
    size: [u32; 2],
}

pub fn create_renderer(desc: KybgViewDesc) -> Api<Box<dyn Renderer>> {
    let hwnd = HWND(desc.child_hwnd as _);
    let valid = unsafe {
        IsWindow(Some(hwnd)).as_bool() && GetWindowLongW(hwnd, GWL_STYLE) as u32 & WS_CHILD.0 != 0
    };
    if !valid {
        return Err(KYBG_INVALID);
    }
    let size = [desc.width_px.max(1), desc.height_px.max(1)];
    if desc.video_cap_bytes != 0 && desc.video_cap_bytes < Targets::bytes(size) {
        return Err(KYBG_BUDGET);
    }
    let gpu = Device::new(desc).map_err(|_| KYBG_UNSUPPORTED)?;
    if gpu.cap < Targets::bytes(size) {
        return Err(KYBG_BUDGET);
    }
    Ok(Box::new(Native {
        gpu,
        size,
        targets: None,
        meshes: Meshes::default(),
        overlay: Overlay::default(),
    }))
}

impl Native {
    fn resize(&mut self, size: [u32; 2]) -> Win<()> {
        if size != self.size {
            self.targets = None;
            unsafe {
                self.gpu.ctx.ClearState();
                self.gpu
                    .swap
                    .ResizeBuffers(0, size[0], size[1], COLOR, DXGI_SWAP_CHAIN_FLAG(0))?;
            }
            self.size = size;
        }
        if self.targets.is_none() {
            self.targets = Some(Targets::new(&self.gpu, size)?);
        }
        Ok(())
    }

    fn render(&mut self, frame: &Frame) -> Api<()> {
        self.resize(frame.state.size).map_err(error)?;
        let gpu = &self.gpu;
        let targets = self.targets.as_ref().unwrap();
        gpu.begin();
        if frame.flags & SCENE != 0 {
            targets.geometry(gpu);
            self.meshes.draw(gpu, frame).map_err(error)?;
            targets.shade(gpu, frame.state.camera.as_ref().unwrap())?;
        }
        targets.composite(gpu).map_err(error)?;
        self.overlay.draw(gpu, frame.state).map_err(error)?;
        unsafe {
            gpu.ctx.End(&gpu.done);
            gpu.swap.Present(1, DXGI_PRESENT(0)).ok().map_err(error)?;
        }
        Ok(())
    }
}

impl Renderer for Native {
    fn ready(&self) -> Api<bool> {
        let mut done = 0u32;
        unsafe {
            self.gpu
                .ctx
                .GetData(
                    &self.gpu.done,
                    Some((&raw mut done).cast()),
                    size_of::<u32>() as u32,
                    D3D11_ASYNC_GETDATA_DONOTFLUSH.0 as u32,
                )
                .map_err(error)?;
        }
        Ok(done != 0)
    }

    fn draw(&mut self, frame: &Frame) -> Api<u64> {
        let bytes = Targets::bytes(frame.state.size)
            + Meshes::bytes(frame.world)
            + Overlay::bytes(&frame.state.tracks, &frame.state.overlay)?
            + size_of::<Uniform>() as u64;
        if bytes > self.gpu.cap {
            return Err(KYBG_BUDGET);
        }
        let result = self.render(frame);
        unsafe { self.gpu.ctx.ClearState() };
        result?;
        Ok(bytes)
    }
}
