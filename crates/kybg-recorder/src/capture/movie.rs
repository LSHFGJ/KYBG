#[path = "movie/sample.rs"]
mod sample;
#[path = "movie/timing.rs"]
mod timing;

use filmcraft_isobmff::{Brand, FragmentedWriter, TrackConfig, WriteSample, WriterOptions};
use filmcraft_isobmff::{ColorInfo, SampleEntry};
use sample::{Configuration, convert};
use std::{
    fs::File,
    io::{self, BufWriter, Write},
};
use timing::Timeline;

const FILE_BUFFER_BYTES: usize = 64 * 1024;
const FRAGMENT_BYTES: usize = 4 * 1024 * 1024;
const FRAGMENT_SECONDS: u64 = 2;

pub struct Movie {
    file: Option<File>,
    writer: Option<FragmentedWriter<BufWriter<File>>>,
    configuration: Option<Configuration>,
    dimensions: (u16, u16),
    pending: Option<Pending>,
    timeline: Timeline,
    fragment_bytes: usize,
    fragment_ticks: u64,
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
        size: super::Size,
        duration: std::time::Duration,
    ) -> super::Result<Self> {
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
            pending: None,
            timeline: Timeline::new(duration)?,
            fragment_bytes: 0,
            fragment_ticks: 0,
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
            self.write_pending(previous, duration)?;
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
        entry.video.as_mut().unwrap().color = Some(ColorInfo::Nclx {
            primaries: 9,
            transfer: 16,
            matrix: 9,
            full_range: false,
        });
        let mut writer = FragmentedWriter::new(
            BufWriter::with_capacity(
                FILE_BUFFER_BYTES,
                self.file
                    .take()
                    .ok_or_else(|| invalid("movie already started"))?,
            ),
            WriterOptions::new(Brand::Mp4),
        );
        writer.add_track(TrackConfig::new(entry, self.timeline.timescale()))?;
        self.writer = Some(writer);
        Ok(())
    }

    fn write_pending(&mut self, pending: Pending, duration: u32) -> super::Result<()> {
        if pending.keyframe && self.fragment_bytes > 0 {
            self.flush_fragment()?;
        }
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
        self.fragment_bytes += pending.data.len();
        self.fragment_ticks += u64::from(duration);
        if self.fragment_bytes >= FRAGMENT_BYTES
            || self.fragment_ticks >= u64::from(self.timeline.timescale()) * FRAGMENT_SECONDS
        {
            self.flush_fragment()?;
        }
        Ok(())
    }

    fn flush_fragment(&mut self) -> super::Result<()> {
        self.writer
            .as_mut()
            .ok_or_else(|| invalid("movie not started"))?
            .flush_fragment()?;
        self.fragment_bytes = 0;
        self.fragment_ticks = 0;
        Ok(())
    }

    pub fn finish(mut self) -> super::Result<()> {
        let pending = self
            .pending
            .take()
            .ok_or_else(|| invalid("movie contains no frames"))?;
        let duration = self.timeline.end_tick() - pending.tick;
        self.write_pending(pending, duration)?;
        let mut file = self
            .writer
            .take()
            .ok_or_else(|| invalid("movie not started"))?
            .finish()?;
        file.flush()?;
        Ok(())
    }
}
