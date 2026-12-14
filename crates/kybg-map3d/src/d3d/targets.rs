use super::*;
use crate::state::inverse;
use map3d_core::World;

struct Color {
    texture: ID3D11Texture2D,
    output: ID3D11RenderTargetView,
    input: ID3D11ShaderResourceView,
}

pub struct Targets {
    pub size: [u32; 2],
    pub depth: ID3D11DepthStencilView,
    depth_input: ID3D11ShaderResourceView,
    normals: Color,
    albedo: Color,
    ao: Color,
    shaded: Color,
}

fn half(size: [u32; 2]) -> [u32; 2] {
    size.map(|x| x.div_ceil(2))
}

fn texture(gpu: &Device, size: [u32; 2], depth: bool) -> Win<ID3D11Texture2D> {
    let (format, bind) = if depth {
        (DXGI_FORMAT_R32_TYPELESS, D3D11_BIND_DEPTH_STENCIL)
    } else {
        (COLOR, D3D11_BIND_RENDER_TARGET)
    };
    let spec = D3D11_TEXTURE2D_DESC {
        Width: size[0],
        Height: size[1],
        MipLevels: 1,
        ArraySize: 1,
        Format: format,
        SampleDesc: ONE,
        BindFlags: (bind | D3D11_BIND_SHADER_RESOURCE).0 as u32,
        ..Default::default()
    };
    let mut tex = None;
    unsafe { gpu.raw.CreateTexture2D(&spec, None, Some(&mut tex))? };
    required(tex)
}

impl Color {
    fn new(gpu: &Device, size: [u32; 2]) -> Win<Self> {
        let texture = texture(gpu, size, false)?;
        let (mut output, mut input) = (None, None);
        unsafe {
            gpu.raw
                .CreateRenderTargetView(&texture, None, Some(&mut output))?;
            gpu.raw
                .CreateShaderResourceView(&texture, None, Some(&mut input))?;
        }
        Ok(Self {
            texture,
            output: required(output)?,
            input: required(input)?,
        })
    }
}

fn depth_views(
    gpu: &Device,
    size: [u32; 2],
) -> Win<(ID3D11DepthStencilView, ID3D11ShaderResourceView)> {
    let tex = texture(gpu, size, true)?;
    let (mut depth, mut input) = (None, None);
    let dsv = D3D11_DEPTH_STENCIL_VIEW_DESC {
        Format: DXGI_FORMAT_D32_FLOAT,
        ViewDimension: D3D11_DSV_DIMENSION_TEXTURE2D,
        ..Default::default()
    };
    let srv = D3D11_SHADER_RESOURCE_VIEW_DESC {
        Format: DXGI_FORMAT_R32_FLOAT,
        ViewDimension: D3D_SRV_DIMENSION_TEXTURE2D,
        Anonymous: D3D11_SHADER_RESOURCE_VIEW_DESC_0 {
            Texture2D: D3D11_TEX2D_SRV {
                MostDetailedMip: 0,
                MipLevels: 1,
            },
        },
    };
    unsafe {
        gpu.raw
            .CreateDepthStencilView(&tex, Some(&dsv), Some(&mut depth))?;
        gpu.raw
            .CreateShaderResourceView(&tex, Some(&srv), Some(&mut input))?;
    }
    Ok((required(depth)?, required(input)?))
}

fn shade_constants(size: [u32; 2], frame: &Frame) -> Api<Uniform> {
    let camera = frame.state.camera.as_ref().unwrap();
    let biome = palette::biome_for_effects(camera.effects);
    let sea = frame
        .world
        .map_or_else(|| (biome.has_sea > 0.5).then_some(0.0), World::sea_level);
    let sea_on = biome.has_sea > 0.5 && sea.is_some() && camera.visible_floor >= 0;
    let eye_above_sea = (camera.eye_world[1] - f64::from(sea.unwrap_or(0.0))) as f32;
    let fog_start = (eye_above_sea.max(0.0) * 1.45).max(850.0);
    let mut values = [0.; 52];
    values[..16].copy_from_slice(&camera.projection);
    values[16..32].copy_from_slice(&inverse(camera.projection)?);
    values[32..34].copy_from_slice(&size.map(|n| n as f32));
    values[34] = if camera.effects & KYBG_EFFECT_CREASE != 0 {
        0.65
    } else {
        0.
    };
    values[35] = if camera.effects & KYBG_EFFECT_SSAO != 0 {
        2.5
    } else {
        0.
    };
    values[36..39].copy_from_slice(&biome.sky_top);
    values[39] = if sea_on { 1.0 } else { 0.0 };
    values[40..43].copy_from_slice(&biome.sky_horizon);
    values[43] = eye_above_sea;
    values[44..47].copy_from_slice(&camera.rotation[4..7]);
    values[47] = fog_start;
    Ok(values)
}

