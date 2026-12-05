use super::{Result, check};
use mini_nvcodec::{API_VERSION_LADDER, NvencApiVersion, nvenc_sys::*};
use windows::{
    Win32::{
        Foundation::{FreeLibrary, HMODULE},
        System::LibraryLoader::{GetProcAddress, LOAD_LIBRARY_SEARCH_SYSTEM32, LoadLibraryExW},
    },
    core::{s, w},
};

pub(super) struct Api {
    library: HMODULE,
    pub functions: NV_ENCODE_API_FUNCTION_LIST,
    pub version: NvencApiVersion,
}

impl Api {
    pub fn load() -> Result<Self> {
        let library =
            unsafe { LoadLibraryExW(w!("nvEncodeAPI64.dll"), None, LOAD_LIBRARY_SEARCH_SYSTEM32) }
                .map_err(|e| format!("NVENC system driver could not be loaded: {e}"))?;
        match Self::load_table(library) {
            Ok((version, functions)) => Ok(Self {
                library,
                version,
                functions,
            }),
            Err(error) => {
                let _ = unsafe { FreeLibrary(library) };
                Err(error)
            }
        }
    }

    fn load_table(library: HMODULE) -> Result<(NvencApiVersion, NV_ENCODE_API_FUNCTION_LIST)> {
        let get_max = unsafe { GetProcAddress(library, s!("NvEncodeAPIGetMaxSupportedVersion")) }
            .ok_or("NVENC driver lacks version query")?;
        let create = unsafe { GetProcAddress(library, s!("NvEncodeAPICreateInstance")) }
            .ok_or("NVENC driver lacks instance creation")?;
        let get_max: PNVENCODEAPIGETMAXSUPPORTEDVERSION = unsafe { std::mem::transmute(get_max) };
        let create: PNVENCODEAPICREATEINSTANCE = unsafe { std::mem::transmute(create) };
        let mut max = 0;
        check(unsafe { get_max(&mut max) }, "query driver API version")?;
        for version in API_VERSION_LADDER {
            if !version.supported_by(max) {
                continue;
            }
            let mut functions: NV_ENCODE_API_FUNCTION_LIST = unsafe { std::mem::zeroed() };
            functions.version = version.function_list_ver();
            let status = unsafe { create(&mut functions) };
            if status == NVENCSTATUS::ERR_INVALID_VERSION {
                continue;
            }
            check(status, "create driver function table")?;
            validate(&functions)?;
            return Ok((version, functions));
        }
        Err(format!(
            "NVENC driver API {}.{} is unsupported (minimum 12.0)",
            max >> 4,
            max & 15
        )
        .into())
    }
}

fn validate(f: &NV_ENCODE_API_FUNCTION_LIST) -> Result<()> {
    if f.nvEncOpenEncodeSessionEx.is_none()
        || f.nvEncGetEncodePresetConfigEx.is_none()
        || f.nvEncInitializeEncoder.is_none()
        || f.nvEncCreateBitstreamBuffer.is_none()
        || f.nvEncDestroyBitstreamBuffer.is_none()
        || f.nvEncEncodePicture.is_none()
        || f.nvEncLockBitstream.is_none()
        || f.nvEncUnlockBitstream.is_none()
        || f.nvEncRegisterResource.is_none()
        || f.nvEncUnregisterResource.is_none()
        || f.nvEncMapInputResource.is_none()
        || f.nvEncUnmapInputResource.is_none()
        || f.nvEncDestroyEncoder.is_none()
    {
        return Err("NVENC driver returned an incomplete function table".into());
    }
    Ok(())
}

impl Drop for Api {
    fn drop(&mut self) {
        let _ = unsafe { FreeLibrary(self.library) };
    }
}
