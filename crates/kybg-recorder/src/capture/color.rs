//! GPU-only scRGB conversion to limited-range SDR or HDR video.
#[path = "color/resources.rs"]
mod resources;

use super::{Encoding, Result, Size};
use windows::Win32::Graphics::Direct3D::D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST;
use windows::Win32::Graphics::Direct3D11::*;
use windows::Win32::Graphics::Dxgi::Common::DXGI_FORMAT_R16G16B16A16_FLOAT;
use windows::core::Interface;

pub(super) struct Conversion {
    pub(super) encoding: Encoding,
    pub(super) hdr_source: bool,
}

pub struct ColorConverter {
    device: ID3D11Device,
    context: ID3D11DeviceContext,
    output: Size,
    texture: ID3D11Texture2D,
    planes: [ID3D11RenderTargetView; 2],
    vertex: ID3D11VertexShader,
    pixels: [ID3D11PixelShader; 2],
    constants: ID3D11Buffer,
}

impl ColorConverter {
    pub fn new(
        device: &ID3D11Device,
        context: &ID3D11DeviceContext,
        conversion: Conversion,
    ) -> Result<Self> {
        let encoding = conversion.encoding;
        let output = encoding.size;
        if output.width == 0
            || output.height == 0
            || !output.width.is_multiple_of(2)
            || !output.height.is_multiple_of(2)
        {
            return Err("Video output dimensions must be positive and even".into());
        }
        if unsafe { context.GetDevice()? }.as_raw() != device.as_raw()
            || unsafe { context.GetType() } != D3D11_DEVICE_CONTEXT_IMMEDIATE
        {
            return Err("Color conversion requires the device's immediate context".into());
        }
        let (texture, planes) = resources::create_output(device, &output, encoding.profile)?;
        let (vertex, pixels, constants) =
            resources::create_shaders(device, encoding.profile, conversion.hdr_source)?;
        Ok(Self {
            device: device.clone(),
            context: context.clone(),
            output,
            texture,
            planes,
            vertex,
            pixels,
            constants,
        })
    }

    /// The returned texture must not be reused until synchronous encoding has completed.
    /// This operation changes the immediate context's pipeline state.
    pub fn convert(&mut self, input: &ID3D11Texture2D, content: Size) -> Result<&ID3D11Texture2D> {
        let mut desc = D3D11_TEXTURE2D_DESC::default();
        unsafe { input.GetDesc(&mut desc) };
        if content.width == 0
            || content.height == 0
            || content.width > desc.Width
            || content.height > desc.Height
            || desc.Format != DXGI_FORMAT_R16G16B16A16_FLOAT
            || desc.ArraySize != 1
            || desc.SampleDesc.Count != 1
        {
            return Err("Invalid scRGB input texture or content size".into());
        }
        let input_device = unsafe { input.GetDevice()? };
        if input_device.as_raw() != self.device.as_raw() {
            return Err("Input texture belongs to another D3D11 device".into());
        }
        let mut srv = None;
        unsafe {
            self.device
                .CreateShaderResourceView(input, None, Some(&mut srv))?
        };
        let srv = srv.ok_or("Cannot create scRGB shader resource view")?;
        let scale = (self.output.width as f32 / content.width as f32)
            .min(self.output.height as f32 / content.height as f32);
        let fit = [content.width as f32 * scale, content.height as f32 * scale];
        let params = [
            self.output.width as f32,
            self.output.height as f32,
            content.width as f32,
            content.height as f32,
            fit[0],
            fit[1],
            (self.output.width as f32 - fit[0]) * 0.5,
            (self.output.height as f32 - fit[1]) * 0.5,
        ];
        self.draw(&srv, &params);
        Ok(&self.texture)
    }

    fn draw(&self, srv: &ID3D11ShaderResourceView, params: &[f32; 8]) {
        let ctx = &self.context;
        // All resources belong to this immediate context's device; the constant data
        // remains live for the duration of UpdateSubresource.
        unsafe {
            ctx.ClearState();
            ctx.UpdateSubresource(&self.constants, 0, None, params.as_ptr().cast(), 0, 0);
            ctx.IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
            ctx.VSSetShader(&self.vertex, None);
            ctx.PSSetShaderResources(0, Some(&[Some(srv.clone())]));
            ctx.PSSetConstantBuffers(0, Some(&[Some(self.constants.clone())]));
            for plane in 0..2 {
                let divisor = (plane + 1) as f32;
                let viewport = D3D11_VIEWPORT {
                    Width: self.output.width as f32 / divisor,
                    Height: self.output.height as f32 / divisor,
                    MaxDepth: 1.0,
                    ..Default::default()
                };
                ctx.RSSetViewports(Some(&[viewport]));
                ctx.OMSetRenderTargets(Some(&[Some(self.planes[plane].clone())]), None);
                ctx.PSSetShader(&self.pixels[plane], None);
                ctx.Draw(3, 0);
            }
            ctx.OMSetRenderTargets(None, None);
            ctx.PSSetShaderResources(0, Some(&[None]));
        }
    }
}
