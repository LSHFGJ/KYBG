use super::Result;
use std::io::{self, Read};
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
};
use std::time::Duration;
use windows::Win32::System::Performance::{QueryPerformanceCounter, QueryPerformanceFrequency};

mod utc;
pub(super) use utc::ClockSample;

#[link(name = "kernel32")]
unsafe extern "system" {
    fn GetSystemTimePreciseAsFileTime(time: *mut windows::Win32::Foundation::FILETIME);
}

const TICKS_PER_SECOND: u128 = 10_000_000;
const NANOS_PER_TICK: u64 = 100;

pub(super) struct CaptureClock {
    origin: u64,
    frequency: u64,
}

impl CaptureClock {
    pub(super) fn new(origin: u64) -> Result<Self> {
        let mut frequency = 0;
        unsafe { QueryPerformanceFrequency(&mut frequency)? };
        if frequency <= 0 {
            return Err("Capture clock is unavailable".into());
        }
        Ok(Self {
            origin,
            frequency: frequency as u64,
        })
    }

    pub(super) fn elapsed(&self, last_pts: u64, limit: Duration) -> Result<Duration> {
        let mut counter = 0;
        unsafe { QueryPerformanceCounter(&mut counter)? };
        let ticks = u128::try_from(counter)? * TICKS_PER_SECOND / u128::from(self.frequency);
        let elapsed = u64::try_from(ticks)?.saturating_sub(self.origin);
        Ok(media_elapsed(elapsed, last_pts, limit))
    }

    pub(super) fn utc_sample(&self) -> Option<ClockSample> {
        let mut before = 0;
        let mut after = 0;
        let mut time = windows::Win32::Foundation::FILETIME::default();
        unsafe {
            QueryPerformanceCounter(&mut before).ok()?;
            GetSystemTimePreciseAsFileTime(&mut time);
            QueryPerformanceCounter(&mut after).ok()?;
        }
        let filetime = (u64::from(time.dwHighDateTime) << 32) | u64::from(time.dwLowDateTime);
        ClockSample::new(
            self.origin,
            self.frequency,
            utc::UtcReading {
                before,
                after,
                filetime,
            },
        )
    }
}

fn media_elapsed(clock: u64, last_pts: u64, limit: Duration) -> Duration {
    // A composited frame may carry a presentation time ahead of the counter sampled on receipt.
    let ticks = clock.max(last_pts.saturating_add(1));
    Duration::from_nanos(ticks.saturating_mul(NANOS_PER_TICK)).min(limit)
}

pub(super) struct Stop(Option<Arc<AtomicBool>>);

impl Stop {
    pub(super) fn new(supervised: bool) -> Result<Self> {
        if !supervised {
            return Ok(Self(None));
        }
        let flag = Arc::new(AtomicBool::new(false));
        let signal = Arc::clone(&flag);
        std::thread::Builder::new()
            .name("capture-control".into())
            .spawn(move || {
                let mut input = io::stdin().lock();
                let mut bytes = [0; 64];
                loop {
                    match input.read(&mut bytes) {
                        Ok(0) => break,
                        Ok(_) => continue,
                        Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                        Err(_) => break,
                    }
                }
                signal.store(true, Ordering::Release);
            })?;
        Ok(Self(Some(flag)))
    }

    pub(super) fn requested(&self) -> bool {
        self.0
            .as_ref()
            .is_some_and(|flag| flag.load(Ordering::Acquire))
    }

    pub(super) fn is_supervised(&self) -> bool {
        self.0.is_some()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn stopping_preserves_the_last_frame_and_the_capture_limit() {
        let limit = Duration::from_millis(10);
        assert_eq!(Duration::from_nanos(100), media_elapsed(0, 0, limit));
        assert_eq!(Duration::from_nanos(5_100), media_elapsed(40, 50, limit));
        assert_eq!(Duration::from_nanos(8_000), media_elapsed(80, 50, limit));
        assert_eq!(limit, media_elapsed(110_000, 99_999, limit));
    }
}
