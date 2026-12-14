use super::*;
use map3d_core::Basemap;

pub struct BasemapGpu {
    srv: ID3D11ShaderResourceView,
    sampler: ID3D11SamplerState,
}

fn create_sampler(gpu: &Device) -> Win<ID3D11SamplerState> {
    let samp_desc = D3D11_SAMPLER_DESC {
        Filter: D3D11_FILTER_ANISOTROPIC,
        AddressU: D3D11_TEXTURE_ADDRESS_CLAMP,
        AddressV: D3D11_TEXTURE_ADDRESS_CLAMP,
        AddressW: D3D11_TEXTURE_ADDRESS_CLAMP,
        MaxAnisotropy: 16,
        ComparisonFunc: D3D11_COMPARISON_NEVER,
        MaxLOD: f32::MAX,
        ..Default::default()
    };
    let mut sampler = None;
    unsafe {
        gpu.raw.CreateSamplerState(&samp_desc, Some(&mut sampler))?;
    }
    required(sampler)
}

impl BasemapGpu {
    pub fn new(gpu: &Device, basemap: &Basemap) -> Win<Self> {
        let mips = basemap.mip_levels() as u32;
        let desc = D3D11_TEXTURE2D_DESC {
            Width: basemap.width(),
            Height: basemap.height(),
            MipLevels: mips,
            ArraySize: 1,
            Format: DXGI_FORMAT_BC1_UNORM_SRGB,
            SampleDesc: ONE,
            Usage: D3D11_USAGE_IMMUTABLE,
            BindFlags: D3D11_BIND_SHADER_RESOURCE.0 as u32,
            ..Default::default()
        };
        let init: Vec<_> = (0..basemap.mip_levels())
            .map(|level| {
                let (bytes, pitch) = basemap.mip_slice(level).unwrap();
                D3D11_SUBRESOURCE_DATA {
                    pSysMem: bytes.as_ptr().cast(),
                    SysMemPitch: pitch,
                    SysMemSlicePitch: 0,
                }
            })
            .collect();
        let mut tex = None;
        unsafe {
            gpu.raw
                .CreateTexture2D(&desc, Some(init.as_ptr()), Some(&mut tex))?;
        }
        let tex = required(tex)?;
        let srv_desc = D3D11_SHADER_RESOURCE_VIEW_DESC {
            Format: DXGI_FORMAT_BC1_UNORM_SRGB,
            ViewDimension: D3D_SRV_DIMENSION_TEXTURE2D,
            Anonymous: D3D11_SHADER_RESOURCE_VIEW_DESC_0 {
                Texture2D: D3D11_TEX2D_SRV {
                    MostDetailedMip: 0,
                    MipLevels: mips,
                },
            },
        };
        let mut srv = None;
        unsafe {
            gpu.raw
                .CreateShaderResourceView(&tex, Some(&srv_desc), Some(&mut srv))?;
        }
        Ok(Self {
            srv: required(srv)?,
            sampler: create_sampler(gpu)?,
        })
    }

    pub fn bind(&self, gpu: &Device) {
        unsafe {
            gpu.ctx
                .PSSetShaderResources(4, Some(&[Some(self.srv.clone())]));
            gpu.ctx
                .PSSetSamplers(0, Some(&[Some(self.sampler.clone())]));
        }
    }

    pub fn unbind(gpu: &Device) {
        unsafe {
            gpu.ctx.PSSetShaderResources(4, Some(&[None]));
        }
    }
}
