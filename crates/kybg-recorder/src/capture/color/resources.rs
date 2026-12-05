use super::super::{Result, Size};
use windows::Win32::Graphics::Direct3D::{Fxc::D3DCompile, ID3DBlob};
use windows::Win32::Graphics::Direct3D11::*;
use windows::Win32::Graphics::Dxgi::Common::*;
use windows::core::{Interface, PCSTR};

pub(super) fn create_output(
    device: &ID3D11Device,
    size: &Size,
) -> Result<(ID3D11Texture2D, [ID3D11RenderTargetView; 2])> {
    let device3: ID3D11Device3 = device
        .cast()
        .map_err(|_| "P010 plane rendering requires ID3D11Device3")?;
    let desc = D3D11_TEXTURE2D_DESC {
        Width: size.width,
        Height: size.height,
        MipLevels: 1,
        ArraySize: 1,
        Format: DXGI_FORMAT_P010,
        SampleDesc: DXGI_SAMPLE_DESC {
            Count: 1,
            Quality: 0,
        },
        Usage: D3D11_USAGE_DEFAULT,
        BindFlags: D3D11_BIND_RENDER_TARGET.0 as u32,
        ..Default::default()
    };
    let mut texture = None;
    unsafe { device.CreateTexture2D(&desc, None, Some(&mut texture)) }
        .map_err(|e| format!("P010 render target texture unsupported: {e}"))?;
    let texture = texture.ok_or("P010 texture creation returned no texture")?;
    let y = plane(&device3, &texture, 0)?;
    let uv = plane(&device3, &texture, 1)?;
    Ok((texture, [y, uv]))
}

fn plane(
    device: &ID3D11Device3,
    texture: &ID3D11Texture2D,
    index: u32,
) -> Result<ID3D11RenderTargetView> {
    let desc = D3D11_RENDER_TARGET_VIEW_DESC1 {
        Format: if index == 0 {
            DXGI_FORMAT_R16_UNORM
        } else {
            DXGI_FORMAT_R16G16_UNORM
        },
        ViewDimension: D3D11_RTV_DIMENSION_TEXTURE2D,
        Anonymous: D3D11_RENDER_TARGET_VIEW_DESC1_0 {
            Texture2D: D3D11_TEX2D_RTV1 {
                MipSlice: 0,
                PlaneSlice: index,
            },
        },
    };
    let mut view = None;
    unsafe { device.CreateRenderTargetView1(texture, Some(&desc), Some(&mut view)) }
        .map_err(|e| format!("P010 plane {index} render target unsupported: {e}"))?;
    Ok(view
        .ok_or("P010 plane view creation returned no view")?
        .cast()?)
}

fn compile(entry: &'static [u8], target: &'static [u8]) -> Result<ID3DBlob> {
    let source = include_bytes!("convert.hlsl");
    let mut code = None;
    let mut errors = None;
    let result = unsafe {
        D3DCompile(
            source.as_ptr().cast(),
            source.len(),
            PCSTR::null(),
            None,
            None,
            PCSTR(entry.as_ptr()),
            PCSTR(target.as_ptr()),
            0,
            0,
            &mut code,
            Some(&mut errors),
        )
    };
    if let Err(error) = result {
        let detail = errors
            .map(|blob: ID3DBlob| unsafe {
                String::from_utf8_lossy(std::slice::from_raw_parts(
                    blob.GetBufferPointer().cast(),
                    blob.GetBufferSize(),
                ))
                .into_owned()
            })
            .unwrap_or_default();
        return Err(format!("HDR shader compilation failed: {error}: {detail}").into());
    }
    code.ok_or_else(|| "HDR shader compilation returned no code".into())
}

fn bytecode(blob: &ID3DBlob) -> &[u8] {
    unsafe { std::slice::from_raw_parts(blob.GetBufferPointer().cast(), blob.GetBufferSize()) }
}

pub(super) fn create_shaders(
    device: &ID3D11Device,
) -> Result<(ID3D11VertexShader, [ID3D11PixelShader; 2], ID3D11Buffer)> {
    let vertex_code = compile(b"vs\0", b"vs_4_0\0")?;
    let y_code = compile(b"psY\0", b"ps_4_0\0")?;
    let uv_code = compile(b"psUV\0", b"ps_4_0\0")?;
    let (mut vertex, mut y, mut uv, mut constants) = (None, None, None, None);
    let desc = D3D11_BUFFER_DESC {
        ByteWidth: 32,
        Usage: D3D11_USAGE_DEFAULT,
        BindFlags: D3D11_BIND_CONSTANT_BUFFER.0 as u32,
        ..Default::default()
    };
    unsafe {
        device.CreateVertexShader(bytecode(&vertex_code), None, Some(&mut vertex))?;
        device.CreatePixelShader(bytecode(&y_code), None, Some(&mut y))?;
        device.CreatePixelShader(bytecode(&uv_code), None, Some(&mut uv))?;
        device.CreateBuffer(&desc, None, Some(&mut constants))?;
    }
    Ok((
        vertex.ok_or("Missing vertex shader")?,
        [y.ok_or("Missing Y shader")?, uv.ok_or("Missing UV shader")?],
        constants.ok_or("Missing constants")?,
    ))
}
