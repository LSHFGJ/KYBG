use std::time::Duration;

pub(super) const FRAMES_PER_AU: usize = 1024;
const CHANNELS: usize = 2;
const SAMPLE_RATE: u128 = 48_000;
const TICKS_PER_SECOND: i128 = 10_000_000;
const NANOS_PER_SECOND: u128 = 1_000_000_000;

type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;

pub(super) fn elapsed_frames(elapsed: Duration) -> Result<u64> {
    let value = (elapsed.as_nanos() * SAMPLE_RATE + NANOS_PER_SECOND / 2) / NANOS_PER_SECOND;
    Ok(u64::try_from(value)?)
}

pub(super) struct WriteTarget<'a> {
    pub end: u64,
    pub samples: &'a mut Vec<i16>,
}

pub(super) struct Timeline {
    origin: u64,
    position: u64,
}

impl Timeline {
    pub(super) fn new(origin: u64) -> Self {
        Self {
            origin,
            position: 0,
        }
    }

    pub(super) fn position(&self) -> u64 {
        self.position
    }

    pub(super) fn silence(&mut self, end: u64, samples: &mut Vec<i16>) {
        let capacity = FRAMES_PER_AU - samples.len() / CHANNELS;
        let frames = end.saturating_sub(self.position).min(capacity as u64) as usize;
        samples.resize(samples.len() + frames * CHANNELS, 0);
        self.position += frames as u64;
    }

    pub(super) fn append(&mut self, block: (u64, &[i16]), target: WriteTarget<'_>) -> Result<bool> {
        let WriteTarget { end, samples } = target;
        let (ticks, pcm) = block;
        if !pcm.len().is_multiple_of(CHANNELS) {
            return Err("Invalid stereo PCM block".into());
        }
        let start = self.start_frame(ticks);
        let block_end = start + (pcm.len() / CHANNELS) as i128;
        let cursor = i128::from(self.position);
        if block_end <= cursor {
            return Ok(true);
        }
        if start > cursor {
            self.silence(end.min(u64::try_from(start)?), samples);
            return Ok(false);
        }
        let offset = usize::try_from(cursor - start)?;
        let capacity = FRAMES_PER_AU - samples.len() / CHANNELS;
        let remaining = pcm.len() / CHANNELS - offset;
        let frames = remaining
            .min(capacity)
            .min(end.saturating_sub(self.position) as usize);
        samples.extend_from_slice(&pcm[offset * CHANNELS..(offset + frames) * CHANNELS]);
        self.position += frames as u64;
        Ok(offset + frames == pcm.len() / CHANNELS)
    }

    fn start_frame(&self, ticks: u64) -> i128 {
        let delta = i128::from(ticks) - i128::from(self.origin);
        let scaled = delta * SAMPLE_RATE as i128;
        if scaled >= 0 {
            (scaled + TICKS_PER_SECOND / 2) / TICKS_PER_SECOND
        } else {
            -((-scaled + TICKS_PER_SECOND / 2) / TICKS_PER_SECOND)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn trims_before_origin_and_overlaps() {
        let mut t = Timeline::new(10_000_000);
        let mut out = Vec::new();
        assert!(
            t.append(
                (9_999_583, &[1, 2, 3, 4, 5, 6, 7, 8]),
                WriteTarget {
                    end: 20,
                    samples: &mut out
                }
            )
            .unwrap()
        );
        assert_eq!(vec![5, 6, 7, 8], out);
        assert!(
            t.append(
                (10_000_208, &[9, 10, 11, 12]),
                WriteTarget {
                    end: 20,
                    samples: &mut out
                }
            )
            .unwrap()
        );
        assert_eq!(vec![5, 6, 7, 8, 11, 12], out);
    }

    #[test]
    fn fills_gaps_and_limits_each_au() {
        let mut t = Timeline::new(1_000_000);
        let mut out = Vec::new();
        assert!(
            !t.append(
                (1_020_833, &[7, 8]),
                WriteTarget {
                    end: 2000,
                    samples: &mut out
                }
            )
            .unwrap()
        );
        assert_eq!(100, t.position());
        assert!(out.iter().all(|v| *v == 0));
        assert!(
            t.append(
                (1_020_833, &[7, 8]),
                WriteTarget {
                    end: 2000,
                    samples: &mut out
                }
            )
            .unwrap()
        );
        t.silence(u64::MAX, &mut out);
        assert_eq!(FRAMES_PER_AU, t.position() as usize);
        assert_eq!(&[7, 8], &out[200..202]);
    }

    #[test]
    fn recovers_timestamp_gap_and_overlap() {
        let mut timeline = Timeline::new(1_000_000);
        let mut samples = Vec::new();
        let mut append = |block| {
            timeline
                .append(
                    block,
                    WriteTarget {
                        end: 20,
                        samples: &mut samples,
                    },
                )
                .unwrap()
        };
        assert!(append((1_000_000, &[1, 2, 3, 4])));
        assert!(!append((1_000_833, &[5, 6, 7, 8])));
        assert!(append((1_000_833, &[5, 6, 7, 8])));
        assert!(append((1_001_042, &[9, 10, 11, 12])));
        assert_eq!(vec![1, 2, 3, 4, 0, 0, 0, 0, 5, 6, 7, 8, 11, 12], samples);
    }

    #[test]
    fn elapsed_rounds_without_incremental_drift() {
        assert_eq!(
            48_000 * 3600,
            elapsed_frames(Duration::from_secs(3600)).unwrap()
        );
        assert_eq!(1, elapsed_frames(Duration::from_nanos(20_834)).unwrap());
    }
}
