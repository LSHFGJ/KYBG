mod basemap;
mod device;
mod mesh;
mod output;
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
const MUTEX_TIMEOUT_MS: u32 = 50;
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
    generation: u64,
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
        generation: 0,
    }))
}

impl Native {
    fn resize(&mut self, size: [u32; 2]) -> Win<()> {
        if size != self.size || self.output.is_none() {
            unsafe { self.gpu.ctx.ClearState() };
            self.targets = None;
            if let Some(out) = self.output.as_mut() {
                out.recreate(&self.gpu, size)?;
                self.generation = out.generation();
            } else {
                let out = SharedOutput::new(&self.gpu, size, self.generation + 1)?;
                self.generation = out.generation();
                self.output = Some(out);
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
        let output = self.output.as_ref().unwrap();
        let guard = output.acquire(0, MUTEX_TIMEOUT_MS)?;
        let targets = self.targets.as_ref().unwrap();
        let result = (|| {
            gpu.begin();
            if frame.flags & SCENE != 0 {
                targets.geometry(gpu);
                self.meshes.draw(gpu, frame).map_err(error)?;
                targets.shade(gpu, frame)?;
            }
            targets.composite(gpu, output);
            self.overlay.draw(gpu, frame.state).map_err(error)?;
            unsafe { gpu.ctx.End(&gpu.done) };
            Ok(())
        })();
        unsafe { gpu.ctx.ClearState() };
        guard.release();
        unsafe { gpu.ctx.Flush() };
        result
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
