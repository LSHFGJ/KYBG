mod basemap;
mod device;
mod mesh;
mod mesh_common;
mod mesh_overview;
mod output;
mod overlay;
mod palette;
mod shader;
mod tactical;
mod targets;

use crate::{
    abi::*,
    boundary::Api,
    state::{Frame, Renderer, SCENE},
};
use device::Device;
use mesh::Meshes;
use output::SharedOutput;
use overlay::Overlay;
use targets::Targets;
use windows::{
    Win32::{
        Foundation::{E_FAIL, E_OUTOFMEMORY},
        Graphics::{
            Direct3D::*,
            Direct3D11::*,
            Dxgi::{Common::*, *},
        },
    },
    core::Result as Win,
};

const COLOR: DXGI_FORMAT = DXGI_FORMAT_R8G8B8A8_UNORM;
const ONE: DXGI_SAMPLE_DESC = DXGI_SAMPLE_DESC {
    Count: 1,
    Quality: 0,
};
type Uniform = [f32; 52];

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
    output: Option<SharedOutput>,
    targets: Option<Targets>,
    meshes: Meshes,
    overlay: Overlay,
    size: [u32; 2],
}

pub fn create_renderer(desc: KybgViewDesc) -> Api<Box<dyn Renderer>> {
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
        output: None,
        targets: None,
        meshes: Meshes::default(),
        overlay: Overlay::default(),
        size,
    }))
}

impl Native {
    fn resize(&mut self, size: [u32; 2]) -> Win<()> {
        if size != self.size || self.output.is_none() {
            unsafe { self.gpu.ctx.ClearState() };
            self.targets = None;
            if let Some(out) = self.output.as_mut() {
                out.recreate(&self.gpu, size)?;
            } else {
                self.output = Some(SharedOutput::new(&self.gpu, size, 1)?);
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
            if let Err(e) = self.meshes.draw(gpu, frame) {
                unsafe { gpu.ctx.OMSetRenderTargets(None, None) };
                return Err(error(e));
            }
            if let Err(e) = targets.shade(gpu, frame) {
                unsafe { gpu.ctx.OMSetRenderTargets(None, None) };
                return Err(e);
            }
        }
        let output = self.output.as_mut().unwrap();
        let (idx, guard) = output.acquire_next()?;
        let slot = output.slot(idx);
        targets.composite(gpu, slot);
        let result = self.overlay.draw(gpu, frame.state).map_err(error);
        unsafe {
            if result.is_ok() {
                gpu.ctx.End(&slot.done);
            }
            gpu.ctx.OMSetRenderTargets(None, None);
        }
        guard.release();
        if result.is_ok() {
            output.commit(idx);
        }
        result
    }
}

impl Renderer for Native {
    fn ready(&self) -> Api<bool> {
        let Some(output) = &self.output else {
            return Ok(true);
        };
        output.ready(&self.gpu)
    }

    fn max_in_flight(&self) -> usize {
        2
    }

    fn poll_completed(&mut self) -> Api<usize> {
        let Some(output) = self.output.as_mut() else {
            return Ok(0);
        };
        output.poll_completed(&self.gpu)
    }

    fn has_pending_work(&self) -> bool {
        self.meshes.has_pending_uploads()
    }

    fn draw(&mut self, frame: &Frame) -> Api<u64> {
        let bytes = Targets::bytes(frame.state.size)
            + Meshes::bytes(frame.world)
            + Overlay::bytes(&frame.state.tracks, &frame.state.overlay)?
            + size_of::<Uniform>() as u64;
        if bytes > self.gpu.cap {
            return Err(KYBG_BUDGET);
        }
        self.render(frame)?;
        Ok(bytes)
    }

    fn shared(&self) -> KybgShared {
        self.output.as_ref().map_or_else(
            || KybgShared {
                bytes: size_of::<KybgShared>() as u32,
                abi: 1,
                ..Default::default()
            },
            SharedOutput::info,
        )
    }
}
