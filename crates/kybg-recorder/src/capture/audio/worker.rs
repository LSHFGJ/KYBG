use super::{PcmBlock, activation, process::Process, queue::Queue};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, mpsc};
use std::time::Duration;
use windows::Win32::Media::Audio::*;
use windows::Win32::System::Com::{COINIT_MULTITHREADED, CoInitializeEx, CoUninitialize};

const POLL_INTERVAL: Duration = Duration::from_millis(10);
const CHANNELS: usize = 2;

type Result<T> = super::super::Result<T>;

pub struct State {
    pub ready: mpsc::SyncSender<Result<()>>,
    pub cancel: Arc<AtomicBool>,
    pub queue: Arc<Mutex<Queue>>,
}

pub fn run(pid: u32, state: State) {
    let com = unsafe { CoInitializeEx(None, COINIT_MULTITHREADED) };
    if let Err(error) = com.ok() {
        let _ = state.ready.send(Err(error.into()));
        return;
    }
    if let Err(error) = capture(pid, &state) {
        let message = error.to_string();
        if let Ok(mut queue) = state.queue.lock() {
            queue.terminal = Some(message.clone());
        }
        let _ = state.ready.try_send(Err(message.into()));
    }
    if let Ok(mut queue) = state.queue.lock() {
        queue.stopped = true;
    }
    unsafe {
        CoUninitialize();
    }
}

fn capture(pid: u32, state: &State) -> Result<()> {
    let process = Process::open(pid)?;
    let client = activation::activate(pid)?;
    if process.exited()? {
        return Err("Audio target process exited during initialization".into());
    }
    if state.cancel.load(Ordering::Acquire) {
        return Ok(());
    }
    let format = WAVEFORMATEX {
        wFormatTag: 1,
        nChannels: 2,
        nSamplesPerSec: 48_000,
        nAvgBytesPerSec: 192_000,
        nBlockAlign: 4,
        wBitsPerSample: 16,
        cbSize: 0,
    };
    unsafe {
        client.Initialize(
            AUDCLNT_SHAREMODE_SHARED,
            AUDCLNT_STREAMFLAGS_LOOPBACK
                | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM
                | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,
            0,
            0,
            &format,
            None,
        )?;
    }
    let audio: IAudioCaptureClient = unsafe { client.GetService()? };
    unsafe {
        client.Start()?;
    }
    if state.ready.send(Ok(())).is_err() {
        unsafe {
            let _ = client.Stop();
        }
        return Ok(());
    }
    let result = read_loop(&audio, state, &process);
    let stopped = unsafe { client.Stop() };
    result?;
    stopped?;
    Ok(())
}

fn read_loop(audio: &IAudioCaptureClient, state: &State, process: &Process) -> Result<()> {
    let mut first = true;
    while !state.cancel.load(Ordering::Acquire) {
        while unsafe { audio.GetNextPacketSize()? } != 0 {
            if state.cancel.load(Ordering::Acquire) {
                return Ok(());
            }
            let block = read_packet(audio, first)?;
            first = false;
            state
                .queue
                .lock()
                .map_err(|_| "Audio queue unavailable")?
                .push(block)?;
            if process.exited()? {
                return Ok(());
            }
        }
        if process.exited()? {
            return Ok(());
        }
        std::thread::sleep(POLL_INTERVAL);
    }
    Ok(())
}

fn read_packet(audio: &IAudioCaptureClient, first: bool) -> Result<PcmBlock> {
    let (mut data, mut frames, mut flags, mut ticks) = (std::ptr::null_mut(), 0, 0, 0);
    unsafe {
        audio.GetBuffer(&mut data, &mut frames, &mut flags, None, Some(&mut ticks))?;
    }
    if first {
        flags &= !(AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY.0 as u32);
    }
    let result = packet(data, frames, (flags, ticks));
    let released = unsafe { audio.ReleaseBuffer(frames) };
    released?;
    result
}

fn packet(data: *const u8, frames: u32, metadata: (u32, u64)) -> Result<PcmBlock> {
    let (flags, ticks) = metadata;
    if flags & AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR.0 as u32 != 0 || ticks == 0 {
        return Err("Audio timestamp invalid".into());
    }
    let len = frames as usize * CHANNELS;
    let samples = if flags & AUDCLNT_BUFFERFLAGS_SILENT.0 as u32 != 0 {
        vec![0; len]
    } else {
        if data.is_null() {
            return Err("Audio packet has no data".into());
        }
        let bytes = unsafe { std::slice::from_raw_parts(data, len * 2) };
        bytes
            .as_chunks::<2>()
            .0
            .iter()
            .map(|v| i16::from_le_bytes(*v))
            .collect()
    };
    Ok(PcmBlock { ticks, samples })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decodes_pcm_and_silence() {
        let bytes = [0xff, 0x7f, 0x00, 0x80];
        let block = packet(bytes.as_ptr(), 1, (0, 123)).unwrap();
        assert_eq!(123, block.ticks);
        assert_eq!(vec![i16::MAX, i16::MIN], block.samples);
        let silent = packet(
            std::ptr::null(),
            2,
            (AUDCLNT_BUFFERFLAGS_SILENT.0 as u32, 456),
        )
        .unwrap();
        assert_eq!(vec![0; 4], silent.samples);
    }

    #[test]
    fn rejects_invalid_timing_and_data() {
        let bytes = [0; 4];
        assert!(packet(bytes.as_ptr(), 1, (0, 0)).is_err());
        assert!(
            packet(
                bytes.as_ptr(),
                1,
                (AUDCLNT_BUFFERFLAGS_TIMESTAMP_ERROR.0 as u32, 1)
            )
            .is_err()
        );
        assert!(
            packet(
                bytes.as_ptr(),
                1,
                (AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY.0 as u32, 1)
            )
            .is_ok()
        );
        assert!(packet(std::ptr::null(), 1, (0, 1)).is_err());
    }
}
