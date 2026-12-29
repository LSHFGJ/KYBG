use super::*;
use windows::{Win32::Foundation::HMODULE, core::Interface};

const FALLBACK_CAP: u64 = 512 << 20;

pub struct Device {
    pub raw: ID3D11Device,
    pub ctx: ID3D11DeviceContext,
    pub shaders: shader::Shaders,
    pub cap: u64,
    pub readonly: ID3D11DepthStencilState,
    constants: ID3D11Buffer,
    raster: ID3D11RasterizerState,
    pub raster_biased: ID3D11RasterizerState,
}

fn hardware() -> Win<ID3D11Device> {
    let mut raw = None;
    unsafe {
        D3D11CreateDevice(
            None,
            D3D_DRIVER_TYPE_HARDWARE,
            HMODULE::default(),
            D3D11_CREATE_DEVICE_BGRA_SUPPORT | D3D11_CREATE_DEVICE_SINGLETHREADED,
            Some(&[D3D_FEATURE_LEVEL_11_0]),
            D3D11_SDK_VERSION,
            Some(&mut raw),
            None,
            None,
        )?;
    }
    required(raw)
}

fn cap(adapter: &IDXGIAdapter, requested: u64) -> u64 {
    let mut info = DXGI_QUERY_VIDEO_MEMORY_INFO::default();
    let available = adapter.cast::<IDXGIAdapter3>().and_then(|gpu| unsafe {
        gpu.QueryVideoMemoryInfo(0, DXGI_MEMORY_SEGMENT_GROUP_LOCAL, &mut info)
    });
    let limit = if available.is_ok() && info.Budget > 0 {
        (info.Budget / 10 * 7).saturating_sub(info.CurrentUsage)
    } else {
        FALLBACK_CAP
    };
    if requested == 0 {
        limit
    } else {
        requested.min(limit)
    }
}

fn depth_readonly(raw: &ID3D11Device) -> Win<ID3D11DepthStencilState> {
    let mut state = None;
    let spec = D3D11_DEPTH_STENCIL_DESC {
        DepthEnable: true.into(),
        DepthWriteMask: D3D11_DEPTH_WRITE_MASK_ZERO,
        DepthFunc: D3D11_COMPARISON_LESS_EQUAL,
        ..Default::default()
    };
    unsafe { raw.CreateDepthStencilState(&spec, Some(&mut state))? };
    required(state)
}

impl Device {
    pub fn new(desc: KybgViewDesc) -> Win<Self> {
        let raw = hardware()?;
        let ctx = unsafe { raw.GetImmediateContext()? };
        let adapter = unsafe { raw.cast::<IDXGIDevice>()?.GetAdapter()? };
        let cap = cap(&adapter, desc.video_cap_bytes);
        let (mut raster, mut raster_biased, mut constants) = (None, None, None);
        let mode = D3D11_RASTERIZER_DESC {
            FillMode: D3D11_FILL_SOLID,
            CullMode: D3D11_CULL_NONE,
            DepthClipEnable: true.into(),
            ..Default::default()
        };
        let biased_mode = D3D11_RASTERIZER_DESC {
            FillMode: D3D11_FILL_SOLID,
            CullMode: D3D11_CULL_NONE,
            DepthBias: -24,
            DepthBiasClamp: -0.00005,
            SlopeScaledDepthBias: -1.0,
            DepthClipEnable: true.into(),
            ..Default::default()
        };
        let uniform = D3D11_BUFFER_DESC {
            ByteWidth: size_of::<Uniform>() as u32,
            Usage: D3D11_USAGE_DYNAMIC,
            BindFlags: D3D11_BIND_CONSTANT_BUFFER.0 as u32,
            CPUAccessFlags: D3D11_CPU_ACCESS_WRITE.0 as u32,
            ..Default::default()
        };
        unsafe {
            raw.CreateRasterizerState(&mode, Some(&mut raster))?;
            raw.CreateRasterizerState(&biased_mode, Some(&mut raster_biased))?;
            raw.CreateBuffer(&uniform, None, Some(&mut constants))?;
        }
        Ok(Self {
            shaders: shader::Shaders::new(&raw)?,
            cap,
            ctx,
            readonly: depth_readonly(&raw)?,
            raw,
            raster: required(raster)?,
            raster_biased: required(raster_biased)?,
            constants: required(constants)?,
        })
    }

    pub fn set_depth_bias(&self, biased: bool) {
        let state = if biased {
            &self.raster_biased
        } else {
            &self.raster
        };
        unsafe { self.ctx.RSSetState(state) };
    }

    pub fn begin(&self) {
        let buffers = [Some(self.constants.clone())];
        unsafe {
            self.ctx.RSSetState(&self.raster);
            self.ctx.VSSetConstantBuffers(0, Some(&buffers));
            self.ctx.PSSetConstantBuffers(0, Some(&buffers));
            self.ctx
                .IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
        }
    }

    pub fn viewport(&self, size: [u32; 2]) {
        let view = D3D11_VIEWPORT {
            Width: size[0] as f32,
            Height: size[1] as f32,
            MaxDepth: 1.,
            ..Default::default()
        };
        unsafe { self.ctx.RSSetViewports(Some(&[view])) };
    }

    pub fn uniform(&self, data: &Uniform) {
        let mut mapped = D3D11_MAPPED_SUBRESOURCE::default();
        // SAFETY: constants is D3D11_USAGE_DYNAMIC | D3D11_CPU_ACCESS_WRITE with size_of::<Uniform>().
        unsafe {
            if self
                .ctx
                .Map(
                    &self.constants,
                    0,
                    D3D11_MAP_WRITE_DISCARD,
                    0,
                    Some(&mut mapped),
                )
                .is_ok()
            {
                std::ptr::copy_nonoverlapping(
                    data.as_ptr(),
                    mapped.pData.cast::<f32>(),
                    data.len(),
                );
                self.ctx.Unmap(&self.constants, 0);
            }
        }
    }

    pub fn vertex_pixel(&self, vertex: &ID3D11VertexShader, pixel: &ID3D11PixelShader) {
        unsafe {
            self.ctx.VSSetShader(vertex, None);
            self.ctx.PSSetShader(pixel, None);
        }
    }
}

impl Drop for Device {
    fn drop(&mut self) {
        unsafe {
            self.ctx.ClearState();
            self.ctx.Flush();
        }
    }
}