impl Targets {
    pub fn bytes(size: [u32; 2]) -> u64 {
        let area = |[w, h]: [u32; 2]| u64::from(w) * u64::from(h);
        // Three full color attachments, depth and two flip buffers plus half-size AO.
        4 * (6 * area(size) + area(half(size)))
    }

    pub fn new(gpu: &Device, size: [u32; 2]) -> Win<Self> {
        let (depth, depth_input) = depth_views(gpu, size)?;
        Ok(Self {
            size,
            depth,
            depth_input,
            normals: Color::new(gpu, size)?,
            albedo: Color::new(gpu, size)?,
            ao: Color::new(gpu, half(size))?,
            shaded: Color::new(gpu, size)?,
        })
    }

    pub fn geometry(&self, gpu: &Device) {
        let ctx = &gpu.ctx;
        gpu.viewport(self.size);
        gpu.vertex_pixel(&gpu.shaders.mesh, &gpu.shaders.surface);
        let views = [
            Some(self.normals.output.clone()),
            Some(self.albedo.output.clone()),
        ];
        unsafe {
            ctx.OMSetRenderTargets(Some(&views), &self.depth);
            ctx.ClearDepthStencilView(&self.depth, D3D11_CLEAR_DEPTH.0, 1., 0);
            ctx.ClearRenderTargetView(&self.normals.output, &[0.; 4]);
            ctx.ClearRenderTargetView(&self.albedo.output, &[0.; 4]);
        }
    }

    pub fn shade(&self, gpu: &Device, frame: &Frame) -> Api<()> {
        let camera = frame.state.camera.as_ref().unwrap();
        gpu.uniform(&shade_constants(self.size, frame)?);
        let ctx = &gpu.ctx;
        let inputs = [
            Some(self.depth_input.clone()),
            Some(self.normals.input.clone()),
            Some(self.albedo.input.clone()),
        ];
        unsafe {
            ctx.OMSetRenderTargets(None, None);
            ctx.PSSetShaderResources(0, Some(&inputs));
            if camera.effects & KYBG_EFFECT_SSAO != 0 {
                gpu.viewport(half(self.size));
                gpu.vertex_pixel(&gpu.shaders.screen, &gpu.shaders.ao);
                ctx.OMSetRenderTargets(Some(&[Some(self.ao.output.clone())]), None);
                ctx.Draw(3, 0);
            }
            gpu.viewport(self.size);
            gpu.vertex_pixel(&gpu.shaders.screen, &gpu.shaders.shade);
            ctx.OMSetRenderTargets(Some(&[Some(self.shaded.output.clone())]), None);
            ctx.PSSetShaderResources(3, Some(&[Some(self.ao.input.clone())]));
            ctx.Draw(3, 0);
            ctx.OMSetRenderTargets(None, None);
            ctx.PSSetShaderResources(0, Some(&[None, None, None, None]));
        }
        Ok(())
    }

    pub fn composite(&self, gpu: &Device) -> Win<()> {
        gpu.viewport(self.size);
        unsafe {
            let back: ID3D11Texture2D = gpu.swap.GetBuffer(0)?;
            gpu.ctx.CopyResource(&back, &self.shaded.texture);
            let mut rtv = None;
            gpu.raw
                .CreateRenderTargetView(&back, None, Some(&mut rtv))?;
            gpu.ctx
                .OMSetRenderTargets(Some(&[Some(required(rtv)?)]), &self.depth);
            gpu.ctx.OMSetDepthStencilState(&gpu.readonly, 0);
        }
        Ok(())
    }
}
