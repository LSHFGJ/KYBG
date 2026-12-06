use std::mem::{ManuallyDrop, size_of};
use std::sync::mpsc;
use std::time::Duration;
use windows::Win32::Media::Audio::*;
use windows::Win32::System::Com::StructuredStorage::*;
use windows::Win32::System::Com::{BLOB, IAgileObject, IAgileObject_Impl};
use windows::Win32::System::Variant::VT_BLOB;
use windows::core::{Interface, Ref, implement};

#[implement(IActivateAudioInterfaceCompletionHandler, IAgileObject)]
struct Completion {
    signal: mpsc::SyncSender<()>,
    // The variant borrows the boxed params; clearing it would free Rust-owned memory.
    // Windows may read both until it releases this completion handler.
    _params: Box<AUDIOCLIENT_ACTIVATION_PARAMS>,
    _variant: Box<ManuallyDrop<PROPVARIANT>>,
}

// Windows reads these immutable input buffers while activation is pending.
unsafe impl Send for Completion {}
unsafe impl Sync for Completion {}

impl IAgileObject_Impl for Completion_Impl {}
impl IActivateAudioInterfaceCompletionHandler_Impl for Completion_Impl {
    fn ActivateCompleted(
        &self,
        _: Ref<IActivateAudioInterfaceAsyncOperation>,
    ) -> windows::core::Result<()> {
        let _ = self.signal.try_send(());
        Ok(())
    }
}

fn activation_inputs(
    pid: u32,
) -> (
    Box<AUDIOCLIENT_ACTIVATION_PARAMS>,
    Box<ManuallyDrop<PROPVARIANT>>,
) {
    let mut params = Box::new(AUDIOCLIENT_ACTIVATION_PARAMS {
        ActivationType: AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK,
        Anonymous: AUDIOCLIENT_ACTIVATION_PARAMS_0 {
            ProcessLoopbackParams: AUDIOCLIENT_PROCESS_LOOPBACK_PARAMS {
                TargetProcessId: pid,
                ProcessLoopbackMode: PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE,
            },
        },
    });
    let variant = Box::new(ManuallyDrop::new(PROPVARIANT {
        Anonymous: PROPVARIANT_0 {
            Anonymous: ManuallyDrop::new(PROPVARIANT_0_0 {
                vt: VT_BLOB,
                Anonymous: PROPVARIANT_0_0_0 {
                    blob: BLOB {
                        cbSize: size_of::<AUDIOCLIENT_ACTIVATION_PARAMS>() as u32,
                        pBlobData: (&mut *params as *mut AUDIOCLIENT_ACTIVATION_PARAMS).cast(),
                    },
                },
                ..Default::default()
            }),
        },
    }));
    (params, variant)
}

pub fn activate(pid: u32) -> super::super::Result<IAudioClient> {
    let (params, variant) = activation_inputs(pid);
    let (tx, rx) = mpsc::sync_channel(1);
    let variant_ptr: *const PROPVARIANT = &**variant;
    let handler: IActivateAudioInterfaceCompletionHandler = Completion {
        signal: tx,
        _params: params,
        _variant: variant,
    }
    .into();
    let operation = unsafe {
        ActivateAudioInterfaceAsync(
            VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK,
            &IAudioClient::IID,
            Some(variant_ptr),
            &handler,
        )?
    };
    if rx.recv_timeout(Duration::from_secs(8)).is_err() {
        return Err("Audio activation timed out".into());
    }
    let mut status = windows::core::HRESULT(0);
    let mut unknown = None;
    unsafe {
        operation.GetActivateResult(&mut status, &mut unknown)?;
    }
    status.ok()?;
    Ok(unknown
        .ok_or("Audio activation returned no interface")?
        .cast()?)
}
