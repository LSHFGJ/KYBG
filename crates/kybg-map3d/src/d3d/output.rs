use super::*;
use windows::{
    Win32::Foundation::{CloseHandle, HANDLE, S_OK, WAIT_TIMEOUT},
    core::{HRESULT, Interface, PCWSTR},
};

const SHARED_ACCESS: u32 = DXGI_SHARED_RESOURCE_READ.0 | DXGI_SHARED_RESOURCE_WRITE.0;
pub const OUTPUT_FORMAT: DXGI_FORMAT = DXGI_FORMAT_B8G8R8A8_UNORM;

pub struct Slot {
    pub texture: ID3D11Texture2D,
    pub rtv: ID3D11RenderTargetView,
    mutex: IDXGIKeyedMutex,
    handle: HANDLE,
    generation: u64,
    pub done: ID3D11Query,
    in_flight: bool,
}

pub struct SharedOutput {
    size: [u32; 2],
    slots: [Slot; 2],
    active: usize,
    next_gen: u64,
    retired: Vec<HANDLE>,
    retired_queries: Vec<ID3D11Query>,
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

fn create_slot(gpu: &Device, size: [u32; 2], generation: u64) -> Win<Slot> {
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
    let query = D3D11_QUERY_DESC {
        Query: D3D11_QUERY_EVENT,
        MiscFlags: 0,
    };
    let (mut texture, mut rtv, mut done) = (None, None, None);
    unsafe {
        gpu.raw.CreateTexture2D(&spec, None, Some(&mut texture))?;
    }
    let texture = required(texture)?;
    unsafe {
        gpu.raw
            .CreateRenderTargetView(&texture, None, Some(&mut rtv))?;
        gpu.raw.CreateQuery(&query, Some(&mut done))?;
    }
    let rtv = required(rtv)?;
    let done = required(done)?;
    let mutex = texture.cast::<IDXGIKeyedMutex>()?;
    let resource = texture.cast::<IDXGIResource1>()?;
    let handle = unsafe { resource.CreateSharedHandle(None, SHARED_ACCESS, PCWSTR::null())? };
    Ok(Slot {
        texture,
        rtv,
        mutex,
        handle,
        generation,
        done,
        in_flight: false,
    })
}

fn query_done(gpu: &Device, query: &ID3D11Query) -> Api<bool> {
    let mut done = 0u32;
    unsafe {
        gpu.ctx
            .GetData(
                query,
                Some((&raw mut done).cast()),
                size_of::<u32>() as u32,
                D3D11_ASYNC_GETDATA_DONOTFLUSH.0 as u32,
            )
            .map_err(error)?;
    }
    Ok(done != 0)
}

impl SharedOutput {
    pub fn new(gpu: &Device, size: [u32; 2], start_gen: u64) -> Win<Self> {
        let slots = [
            create_slot(gpu, size, start_gen)?,
            create_slot(gpu, size, start_gen + 1)?,
        ];
        Ok(Self {
            size,
            slots,
            active: 0,
            next_gen: start_gen + 2,
            retired: Vec::new(),
            retired_queries: Vec::new(),
        })
    }

    pub fn recreate(&mut self, gpu: &Device, size: [u32; 2]) -> Win<()> {
        let next = [
            create_slot(gpu, size, self.next_gen)?,
            create_slot(gpu, size, self.next_gen + 1)?,
        ];
        for old in self.retired.drain(..) {
            close_handle(old);
        }
        let prev = std::mem::replace(&mut self.slots, next);
        for slot in prev {
            self.retired.push(slot.handle);
            if slot.in_flight {
                self.retired_queries.push(slot.done);
            }
        }
        self.next_gen += 2;
        self.active = 0;
        self.size = size;
        Ok(())
    }

    pub fn poll_completed(&mut self, gpu: &Device) -> Api<usize> {
        let mut completed = 0usize;
        for slot in &mut self.slots {
            if slot.in_flight && query_done(gpu, &slot.done)? {
                slot.in_flight = false;
                completed += 1;
            }
        }
        let mut err = None;
        self.retired_queries.retain(|query| {
            if err.is_some() {
                return true;
            }
            match query_done(gpu, query) {
                Ok(true) => {
                    completed += 1;
                    false
                }
                Ok(false) => true,
                Err(e) => {
                    err = Some(e);
                    true
                }
            }
        });
        err.map_or(Ok(completed), Err)
    }

    pub fn ready(&self, gpu: &Device) -> Api<bool> {
        let mut any_in_flight = false;
        for slot in &self.slots {
            if slot.in_flight {
                any_in_flight = true;
                if query_done(gpu, &slot.done)? {
                    return Ok(true);
                }
            }
        }
        Ok(!any_in_flight)
    }

    fn try_acquire(&self, idx: usize, ms: u32) -> Api<KeyedMutexGuard<'_>> {
        let mutex = &self.slots[idx].mutex;
        // Call COM vtable slot 8 directly because windows-rs treats WAIT_TIMEOUT (0x102) as Ok.
        let hr = unsafe { (Interface::vtable(mutex).AcquireSync)(Interface::as_raw(mutex), 0, ms) };
        if hr == S_OK {
            Ok(KeyedMutexGuard {
                mutex,
                key: 0,
                released: false,
            })
        } else if hr == HRESULT(WAIT_TIMEOUT.0 as i32) || hr == DXGI_ERROR_WAIT_TIMEOUT {
            Err(KYBG_PENDING)
        } else {
            Err(KYBG_IO)
        }
    }

    pub fn acquire_next(&self) -> Api<(usize, KeyedMutexGuard<'_>)> {
        let order = [(self.active + 1) % 2, self.active];
        let mut fallback = None;
        for idx in order {
            if self.slots[idx].in_flight {
                continue;
            }
            match self.try_acquire(idx, 0) {
                Ok(guard) => return Ok((idx, guard)),
                Err(KYBG_PENDING) => fallback.get_or_insert(idx),
                Err(e) => return Err(e),
            };
        }
        let idx = fallback.ok_or(KYBG_PENDING)?;
        self.try_acquire(idx, 2).map(|guard| (idx, guard))
    }

    pub fn slot(&self, idx: usize) -> &Slot {
        &self.slots[idx]
    }

    pub fn commit(&mut self, idx: usize) {
        self.slots[idx].in_flight = true;
        self.active = idx;
    }

    pub fn info(&self) -> KybgShared {
        let slot = &self.slots[self.active];
        KybgShared {
            bytes: size_of::<KybgShared>() as u32,
            abi: 1,
            handle: slot.handle.0 as usize as u64,
            width: self.size[0],
            height: self.size[1],
            generation: slot.generation,
        }
    }
}

impl Drop for SharedOutput {
    fn drop(&mut self) {
        for old in self.retired.drain(..) {
            close_handle(old);
        }
        for slot in &self.slots {
            close_handle(slot.handle);
        }
    }
}
