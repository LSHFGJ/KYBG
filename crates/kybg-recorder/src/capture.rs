mod aac;
mod audio;
mod clock;
mod color;
mod device;
mod encoder;
mod movie;
mod output;
mod profile;
mod soundtrack;
mod window;

use crate::record::{Options, OutputColor, Size, Target};
use clock::{CaptureClock, Stop};
use color::{ColorConverter, Conversion};
use device::Graphics;
use encoder::NvEncoder;
use movie::{Movie, MovieOptions};
use profile::DisplayProfile;
use recording_core::CaptureCadence;
use soundtrack::Soundtrack;
use std::fs::File;
use std::num::NonZeroU32;
use std::time::{Duration, Instant};
use window::{Frame, WindowFrames};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error + Send + Sync>>;

const FIRST_FRAME_TIMEOUT: Duration = Duration::from_secs(5);
const AUDIO_POLL: Duration = Duration::from_millis(50);
const DISPLAY_POLL: Duration = Duration::from_secs(1);
const NANOS_PER_CAPTURE_TICK: u128 = 100;
const DEFAULT_MAX_WIDTH: u32 = 1920;
const DEFAULT_MAX_HEIGHT: u32 = 1080;

#[derive(Clone, Copy, PartialEq, Eq)]
enum ColorProfile {
    Sdr,
    Hdr,
}

#[derive(Clone, Copy)]
struct Encoding {
    size: Size,
    profile: ColorProfile,
    bitrate_mbps: Option<NonZeroU32>,
}

struct Packet {
    data: Vec<u8>,
    pts_100ns: u64,
    keyframe: bool,
}

struct Recording {
    encoder: NvEncoder,
    converter: ColorConverter,
    movie: Movie,
    soundtrack: Option<Soundtrack>,
    cadence: CaptureCadence,
}

struct RecordingOutput {
    file: File,
    conversion: Conversion,
}

struct Session {
    frames: WindowFrames,
    display: DisplayProfile,
    source_profile: ColorProfile,
    stop: Stop,
    limit: Duration,
    next_display_check: Instant,
}

fn stage<T>(name: &str, result: Result<T>) -> Result<T> {
    result.map_err(|error| format!("{name}: {error}").into())
}

impl Recording {
    fn open(graphics: &Graphics, options: &Options, output: RecordingOutput) -> Result<Self> {
        let encoding = output.conversion.encoding;
        Ok(Self {
            encoder: stage(
                "Open video encoder",
                NvEncoder::new(&graphics.device, encoding, options.fps.get()),
            )?,
            converter: stage(
                "Create color converter",
                ColorConverter::new(&graphics.device, &graphics.context, output.conversion),
            )?,
            movie: Movie::new(
                output.file,
                encoding,
                MovieOptions {
                    duration: options.duration,
                    audio: options.until_stop,
                },
            )?,
            cadence: CaptureCadence::new(options.fps, options.duration),
            soundtrack: options
                .until_stop
                .then(|| Soundtrack::open(options.target.pid))
                .transpose()?,
        })
    }

    fn submit(&mut self, frame: Frame, pts: u64) -> Result<()> {
        let texture = stage(
            "Convert frame",
            self.converter.convert(&frame.texture, frame.size),
        )?;
        let packet = stage("Encode frame", self.encoder.encode(texture, pts))?;
        stage("Write video sample", self.movie.push(&packet))
    }

    fn run(mut self, mut session: Session) -> Result<Option<i64>> {
        let first = session.first_frame()?;
        let origin = u64::try_from(first.ticks)?;
        let clock = CaptureClock::new(origin)?;
        let first_clock_sample = clock.utc_sample();
        if let Some(sound) = self.soundtrack.as_mut() {
            sound.start(origin);
        }
        self.cadence.select(first.ticks);
        self.submit(first, 0)?;
        let elapsed = self.collect(&mut session, &clock)?;
        let origin_utc =
            first_clock_sample.and_then(|first| first.origin_if_stable(&clock.utc_sample()?));
        stage("Finish video encoding", self.encoder.finish())?;
        let audio_warning = self
            .soundtrack
            .take()
            .map(|sound| stage("Finish game audio", sound.finish(elapsed, &mut self.movie)))
            .transpose()?
            .flatten();
        stage("Finish movie", self.movie.finish(elapsed))?;
        if audio_warning.is_some() {
            eprintln!("Game audio was interrupted");
        }
        Ok(origin_utc)
    }

