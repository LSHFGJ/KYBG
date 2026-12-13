use super::*;
use std::ffi::CStr;
use windows::{Win32::Graphics::Direct3D::Fxc::D3DCompile, core::PCSTR};

const GEOMETRY: &[u8] = include_bytes!("geometry.hlsl");
const SURFACE: &[u8] = include_bytes!("surface.hlsl");

fn compile(source: &[u8], entry: &CStr, profile: &CStr) -> Win<ID3DBlob> {
    let mut blob = None;
    let mut errors = None;
    // SAFETY: D3DCompile synchronously consumes the slice and terminated names.
    unsafe {
        D3DCompile(
            source.as_ptr().cast(),
            source.len(),
            PCSTR::null(),
            None,
            None,
            PCSTR(entry.as_ptr().cast()),
            PCSTR(profile.as_ptr().cast()),
            0,
            0,
            &mut blob,
            Some(&mut errors),
        )?;
    }
    required(blob)
}

fn code(blob: &ID3DBlob) -> &[u8] {
    // SAFETY: the owned compiler blob stays alive for the lifetime of this slice.
    unsafe { std::slice::from_raw_parts(blob.GetBufferPointer().cast(), blob.GetBufferSize()) }
}

fn vertex(device: &ID3D11Device, source: &[u8], entry: &CStr) -> Win<ID3D11VertexShader> {
    let bytes = compile(source, entry, c"vs_5_0")?;
    let mut shader = None;
    unsafe { device.CreateVertexShader(code(&bytes), None, Some(&mut shader))? };
    required(shader)
}

fn pixel(device: &ID3D11Device, source: &[u8], entry: &CStr) -> Win<ID3D11PixelShader> {
    let bytes = compile(source, entry, c"ps_5_0")?;
    let mut shader = None;
    unsafe { device.CreatePixelShader(code(&bytes), None, Some(&mut shader))? };
    required(shader)
}

pub struct Shaders {
    pub mesh: ID3D11VertexShader,
    pub surface: ID3D11PixelShader,
    pub screen: ID3D11VertexShader,
    pub ao: ID3D11PixelShader,
    pub shade: ID3D11PixelShader,
    pub trail: ID3D11VertexShader,
    pub line: ID3D11PixelShader,
    pub marker: ID3D11VertexShader,
    pub dot: ID3D11PixelShader,
}

impl Shaders {
    pub fn new(device: &ID3D11Device) -> Win<Self> {
        Ok(Self {
            mesh: vertex(device, GEOMETRY, c"meshVS")?,
            surface: pixel(device, GEOMETRY, c"meshPS")?,
            screen: vertex(device, SURFACE, c"screenVS")?,
            ao: pixel(device, SURFACE, c"aoPS")?,
            shade: pixel(device, SURFACE, c"shadePS")?,
            trail: vertex(device, GEOMETRY, c"lineVS")?,
            line: pixel(device, GEOMETRY, c"linePS")?,
            marker: vertex(device, GEOMETRY, c"markerVS")?,
            dot: pixel(device, GEOMETRY, c"markerPS")?,
        })
    }
}

#[test]
fn compile_all_stages() {
    for entry in [c"meshVS", c"lineVS", c"markerVS"] {
        compile(GEOMETRY, entry, c"vs_5_0").unwrap();
    }
    for entry in [c"meshPS", c"linePS", c"markerPS"] {
        compile(GEOMETRY, entry, c"ps_5_0").unwrap();
    }
    compile(SURFACE, c"screenVS", c"vs_5_0").unwrap();
    for entry in [c"shadePS", c"aoPS"] {
        compile(SURFACE, entry, c"ps_5_0").unwrap();
    }
}
