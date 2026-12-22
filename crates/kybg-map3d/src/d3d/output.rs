use super::*;
use windows::{
    Win32::Foundation::{CloseHandle, HANDLE, S_OK, WAIT_TIMEOUT},
    core::{HRESULT, Interface, PCWSTR},
};

const SHARED_ACCESS: u32 = DXGI_SHARED_RESOURCE_READ.0 | DXGI_SHARED_RESOURCE_WRITE.0;
pub const OUTPUT_FORMAT: DXGI_FORMAT = DXGI_FORMAT_B8G8R8A8_UNORM;

struct Resources {
    texture: ID3D11Texture2D,
    rtv: ID3D11RenderTargetView,
    mutex: IDXGIKeyedMutex,
    handle: HANDLE,
}

pub struct SharedOutput {
    size: [u32; 2],
    texture: ID3D11Texture2D,
    rtv: ID3D11RenderTargetView,
    mutex: IDXGIKeyedMutex,
    handle: HANDLE,
    retired: Option<HANDLE>,
    generation: u64,
}

pub struct KeyedMutexGuard<'a> {
    mutex: &'a IDXGIKeyedMutex,
    key: u64,
    released: bool,
}

impl KeyedMutexGuard<'_> {
    pub fn release(mut self) {
        self.unlock();
    }

    fn unlock(&mut self) {
        if !self.released {
            self.released = true;
            // SAFETY: COM vtable slot 9 (`ReleaseSync`) returns raw HRESULT directly.
            unsafe {
                let _ = (Interface::vtable(self.mutex).ReleaseSync)(
                    Interface::as_raw(self.mutex),
                    self.key,
                );
            }
        }
    }
}

impl Drop for KeyedMutexGuard<'_> {
    fn drop(&mut self) {
        self.unlock();
    }
}

fn close_handle(handle: HANDLE) {
    if !handle.is_invalid() {
        unsafe {
            let _ = CloseHandle(handle);
        }
    }
}

fn create_resources(gpu: &Device, size: [u32; 2]) -> Win<Resources> {
    let spec = D3D11_TEXTURE2D_DESC {
        Width: size[0],
        Height: size[1],
        MipLevels: 1,
        ArraySize: 1,
        Format: OUTPUT_FORMAT,
        SampleDesc: ONE,
        Usage: D3D11_USAGE_DEFAULT,
        BindFlags: (D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE).0 as u32,
        CPUAccessFlags: 0,
        MiscFlags: (D3D11_RESOURCE_MISC_SHARED_NTHANDLE | D3D11_RESOURCE_MISC_SHARED_KEYEDMUTEX).0
            as u32,
    };
    let mut texture = None;
    let mut rtv = None;
    unsafe {
        gpu.raw.CreateTexture2D(&spec, None, Some(&mut texture))?;
    }
    let texture = required(texture)?;
    unsafe {
        gpu.raw
            .CreateRenderTargetView(&texture, None, Some(&mut rtv))?;
    }
    let rtv = required(rtv)?;
    let mutex = texture.cast::<IDXGIKeyedMutex>()?;
    let resource = texture.cast::<IDXGIResource1>()?;
    let handle = unsafe { resource.CreateSharedHandle(None, SHARED_ACCESS, PCWSTR::null())? };
    Ok(Resources {
        texture,
        rtv,
        mutex,
        handle,
    })
}

impl SharedOutput {
    pub fn new(gpu: &Device, size: [u32; 2], generation: u64) -> Win<Self> {
        let res = create_resources(gpu, size)?;
        Ok(Self {
            size,
            texture: res.texture,
            rtv: res.rtv,
            mutex: res.mutex,
            handle: res.handle,
            retired: None,
            generation,
        })
    }

    pub fn recreate(&mut self, gpu: &Device, size: [u32; 2]) -> Win<()> {
        let res = create_resources(gpu, size)?;
        if let Some(old) = self.retired.take() {
            close_handle(old);
        }
        self.retired = Some(self.handle);
        self.handle = res.handle;
        self.texture = res.texture;
        self.rtv = res.rtv;
        self.mutex = res.mutex;
        self.size = size;
        self.generation += 1;
        Ok(())
    }

    pub fn acquire(&self, key: u64, ms: u32) -> Api<KeyedMutexGuard<'_>> {
        // Call COM vtable slot 8 directly because windows-rs treats WAIT_TIMEOUT (0x102) as Ok.
        let hr = unsafe {
            (Interface::vtable(&self.mutex).AcquireSync)(Interface::as_raw(&self.mutex), key, ms)
        };
        if hr == S_OK {
            Ok(KeyedMutexGuard {
                mutex: &self.mutex,
                key,
                released: false,
            })
        } else if hr == HRESULT(WAIT_TIMEOUT.0 as i32) || hr == DXGI_ERROR_WAIT_TIMEOUT {
            Err(KYBG_PENDING)
        } else {
            Err(KYBG_IO)
        }
    }

    pub fn texture(&self) -> &ID3D11Texture2D {
        &self.texture
    }

    pub fn rtv(&self) -> &ID3D11RenderTargetView {
        &self.rtv
    }

    pub fn generation(&self) -> u64 {
        self.generation
    }

    pub fn info(&self) -> KybgShared {
        KybgShared {
            bytes: size_of::<KybgShared>() as u32,
            abi: 1,
            handle: self.handle.0 as usize as u64,
            width: self.size[0],
            height: self.size[1],
            generation: self.generation,
        }
    }
}

impl Drop for SharedOutput {
    fn drop(&mut self) {
        if let Some(old) = self.retired.take() {
            close_handle(old);
        }
        close_handle(self.handle);
    }
}
