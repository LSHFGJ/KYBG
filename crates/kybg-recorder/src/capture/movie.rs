#[path = "movie/sample.rs"]
mod sample;
#[path = "movie/timing.rs"]
mod timing;

use filmcraft_isobmff::{Brand, Mp4Writer, TrackConfig, WriteSample, WriterOptions};
use filmcraft_isobmff::{ColorInfo, SampleEntry};
use sample::{Configuration, convert};
use std::{
    fs::File,
    io::{self, BufWriter},
    time::Duration,
};
use timing::Timeline;

const FILE_BUFFER_BYTES: usize = 64 * 1024;
const AUDIO_TIMESCALE: u32 = 48_000;
const AUDIO_SAMPLES: u32 = 1_024;

pub struct MovieOptions {
    pub duration: Duration,
    pub audio: bool,
}

pub struct Movie {
    file: Option<File>,
    writer: Option<Mp4Writer<BufWriter<File>>>,
    configuration: Option<Configuration>,
    dimensions: (u16, u16),
    hdr: bool,
    audio: bool,
    audio_pending: Option<Vec<u8>>,
    audio_ticks: u64,
    pending: Option<Pending>,
    timeline: Timeline,
}

struct Pending {
    data: Vec<u8>,
    tick: u32,
    keyframe: bool,
}

fn invalid(message: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

impl Movie {
    pub fn new(
        file: File,
        encoding: super::Encoding,
        options: MovieOptions,
    ) -> super::Result<Self> {
        let size = encoding.size;
        let width = u16::try_from(size.width)
            .ok()
            .filter(|&n| n != 0)
            .ok_or_else(|| invalid("invalid video width"))?;
        let height = u16::try_from(size.height)
            .ok()
            .filter(|&n| n != 0)
            .ok_or_else(|| invalid("invalid video height"))?;
        Ok(Self {
            file: Some(file),
            writer: None,
            configuration: None,
            dimensions: (width, height),
            hdr: matches!(encoding.profile, super::ColorProfile::Hdr),
            audio: options.audio,
            audio_pending: None,
            audio_ticks: 0,
            pending: None,
            timeline: Timeline::new(options.duration)?,
        })
    }

    pub fn push(&mut self, packet: &super::Packet) -> super::Result<()> {
        let parsed = convert(&packet.data)?;
        let tick = self.timeline.check(packet.pts_100ns)?;
        if self.writer.is_none() {
            if !packet.keyframe || !parsed.idr {
                return Err(invalid("first packet must be an IDR keyframe").into());
            }
            let config = parsed
                .configuration
                .clone()
                .ok_or_else(|| invalid("first packet lacks VPS, SPS or PPS"))?;
            self.start(&config)?;
            self.configuration = Some(config);
        } else if let Some(config) = &parsed.configuration
            && Some(config) != self.configuration.as_ref()
        {
            return Err(invalid("HEVC parameter sets changed").into());
        }
        if packet.keyframe != parsed.idr {
            return Err(invalid("keyframe flag does not match IDR").into());
        }
        if let Some(previous) = self.pending.take() {
            let duration = tick - previous.tick;
            if duration > 0 {
                self.write_pending(previous, duration)?;
            }
        }
        self.timeline.commit(packet.pts_100ns, tick);
        self.pending = Some(Pending {
            data: parsed.data,
            tick,
            keyframe: packet.keyframe,
        });
        Ok(())
    }

    fn start(&mut self, config: &Configuration) -> super::Result<()> {
        let mut entry = SampleEntry::hevc(config.hevc()?, self.dimensions.0, self.dimensions.1);
        let (primaries, transfer, matrix) = if self.hdr { (9, 16, 9) } else { (1, 1, 1) };
        entry.video.as_mut().unwrap().color = Some(ColorInfo::Nclx {
            primaries,
            transfer,
            matrix,
            full_range: false,
        });
        let file = self
            .file
            .take()
            .ok_or_else(|| invalid("movie already started"))?;
        let mut options = WriterOptions::new(Brand::Mp4);
        options.movie_timescale = AUDIO_TIMESCALE;
        let mut writer =
            Mp4Writer::new(BufWriter::with_capacity(FILE_BUFFER_BYTES, file), options)?;
        writer.add_track(TrackConfig::new(entry, self.timeline.timescale()))?;
        if self.audio {
            let entry = SampleEntry::aac(vec![0x11, 0x90], 2, AUDIO_TIMESCALE);
            let mut audio = TrackConfig::new(entry, AUDIO_TIMESCALE);
            audio.media_start = Some(i64::from(AUDIO_SAMPLES));
            writer.add_track(audio)?;
        }
        self.writer = Some(writer);
        Ok(())
    }

    fn write_pending(&mut self, pending: Pending, duration: u32) -> super::Result<()> {
        let writer = self
            .writer
            .as_mut()
            .ok_or_else(|| invalid("movie not started"))?;
        writer.write_sample(
            0,
            WriteSample {
                data: &pending.data,
                duration,
                composition_offset: 0,
                is_sync: pending.keyframe,
            },
        )?;
        Ok(())
    }

    pub fn push_audio(&mut self, data: &[u8]) -> super::Result<()> {
        if !self.audio || self.writer.is_none() {
            return Err(invalid("audio requires an enabled track and initial video").into());
        }
        if data.is_empty() {
            return Err(invalid("empty audio access unit").into());
        }
        if let Some(previous) = self.audio_pending.take() {
            self.write_audio(&previous, AUDIO_SAMPLES)?;
        }
        self.audio_pending = Some(data.to_vec());
        Ok(())
    }

    fn write_audio(&mut self, data: &[u8], duration: u32) -> super::Result<()> {
        self.writer
            .as_mut()
            .ok_or_else(|| invalid("movie not started"))?
            .write_sample(
                1,
                WriteSample {
                    data,
                    duration,
                    composition_offset: 0,
                    is_sync: true,
                },
            )?;
        self.audio_ticks += u64::from(duration);
        Ok(())
    }

    pub fn finish(mut self, elapsed: Duration) -> super::Result<()> {
        let pending = self
            .pending
            .take()
            .ok_or_else(|| invalid("movie contains no frames"))?;
        let duration = self.timeline.end_tick(elapsed)? - pending.tick;
        if duration > 0 {
            self.write_pending(pending, duration)?;
        }
        let end = (elapsed.as_nanos() * u128::from(AUDIO_TIMESCALE) + 500_000_000) / 1_000_000_000;
        let expected = end.div_ceil(u128::from(AUDIO_SAMPLES)) + 1;
        let pending = u128::from(self.audio_pending.is_some());
        if self.audio
            && (end == 0
                || u128::from(self.audio_ticks / u64::from(AUDIO_SAMPLES)) + pending != expected)
        {
            return Err(invalid("audio access unit count does not match elapsed duration").into());
        }
        if let Some(audio) = self.audio_pending.take() {
            let final_duration = (end - 1) % u128::from(AUDIO_SAMPLES) + 1;
            self.write_audio(&audio, final_duration as u32)?;
        }
        self.writer
            .take()
            .ok_or_else(|| invalid("movie not started"))?
            .finish()?;
        Ok(())
    }
}
