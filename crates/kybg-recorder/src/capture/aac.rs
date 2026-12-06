#[path = "aac/media.rs"]
mod media;

use media::{Runtime, create_sample, read_sample};
use std::mem::ManuallyDrop;
use windows::Win32::Media::MediaFoundation::*;

pub(crate) const AUDIO_SPECIFIC_CONFIG: [u8; 2] = [0x11, 0x90];
const SAMPLES_PER_PUSH: usize = 2048;
const FRAMES_PER_PUSH: i64 = 1024;
const TICKS_PER_SECOND: i64 = 10_000_000;
const SAMPLE_RATE: i64 = 48_000;

pub(crate) struct AacEncoder {
    transform: IMFTransform,
    output_size: u32,
    input_frames: i64,
    finished: bool,
    _runtime: Runtime,
}

impl AacEncoder {
    pub(crate) fn new() -> super::Result<Self> {
        let runtime = Runtime::new()?;
        let transform = media::create_transform()?;
        let info = unsafe { transform.GetOutputStreamInfo(0)? };
        if info.dwFlags & MFT_OUTPUT_STREAM_PROVIDES_SAMPLES.0 as u32 != 0 {
            return Err("AAC encoder requires an unsupported output allocation mode".into());
        }
        if info.cbAlignment > 1 {
            return Err("AAC encoder requires unsupported buffer alignment".into());
        }
        Ok(Self {
            transform,
            output_size: info.cbSize.max(8192),
            input_frames: 0,
            finished: false,
            _runtime: runtime,
        })
    }

    pub(crate) fn push(&mut self, pcm: &[i16]) -> super::Result<Vec<Vec<u8>>> {
        if self.finished {
            return Err("AAC encoder has already finished".into());
        }
        if pcm.len() != SAMPLES_PER_PUSH {
            return Err("AAC input must contain exactly 1024 stereo frames".into());
        }
        let end = self
            .input_frames
            .checked_add(FRAMES_PER_PUSH)
            .ok_or("AAC timestamp overflow")?;
        let start_time = self
            .input_frames
            .checked_mul(TICKS_PER_SECOND)
            .ok_or("AAC timestamp overflow")?
            / SAMPLE_RATE;
        let end_time = end
            .checked_mul(TICKS_PER_SECOND)
            .ok_or("AAC timestamp overflow")?
            / SAMPLE_RATE;
        let sample = create_sample(pcm, start_time, end_time - start_time)?;
        unsafe { self.transform.ProcessInput(0, &sample, 0)? };
        self.input_frames = end;
        self.collect()
    }

    pub(crate) fn finish(&mut self) -> super::Result<Vec<Vec<u8>>> {
        if self.finished {
            return Err("AAC encoder has already finished".into());
        }
        self.finished = true;
        unsafe {
            self.transform
                .ProcessMessage(MFT_MESSAGE_NOTIFY_END_OF_STREAM, 0)?;
            self.transform
                .ProcessMessage(MFT_MESSAGE_COMMAND_DRAIN, 0)?;
        }
        self.collect()
    }

    fn collect(&self) -> super::Result<Vec<Vec<u8>>> {
        let mut packets = Vec::new();
        loop {
            let sample = unsafe { MFCreateSample()? };
            let buffer = unsafe { MFCreateMemoryBuffer(self.output_size)? };
            unsafe { sample.AddBuffer(&buffer)? };
            let mut output = MFT_OUTPUT_DATA_BUFFER {
                pSample: ManuallyDrop::new(Some(sample)),
                ..Default::default()
            };
            let mut status = 0;
            let result = unsafe {
                self.transform
                    .ProcessOutput(0, std::slice::from_mut(&mut output), &mut status)
            };
            let sample = unsafe { ManuallyDrop::take(&mut output.pSample) };
            unsafe { ManuallyDrop::drop(&mut output.pEvents) };
            match result {
                Err(error) if error.code() == MF_E_TRANSFORM_NEED_MORE_INPUT => break,
                Err(error) => return Err(error.into()),
                Ok(()) => {
                    let sample = sample.ok_or("AAC encoder produced no sample")?;
                    let packet = read_sample(&sample)?;
                    if packet.is_empty() {
                        return Err("AAC encoder produced an empty sample".into());
                    }
                    packets.push(packet);
                }
            }
        }
        Ok(packets)
    }
}
