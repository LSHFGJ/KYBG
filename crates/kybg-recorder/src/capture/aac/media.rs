use super::AUDIO_SPECIFIC_CONFIG;
use std::marker::PhantomData;
use std::rc::Rc;
use windows::Win32::Media::MediaFoundation::*;
use windows::Win32::System::Com::*;
use windows::core::GUID;

pub(super) struct Runtime {
    uninitialize: bool,
    _thread_bound: PhantomData<Rc<()>>,
}

impl Runtime {
    pub(super) fn new() -> super::super::Result<Self> {
        let result = unsafe { CoInitializeEx(None, COINIT_MULTITHREADED) };
        let uninitialize = if result.is_ok() {
            true
        } else if result.0 as u32 == 0x80010106 {
            false
        } else {
            return Err(windows::core::Error::from(result).into());
        };
        if let Err(error) = unsafe { MFStartup(MF_VERSION, MFSTARTUP_FULL) } {
            if uninitialize {
                unsafe { CoUninitialize() };
            }
            return Err(error.into());
        }
        Ok(Self {
            uninitialize,
            _thread_bound: PhantomData,
        })
    }
}

impl Drop for Runtime {
    fn drop(&mut self) {
        unsafe {
            let _ = MFShutdown();
            if self.uninitialize {
                CoUninitialize();
            }
        }
    }
}

fn media_type(subtype: &GUID) -> super::super::Result<IMFMediaType> {
    let kind = unsafe { MFCreateMediaType()? };
    unsafe {
        kind.SetGUID(&MF_MT_MAJOR_TYPE, &MFMediaType_Audio)?;
        kind.SetGUID(&MF_MT_SUBTYPE, subtype)?;
        kind.SetUINT32(&MF_MT_AUDIO_BITS_PER_SAMPLE, 16)?;
        kind.SetUINT32(&MF_MT_AUDIO_SAMPLES_PER_SECOND, 48_000)?;
        kind.SetUINT32(&MF_MT_AUDIO_NUM_CHANNELS, 2)?;
    }
    Ok(kind)
}

pub(super) fn create_transform() -> super::super::Result<IMFTransform> {
    let transform: IMFTransform =
        unsafe { CoCreateInstance(&AACMFTEncoder, None, CLSCTX_INPROC_SERVER)? };
    let output = media_type(&MFAudioFormat_AAC)?;
    unsafe {
        output.SetUINT32(&MF_MT_AUDIO_AVG_BYTES_PER_SECOND, 20_000)?;
        output.SetUINT32(&MF_MT_AAC_PAYLOAD_TYPE, 0)?;
        transform.SetOutputType(0, &output, 0)?;
        transform.SetInputType(0, &media_type(&MFAudioFormat_PCM)?, 0)?;
    }
    validate_config(&transform)?;
    unsafe {
        transform.ProcessMessage(MFT_MESSAGE_NOTIFY_BEGIN_STREAMING, 0)?;
        transform.ProcessMessage(MFT_MESSAGE_NOTIFY_START_OF_STREAM, 0)?;
    }
    Ok(transform)
}

fn validate_config(transform: &IMFTransform) -> super::super::Result<()> {
    let output = unsafe { transform.GetOutputCurrentType(0)? };
    let size = unsafe { output.GetBlobSize(&MF_MT_USER_DATA)? };
    let mut data = vec![0; size as usize];
    unsafe { output.GetBlob(&MF_MT_USER_DATA, &mut data, None)? };
    if data.get(12..14) != Some(AUDIO_SPECIFIC_CONFIG.as_slice()) {
        return Err("AAC encoder returned an unexpected AudioSpecificConfig".into());
    }
    Ok(())
}

pub(super) fn create_sample(
    pcm: &[i16],
    time: i64,
    duration: i64,
) -> super::super::Result<IMFSample> {
    let bytes: Vec<u8> = pcm.iter().flat_map(|sample| sample.to_le_bytes()).collect();
    let buffer = unsafe { MFCreateMemoryBuffer(bytes.len() as u32)? };
    let mut target = std::ptr::null_mut();
    unsafe {
        buffer.Lock(&mut target, None, None)?;
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), target, bytes.len());
        buffer.Unlock()?;
        buffer.SetCurrentLength(bytes.len() as u32)?;
        let sample = MFCreateSample()?;
        sample.AddBuffer(&buffer)?;
        sample.SetSampleTime(time)?;
        sample.SetSampleDuration(duration)?;
        Ok(sample)
    }
}

pub(super) fn read_sample(sample: &IMFSample) -> super::super::Result<Vec<u8>> {
    let buffer = unsafe { sample.ConvertToContiguousBuffer()? };
    let mut pointer = std::ptr::null_mut();
    let mut length = 0;
    unsafe {
        buffer.Lock(&mut pointer, None, Some(&mut length))?;
        let data = if length == 0 {
            Vec::new()
        } else if pointer.is_null() {
            buffer.Unlock()?;
            return Err("AAC output buffer has no data pointer".into());
        } else {
            std::slice::from_raw_parts(pointer, length as usize).to_vec()
        };
        buffer.Unlock()?;
        Ok(data)
    }
}
