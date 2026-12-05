mod color;
mod device;
mod encoder;
mod movie;
mod output;
mod window;

use crate::record::{Options, Size, Target};
use color::HdrConverter;
use device::Graphics;
use encoder::NvEncoder;
use movie::Movie;
use recording_core::CaptureCadence;
use std::fs::File;
use std::time::{Duration, Instant};
use window::{Frame, WindowFrames};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;

const FIRST_FRAME_TIMEOUT: Duration = Duration::from_secs(5);
const NANOS_PER_CAPTURE_TICK: u128 = 100;

struct Packet {
    data: Vec<u8>,
    pts_100ns: u64,
    keyframe: bool,
}

struct Recording {
    encoder: NvEncoder,
    converter: HdrConverter,
    movie: Movie,
    cadence: CaptureCadence,
}

fn stage<T>(name: &str, result: Result<T>) -> Result<T> {
    result.map_err(|error| format!("{name}: {error}").into())
}

impl Recording {
    fn submit(&mut self, frame: Frame, pts: u64) -> Result<()> {
        let texture = stage(
            "Convert HDR frame",
            self.converter.convert(&frame.texture, frame.size),
        )?;
        let packet = stage("Encode HDR frame", self.encoder.encode(texture, pts))?;
        stage("Write video sample", self.movie.push(&packet))
    }

    fn run(mut self, mut frames: WindowFrames, duration: Duration) -> Result<()> {
        let first = stage("Acquire first frame", frames.next(FIRST_FRAME_TIMEOUT))?
            .ok_or("The selected window produced no frames")?;
        let deadline = Instant::now() + duration;
        let end_ticks = duration.as_nanos() / NANOS_PER_CAPTURE_TICK;
        let mut next = Some(first);
        while let Some(frame) = next {
            if let Some(pts) = self.cadence.select(frame.ticks) {
                if u128::from(pts) >= end_ticks {
                    break;
                }
                self.submit(frame, pts)?;
            }
            let Some(remaining) = deadline.checked_duration_since(Instant::now()) else {
                break;
            };
            next = stage("Acquire frame", frames.next(remaining))?;
        }
        stage("Finish encoding", self.encoder.finish())?;
        stage("Finish movie", self.movie.finish())
    }
}

fn write_recording(options: &Options, file: File) -> Result<()> {
    let graphics = stage("Initialize graphics", Graphics::new())?;
    let mut frames = stage(
        "Open target window",
        WindowFrames::open(options.target, &graphics.device),
    )?;
    let extent = frames.size();
    let size = options.size.unwrap_or(Size {
        width: extent.width & !1,
        height: extent.height & !1,
    });
    let recording = Recording {
        encoder: stage(
            "Open encoder",
            NvEncoder::new(&graphics.device, size, options.fps.get()),
        )?,
        converter: stage(
            "Create HDR converter",
            HdrConverter::new(&graphics.device, &graphics.context, size),
        )?,
        movie: Movie::new(file, size, options.duration)?,
        cadence: CaptureCadence::new(options.fps, options.duration),
    };
    stage("Start window capture", frames.start(options.fps))?;
    recording.run(frames, options.duration)
}

pub(crate) fn record(options: Options) -> Result<()> {
    output::publish(&options.output, |file| write_recording(&options, file))
}
