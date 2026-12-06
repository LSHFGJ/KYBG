//! Synchronous D3D11 NV12 or P010 to HEVC encoding.
#[path = "encoder/config.rs"]
mod config;
#[path = "encoder/loader.rs"]
mod loader;
#[path = "encoder/session.rs"]
mod session;

use super::{ColorProfile, Encoding, Packet, Result};
use mini_nvcodec::nvenc_sys::{NV_ENC_BUFFER_FORMAT, NVENCSTATUS};
use session::Session;
use windows::{
    Win32::Graphics::{
        Direct3D11::{D3D11_TEXTURE2D_DESC, ID3D11Device, ID3D11Texture2D},
        Dxgi::Common::{DXGI_FORMAT, DXGI_FORMAT_NV12, DXGI_FORMAT_P010},
    },
    core::Interface,
};

fn check(status: NVENCSTATUS, action: &str) -> Result<()> {
    if status == NVENCSTATUS::SUCCESS {
        Ok(())
    } else if status == NVENCSTATUS::ERR_NEED_MORE_INPUT {
        Err(format!("NVENC {action} requires additional input (status 17)").into())
    } else {
        Err(format!("NVENC {action} failed (status {})", status.0).into())
    }
}

pub struct NvEncoder {
    session: Session,
    device: ID3D11Device,
    width: u32,
    height: u32,
    format: DXGI_FORMAT,
    finished: bool,
}

impl NvEncoder {
    pub fn new(device: &ID3D11Device, encoding: Encoding, fps: u32) -> Result<Self> {
        let size = encoding.size;
        if size.width == 0 || size.height == 0 || fps == 0 {
            return Err("NVENC requires nonzero width, height and frame rate".into());
        }
        let (format, buffer_format) = input_formats(encoding.profile);
        let mut session = Session::open(device, &size, buffer_format)?;
        config::initialize(&mut session, encoding, fps)?;
        Ok(Self {
            session,
            device: device.clone(),
            width: size.width,
            height: size.height,
            format,
            finished: false,
        })
    }

    pub fn encode(&mut self, texture: &ID3D11Texture2D, pts_100ns: u64) -> Result<Packet> {
        if self.finished {
            return Err("NVENC session is closed".into());
        }
        self.validate_texture(texture)?;
        let result = self.session.encode(texture, pts_100ns);
        match result {
            Ok(packet) => Ok(packet),
            Err(error) => {
                // A failed submission can still have retained its input.
                let cleanup = self.session.close();
                self.finished = true;
                match cleanup {
                    Ok(()) => Err(error),
                    Err(cleanup_error) => Err(format!(
                        "{error}; NVENC cleanup failed ({cleanup_error}); input completion is unknown"
                    ).into()),
                }
            }
        }
    }

    fn validate_texture(&self, texture: &ID3D11Texture2D) -> Result<()> {
        let mut desc = D3D11_TEXTURE2D_DESC::default();
        unsafe { texture.GetDesc(&mut desc) };
        if desc.Width != self.width
            || desc.Height != self.height
            || desc.Format != self.format
            || desc.MipLevels != 1
            || desc.ArraySize != 1
            || desc.SampleDesc.Count != 1
        {
            return Err(
                "NVENC input must be a single-sample texture with the configured format and extent"
                    .into(),
            );
        }
        let texture_device = unsafe { texture.GetDevice()? };
        let expected = self.device.cast::<windows::core::IUnknown>()?;
        let actual = texture_device.cast::<windows::core::IUnknown>()?;
        if expected != actual {
            return Err("NVENC texture belongs to a different D3D11 device".into());
        }
        Ok(())
    }

    pub fn finish(&mut self) -> Result<()> {
        if self.finished {
            return Ok(());
        }
        self.finished = true;
        self.session.close()
    }
}

fn input_formats(profile: ColorProfile) -> (DXGI_FORMAT, NV_ENC_BUFFER_FORMAT) {
    match profile {
        ColorProfile::Sdr => (DXGI_FORMAT_NV12, NV_ENC_BUFFER_FORMAT::NV12),
        ColorProfile::Hdr => (DXGI_FORMAT_P010, NV_ENC_BUFFER_FORMAT::YUV420_10BIT),
    }
}
