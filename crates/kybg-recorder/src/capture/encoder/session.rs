#[path = "session_input.rs"]
mod input;
use super::super::Size;
use super::loader::Api;
use super::{Packet, Result, check};
use mini_nvcodec::{NvencApiVersion, nvenc_sys::*};
use std::{ffi::c_void, mem::ManuallyDrop, ptr};
use windows::{
    Win32::Graphics::Direct3D11::{ID3D11Device, ID3D11Texture2D},
    core::Interface,
};

pub(super) struct Session {
    pub api: ManuallyDrop<Api>,
    device: ManuallyDrop<ID3D11Device>,
    texture: Option<ID3D11Texture2D>,
    width: u32,
    height: u32,
    format: NV_ENC_BUFFER_FORMAT,
    quarantined: bool,
    pub version: NvencApiVersion,
    pub handle: *mut c_void,
    bitstream: NV_ENC_OUTPUT_PTR,
    registered: NV_ENC_REGISTERED_PTR,
    mapped: NV_ENC_INPUT_PTR,
    locked: bool,
    initialized: bool,
    flushed: bool,
}

impl Session {
    pub fn open(device: &ID3D11Device, size: &Size, format: NV_ENC_BUFFER_FORMAT) -> Result<Self> {
        let api = Api::load()?;
        let version = api.version;
        let mut params: NV_ENC_OPEN_ENCODE_SESSION_EX_PARAMS = unsafe { std::mem::zeroed() };
        params.version = version.open_encode_session_ex_params_ver();
        params.apiVersion = version.nvencapi_version();
        params.deviceType = NV_ENC_DEVICE_TYPE::DIRECTX;
        params.device = device.as_raw();
        let mut handle = ptr::null_mut();
        check(
            unsafe {
                (api.functions
                    .nvEncOpenEncodeSessionEx
                    .expect("validated NVENC function"))(&mut params, &mut handle)
            },
            "open D3D11 session; adapter may not support NVENC",
        )?;
        if handle.is_null() {
            return Err("NVENC returned a null session".into());
        }
        Ok(Self {
            api: ManuallyDrop::new(api),
            device: ManuallyDrop::new(device.clone()),
            texture: None,
            width: size.width,
            height: size.height,
            format,
            quarantined: false,
            version,
            handle,
            bitstream: ptr::null_mut(),
            registered: ptr::null_mut(),
            mapped: ptr::null_mut(),
            locked: false,
            initialized: false,
            flushed: false,
        })
    }

    pub fn create_bitstream(&mut self) -> Result<()> {
        self.initialized = true;
        let mut params: NV_ENC_CREATE_BITSTREAM_BUFFER = unsafe { std::mem::zeroed() };
        params.version = self.version.create_bitstream_buffer_ver();
        check(
            unsafe {
                (self
                    .api
                    .functions
                    .nvEncCreateBitstreamBuffer
                    .expect("validated NVENC function"))(self.handle, &mut params)
            },
            "create bitstream buffer",
        )?;
        self.bitstream = params.bitstreamBuffer;
        if self.bitstream.is_null() {
            return Err("NVENC returned a null bitstream buffer".into());
        }
        Ok(())
    }

    pub fn encode(&mut self, texture: &ID3D11Texture2D, pts: u64) -> Result<Packet> {
        self.register(texture)?;
        self.map()?;
        let mut pic: NV_ENC_PIC_PARAMS = unsafe { std::mem::zeroed() };
        pic.version = self.version.pic_params_ver();
        pic.inputWidth = self.width;
        pic.inputHeight = self.height;
        pic.inputTimeStamp = pts;
        pic.inputBuffer = self.mapped;
        pic.outputBitstream = self.bitstream;
        pic.bufferFmt = self.format;
        pic.pictureStruct = NV_ENC_PIC_STRUCT::FRAME;
        check(
            unsafe {
                (self
                    .api
                    .functions
                    .nvEncEncodePicture
                    .expect("validated NVENC function"))(self.handle, &mut pic)
            },
            "encode frame (the driver may require buffering)",
        )?;
        let packet = self.read_bitstream()?;
        if packet.pts_100ns != pts {
            return Err("NVENC returned an unexpected frame timestamp".into());
        }
        self.release_input()?;
        Ok(packet)
    }

    pub fn flush(&mut self) -> Result<()> {
        if !self.initialized || self.flushed {
            return Ok(());
        }
        let mut eos: NV_ENC_PIC_PARAMS = unsafe { std::mem::zeroed() };
        eos.version = self.version.pic_params_ver();
        eos.encodePicFlags = NV_ENC_PIC_FLAG_EOS;
        check(
            unsafe {
                (self
                    .api
                    .functions
                    .nvEncEncodePicture
                    .expect("validated NVENC function"))(self.handle, &mut eos)
            },
            "flush encoder",
        )?;
        self.flushed = true;
        Ok(())
    }

    pub fn close(&mut self) -> Result<()> {
        if self.handle.is_null() {
            return Ok(());
        }
        if self.quarantined {
            return Err("NVENC resources quarantined until process exit".into());
        }
        match self.close_inner() {
            Ok(()) => Ok(()),
            Err(error) => {
                self.quarantined = true;
                Err(error)
            }
        }
    }

    fn close_inner(&mut self) -> Result<()> {
        self.flush()?;
        if self.locked {
            check(
                unsafe {
                    (self
                        .api
                        .functions
                        .nvEncUnlockBitstream
                        .expect("validated NVENC function"))(
                        self.handle, self.bitstream
                    )
                },
                "unlock bitstream",
            )?;
            self.locked = false;
        }
        self.release_input()?;
        self.unregister()?;
        if !self.bitstream.is_null() {
            check(
                unsafe {
                    (self
                        .api
                        .functions
                        .nvEncDestroyBitstreamBuffer
                        .expect("validated NVENC function"))(
                        self.handle, self.bitstream
                    )
                },
                "destroy bitstream buffer",
            )?;
            self.bitstream = ptr::null_mut();
        }
        check(
            unsafe {
                (self
                    .api
                    .functions
                    .nvEncDestroyEncoder
                    .expect("validated NVENC function"))(self.handle)
            },
            "destroy encoder",
        )?;
        self.handle = ptr::null_mut();
        Ok(())
    }
}

impl Drop for Session {
    fn drop(&mut self) {
        if self.close().is_err() {
            // Keep the DLL, D3D device and texture alive until process exit.
            if let Some(texture) = self.texture.take() {
                std::mem::forget(texture);
            }
            return;
        }
        unsafe {
            ManuallyDrop::drop(&mut self.api);
            ManuallyDrop::drop(&mut self.device);
        }
    }
}