    fn collect(&mut self, session: &mut Session, clock: &CaptureClock) -> Result<Duration> {
        let mut last_pts = 0;
        loop {
            let elapsed = clock.elapsed(last_pts, session.limit)?;
            if let Some(sound) = self.soundtrack.as_mut() {
                stage("Write game audio", sound.pump(elapsed, &mut self.movie))?;
            }
            if elapsed >= session.limit || session.stop.requested() || session.ended()? {
                return Ok(elapsed);
            }
            let wait = AUDIO_POLL.min(session.limit - elapsed);
            match session.frames.next(wait) {
                Ok(Some(frame)) => {
                    if let Some(pts) = self.cadence.select(frame.ticks)
                        && u128::from(pts) * NANOS_PER_CAPTURE_TICK < session.limit.as_nanos()
                    {
                        self.submit(frame, pts)?;
                        last_pts = pts;
                    }
                }
                Ok(None) => {}
                Err(_) if session.frames.ended() => return clock.elapsed(last_pts, session.limit),
                Err(error) => return Err(error),
            }
        }
    }
}

impl Session {
    fn first_frame(&mut self) -> Result<Frame> {
        let start = Instant::now();
        while start.elapsed() < FIRST_FRAME_TIMEOUT && !self.stop.requested() {
            if let Some(frame) = stage("Acquire first frame", self.frames.next(AUDIO_POLL))? {
                return Ok(frame);
            }
        }
        Err("The selected window produced no frames".into())
    }

    fn ended(&mut self) -> Result<bool> {
        if self.frames.ended() {
            return Ok(true);
        }
        if self.stop.is_supervised() && Instant::now() >= self.next_display_check {
            self.next_display_check = Instant::now() + DISPLAY_POLL;
            match self.display.current() {
                Ok(profile) => return Ok(profile != self.source_profile),
                Err(_) if self.frames.ended() => return Ok(true),
                Err(error) => return Err(error),
            }
        }
        Ok(false)
    }
}

fn write_recording(options: &Options, file: File) -> Result<Option<i64>> {
    let stop = Stop::new(options.until_stop)?;
    let graphics = stage("Initialize graphics", Graphics::new())?;
    let mut frames = stage(
        "Open target window",
        WindowFrames::open(options.target, &graphics.device),
    )?;
    let mut display = DisplayProfile::open(options.target)?;
    let source_profile = display.current()?;
    let encoding = Encoding {
        size: options.size.unwrap_or_else(|| default_size(frames.size())),
        profile: match options.color {
            OutputColor::Auto => source_profile,
            OutputColor::Sdr => ColorProfile::Sdr,
            OutputColor::Hdr => ColorProfile::Hdr,
        },
        bitrate_mbps: options.bitrate_mbps,
    };
    let conversion = Conversion {
        encoding,
        hdr_source: source_profile == ColorProfile::Hdr,
    };
    let recording = Recording::open(&graphics, options, RecordingOutput { file, conversion })?;
    stage("Start window capture", frames.start(options.fps))?;
    recording.run(Session {
        frames,
        display,
        source_profile,
        stop,
        limit: options.duration,
        next_display_check: Instant::now() + DISPLAY_POLL,
    })
}

fn default_size(extent: Size) -> Size {
    let width = u64::from(extent.width.max(1));
    let height = u64::from(extent.height.max(1));
    let max_width = u64::from(DEFAULT_MAX_WIDTH);
    let max_height = u64::from(DEFAULT_MAX_HEIGHT);
    let target_width = width.min(max_width).min(width * max_height / height);
    let target_height = height.min(max_height).min(height * max_width / width);
    Size {
        width: ((target_width as u32) & !1).max(2),
        height: ((target_height as u32) & !1).max(2),
    }
}

pub(crate) fn record(options: Options) -> Result<()> {
    let mut origin_utc = None;
    output::publish(&options.output, options.until_stop, |file| {
        origin_utc = write_recording(&options, file)?;
        Ok(())
    })?;
    if options.until_stop
        && let Some(origin) = origin_utc
    {
        eprintln!("KYBG_FRAME_ORIGIN_NS={origin}");
    }
    Ok(())
}
