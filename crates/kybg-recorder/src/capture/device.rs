use std::io;
use std::marker::PhantomData;
use std::rc::Rc;

use windows::Win32::Foundation::HMODULE;
use windows::Win32::Graphics::Direct3D::{D3D_DRIVER_TYPE_UNKNOWN, D3D_FEATURE_LEVEL_11_0};
use windows::Win32::Graphics::Direct3D11::{
    D3D11_CREATE_DEVICE_BGRA_SUPPORT, D3D11_SDK_VERSION, D3D11CreateDevice, ID3D11Device,
    ID3D11DeviceContext, ID3D11Multithread,
};
use windows::Win32::Graphics::Dxgi::{
    CreateDXGIFactory1, DXGI_ADAPTER_FLAG_SOFTWARE, DXGI_ERROR_NOT_FOUND, IDXGIAdapter1,
    IDXGIFactory1,
};
use windows::Win32::System::WinRT::{RO_INIT_MULTITHREADED, RoInitialize, RoUninitialize};
use windows::core::Interface;

use super::Result;

const NVIDIA_VENDOR_ID: u32 = 0x10de;

struct Apartment(PhantomData<Rc<()>>);

impl Apartment {
    fn new() -> Result<Self> {
        unsafe { RoInitialize(RO_INIT_MULTITHREADED)? };
        Ok(Self(PhantomData))
    }
}

impl Drop for Apartment {
    fn drop(&mut self) {
        unsafe { RoUninitialize() };
    }
}

pub(super) struct Graphics {
    pub device: ID3D11Device,
    pub context: ID3D11DeviceContext,
    // COM initialization must be balanced on its original thread and outlive the interfaces.
    _apartment: Apartment,
}

impl Graphics {
    pub fn new() -> Result<Self> {
        let apartment = Apartment::new()?;
        let adapter = nvidia_adapter()?;
        let (device, context) = create_device(&adapter)?;
        let multithread: ID3D11Multithread = context.cast()?;
        unsafe {
            let _ = multithread.SetMultithreadProtected(true);
            if !multithread.GetMultithreadProtected().as_bool() {
                return Err(
                    io::Error::other("Could not protect the D3D11 immediate context").into(),
                );
            }
        }
        Ok(Self {
            device,
            context,
            _apartment: apartment,
        })
    }
}

fn nvidia_adapter() -> Result<IDXGIAdapter1> {
    let factory: IDXGIFactory1 = unsafe { CreateDXGIFactory1()? };
    let mut index = 0;
    loop {
        let adapter = match unsafe { factory.EnumAdapters1(index) } {
            Ok(adapter) => adapter,
            Err(err) if err.code() == DXGI_ERROR_NOT_FOUND => {
                return Err(
                    io::Error::other("No hardware NVIDIA graphics adapter is available").into(),
                );
            }
            Err(err) => return Err(err.into()),
        };
        let desc = unsafe { adapter.GetDesc1()? };
        if desc.VendorId == NVIDIA_VENDOR_ID
            && desc.Flags & DXGI_ADAPTER_FLAG_SOFTWARE.0 as u32 == 0
        {
            return Ok(adapter);
        }
        index += 1;
    }
}

fn create_device(adapter: &IDXGIAdapter1) -> Result<(ID3D11Device, ID3D11DeviceContext)> {
    let mut device = None;
    let mut context = None;
    unsafe {
        D3D11CreateDevice(
            adapter,
            D3D_DRIVER_TYPE_UNKNOWN,
            HMODULE::default(),
            D3D11_CREATE_DEVICE_BGRA_SUPPORT,
            Some(&[D3D_FEATURE_LEVEL_11_0]),
            D3D11_SDK_VERSION,
            Some(&mut device),
            None,
            Some(&mut context),
        )?;
    }
    let device = device.ok_or_else(|| io::Error::other("D3D11 did not return a device"))?;
    let context =
        context.ok_or_else(|| io::Error::other("D3D11 did not return an immediate context"))?;
    Ok((device, context))
}
