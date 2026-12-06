#[path = "soundtrack/timeline.rs"]
mod timeline;

use super::aac::AacEncoder;
use super::audio::{GameAudio, PcmBlock};
use super::movie::Movie;
use std::time::{Duration, Instant};
use timeline::{FRAMES_PER_AU, Timeline, WriteTarget, elapsed_frames};

const CHANNELS: usize = 2;
const MAX_LATENESS: Duration = Duration::from_secs(1);
const TAIL_POLL: Duration = Duration::from_millis(10);
const MAX_BLOCKS_PER_PUMP: usize = 128;
const MAX_AUS_PER_PUMP: usize = 48;
const MAX_BLOCK_SAMPLES: usize = 48_000 * CHANNELS * 2;

struct AudioHorizon {
    end: u64,
    silence_until: u64,
}

pub(crate) struct Soundtrack {
    audio: Option<GameAudio>,
    degradation: Option<String>,
    encoder: AacEncoder,
    prefix_packets: Vec<Vec<u8>>,
    timeline: Option<Timeline>,
    block: Option<PcmBlock>,
    samples: Vec<i16>,
    written: u64,
}

impl Soundtrack {
    pub(crate) fn open(pid: u32) -> super::Result<Self> {
        let audio = GameAudio::open(pid)?;
        let mut encoder = AacEncoder::new()?;
        let prefix_packets = encoder.push(&[0; FRAMES_PER_AU * CHANNELS])?;
        Ok(Self {
            audio: Some(audio),
            degradation: None,
            encoder,
            prefix_packets,
            timeline: None,
            block: None,
            samples: Vec::with_capacity(FRAMES_PER_AU * CHANNELS),
            written: 0,
        })
    }

    pub(crate) fn start(&mut self, origin: u64) {
        self.timeline = Some(Timeline::new(origin));
    }

    pub(crate) fn pump(&mut self, elapsed: Duration, movie: &mut Movie) -> super::Result<()> {
        let end = elapsed_frames(elapsed)?;
        let safe = elapsed_frames(elapsed.saturating_sub(MAX_LATENESS))?;
        self.position()?;
        self.write_prefix(movie)?;
        self.check_failure();
        self.advance(
            AudioHorizon {
                end,
                silence_until: safe,
            },
            movie,
        )?;
        Ok(())
    }

    pub(crate) fn finish(
        mut self,
        elapsed: Duration,
        movie: &mut Movie,
    ) -> super::Result<Option<String>> {
        let end = elapsed_frames(elapsed)?;
        if self.position()? > end {
            return Err("Audio timeline exceeds the requested end".into());
        }
        self.write_prefix(movie)?;
        self.finish_timeline(end, movie)?;
        self.check_failure();
        if !self.samples.is_empty() {
            self.samples.resize(FRAMES_PER_AU * CHANNELS, 0);
            self.encode(movie)?;
        }
        let packets = self.encoder.finish()?;
        self.write_packets(movie, packets)?;
        let expected = end
            .div_ceil(FRAMES_PER_AU as u64)
            .checked_add(1)
            .ok_or("AAC packet count overflow")?;
        if self.written != expected {
            return Err("AAC output does not cover the requested audio span".into());
        }
        Ok(self.degradation)
    }

    fn finish_timeline(&mut self, end: u64, movie: &mut Movie) -> super::Result<()> {
        let deadline = Instant::now() + MAX_LATENESS;
        while self.position()? < end {
            let before = self.position()?;
            let safe = if self.audio.is_none() || Instant::now() >= deadline {
                end
            } else {
                before
            };
            let consumed = self.advance(
                AudioHorizon {
                    end,
                    silence_until: safe,
                },
                movie,
            )?;
            if self.position()? == before && !consumed {
                if Instant::now() >= deadline {
                    return Err("Audio timeline made no progress".into());
                }
                std::thread::sleep(TAIL_POLL);
            }
        }
        Ok(())
    }

    fn position(&self) -> super::Result<u64> {
        Ok(self
            .timeline
            .as_ref()
            .ok_or("Audio timeline has not started")?
            .position())
    }

    fn advance(&mut self, horizon: AudioHorizon, movie: &mut Movie) -> super::Result<bool> {
        let AudioHorizon {
            end,
            silence_until: safe,
        } = horizon;
        let mut blocks = 0;
        let mut aus = 0;
        let mut consumed = false;
        while self.position()? < end && aus < MAX_AUS_PER_PUMP {
            if self.block.is_none() {
                if blocks == MAX_BLOCKS_PER_PUMP {
                    break;
                }
                self.block = self.next_block();
                consumed |= self.block.is_some();
                blocks += 1;
                if self.block.is_none() {
                    let silence_end = if self.audio.is_none() { end } else { safe };
                    if self.position()? >= silence_end {
                        break;
                    }
                    self.fill_silence(silence_end)?;
                }
            }
            if let Some(block) = &self.block {
                let timeline = self
                    .timeline
                    .as_mut()
                    .ok_or("Audio timeline has not started")?;
                if timeline.append(
                    (block.ticks, &block.samples),
                    WriteTarget {
                        end,
                        samples: &mut self.samples,
                    },
                )? {
                    self.block = None;
                }
            }
            if self.samples.len() == FRAMES_PER_AU * CHANNELS {
                self.encode(movie)?;
                aus += 1;
            }
        }
        Ok(consumed)
    }

    fn check_failure(&mut self) {
        if let Some(audio) = &self.audio {
            match audio.failure() {
                Ok(Some(reason)) => self.degradation = Some(reason),
                Ok(None) => (),
                Err(error) => self.degradation = Some(error.to_string()),
            }
        }
    }

    fn next_block(&mut self) -> Option<PcmBlock> {
        let result = self.audio.as_mut()?.try_next();
        match result {
            Ok(Some(block)) if block.samples.len() > MAX_BLOCK_SAMPLES => {
                self.degradation = Some("Audio packet exceeds the bounded input size".into());
                self.audio = None;
                None
            }
            Ok(block) => block,
            Err(error) => {
                self.degradation = Some(error.to_string());
                self.audio = None;
                None
            }
        }
    }

    fn fill_silence(&mut self, end: u64) -> super::Result<()> {
        self.timeline
            .as_mut()
            .ok_or("Audio timeline has not started")?
            .silence(end, &mut self.samples);
        Ok(())
    }

    fn encode(&mut self, movie: &mut Movie) -> super::Result<()> {
        let packets = self.encoder.push(&self.samples)?;
        self.samples.clear();
        self.write_packets(movie, packets)
    }

    fn write_prefix(&mut self, movie: &mut Movie) -> super::Result<()> {
        let packets = std::mem::take(&mut self.prefix_packets);
        self.write_packets(movie, packets)
    }

    fn write_packets(&mut self, movie: &mut Movie, packets: Vec<Vec<u8>>) -> super::Result<()> {
        for packet in packets {
            movie.push_audio(&packet)?;
            self.written = self
                .written
                .checked_add(1)
                .ok_or("AAC packet count overflow")?;
        }
        Ok(())
    }
}
