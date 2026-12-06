use std::ffi::OsString;
use std::num::NonZeroU32;
use std::path::PathBuf;
use std::time::Duration;

const DEFAULT_FPS: NonZeroU32 = NonZeroU32::new(30).unwrap();
const MIN_SECONDS: u64 = 1;
const MAX_SECONDS: u64 = 3_600;
const SESSION_LIMIT: Duration = Duration::from_hours(12);
const MIN_FPS: u32 = 1;
const MAX_FPS: u32 = 240;
const MIN_BITRATE_MBPS: u32 = 1;
const MAX_BITRATE_MBPS: u32 = 60;
const MIN_DIMENSION: u32 = 2;
const MAX_DIMENSION: u32 = 8_192;

#[cfg_attr(not(windows), allow(dead_code))]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Target {
    pub(crate) hwnd: isize,
    pub(crate) pid: u32,
}

#[cfg_attr(not(windows), allow(dead_code))]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct Size {
    pub(crate) width: u32,
    pub(crate) height: u32,
}

#[cfg_attr(not(windows), allow(dead_code))]
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub(crate) enum OutputColor {
    Auto,
    #[default]
    Sdr,
    Hdr,
}

#[cfg_attr(not(windows), allow(dead_code))]
pub(crate) struct Options {
    pub(crate) target: Target,
    pub(crate) size: Option<Size>,
    pub(crate) fps: NonZeroU32,
    pub(crate) bitrate_mbps: Option<NonZeroU32>,
    pub(crate) duration: Duration,
    pub(crate) until_stop: bool,
    pub(crate) color: OutputColor,
    pub(crate) output: PathBuf,
}

#[derive(Default)]
struct RawOptions {
    hwnd: Option<isize>,
    pid: Option<u32>,
    output: Option<PathBuf>,
    seconds: Option<u64>,
    until_stop: Option<()>,
    fps: Option<NonZeroU32>,
    bitrate_mbps: Option<NonZeroU32>,
    size: Option<Size>,
    color: Option<OutputColor>,
}

impl RawOptions {
    fn finish(self) -> Result<Options, &'static str> {
        let hwnd = self.hwnd.ok_or("Missing --window")?;
        let pid = self.pid.ok_or("Missing --pid")?;
        let output = self.output.ok_or("Missing --output")?;
        let duration = match (self.seconds, self.until_stop) {
            (Some(seconds), None) => Duration::from_secs(seconds),
            (None, Some(())) => SESSION_LIMIT,
            _ => return Err("Choose exactly one of --seconds or --until-stop"),
        };
        Ok(Options {
            target: Target { hwnd, pid },
            size: self.size,
            fps: self.fps.unwrap_or(DEFAULT_FPS),
            bitrate_mbps: self.bitrate_mbps,
            duration,
            until_stop: self.until_stop.is_some(),
            color: self.color.unwrap_or_default(),
            output,
        })
    }
}

pub(crate) fn parse(mut args: impl Iterator<Item = OsString>) -> Result<Options, &'static str> {
    let mut raw = RawOptions::default();
    while let Some(arg) = args.next() {
        let flag = arg.to_str().ok_or("Unknown flag")?;
        apply_flag(&mut raw, flag, &mut args)?;
    }
    raw.finish()
}

fn apply_flag(
    raw: &mut RawOptions,
    flag: &str,
    args: &mut impl Iterator<Item = OsString>,
) -> Result<(), &'static str> {
    match flag {
        "--window" => set_once(&mut raw.hwnd, parse_hwnd(&require_str(args)?)?),
        "--pid" => set_once(&mut raw.pid, parse_pid(&require_str(args)?)?),
        "--output" => set_once(&mut raw.output, parse_output(require_value(args)?)?),
        "--seconds" => set_once(&mut raw.seconds, parse_seconds(&require_str(args)?)?),
        "--until-stop" => set_once(&mut raw.until_stop, ()),
        "--fps" => set_once(&mut raw.fps, parse_fps(&require_str(args)?)?),
        "--bitrate-mbps" => set_once(
            &mut raw.bitrate_mbps,
            parse_bitrate_mbps(&require_str(args)?)?,
        ),
        "--size" => set_once(&mut raw.size, parse_size(&require_str(args)?)?),
        "--color" => set_once(&mut raw.color, parse_color(&require_str(args)?)?),
        _ => Err("Unknown flag"),
    }
}

fn set_once<T>(slot: &mut Option<T>, value: T) -> Result<(), &'static str> {
    if slot.is_some() {
        return Err("Duplicate flag");
    }
    *slot = Some(value);
    Ok(())
}

fn require_value(args: &mut impl Iterator<Item = OsString>) -> Result<OsString, &'static str> {
    args.next().ok_or("Missing flag value")
}

fn require_str(args: &mut impl Iterator<Item = OsString>) -> Result<String, &'static str> {
    require_value(args)?
        .into_string()
        .map_err(|_| "Invalid flag value")
}

fn parse_decimal_digits(raw: &str) -> Result<&str, &'static str> {
    if raw.is_empty() || !raw.bytes().all(|byte| byte.is_ascii_digit()) {
        return Err("Invalid numeric value");
    }
    Ok(raw)
}

fn parse_hwnd(raw: &str) -> Result<isize, &'static str> {
    let digits = parse_decimal_digits(raw)?;
    let value = digits
        .parse::<isize>()
        .map_err(|_| "Invalid window handle")?;
    if value <= 0 {
        return Err("Invalid window handle");
    }
    Ok(value)
}

fn parse_pid(raw: &str) -> Result<u32, &'static str> {
    let digits = parse_decimal_digits(raw)?;
    let value = digits.parse::<u32>().map_err(|_| "Invalid process id")?;
    if value == 0 {
        return Err("Invalid process id");
    }
    Ok(value)
}

fn parse_output(raw: OsString) -> Result<PathBuf, &'static str> {
    if raw.is_empty() {
        return Err("Invalid output path");
    }
    Ok(PathBuf::from(raw))
}

fn parse_seconds(raw: &str) -> Result<u64, &'static str> {
    let digits = parse_decimal_digits(raw)?;
    let value = digits.parse::<u64>().map_err(|_| "Invalid duration")?;
    if !(MIN_SECONDS..=MAX_SECONDS).contains(&value) {
        return Err("Invalid duration");
    }
    Ok(value)
}

fn parse_fps(raw: &str) -> Result<NonZeroU32, &'static str> {
    let digits = parse_decimal_digits(raw)?;
    let value = digits.parse::<u32>().map_err(|_| "Invalid fps")?;
    if !(MIN_FPS..=MAX_FPS).contains(&value) {
        return Err("Invalid fps");
    }
    NonZeroU32::new(value).ok_or("Invalid fps")
}

fn parse_bitrate_mbps(raw: &str) -> Result<NonZeroU32, &'static str> {
    let digits = parse_decimal_digits(raw)?;
    let value = digits.parse::<u32>().map_err(|_| "Invalid bitrate")?;
    if !(MIN_BITRATE_MBPS..=MAX_BITRATE_MBPS).contains(&value) {
        return Err("Invalid bitrate");
    }
    NonZeroU32::new(value).ok_or("Invalid bitrate")
}

fn parse_dimension(raw: &str) -> Result<u32, &'static str> {
    let digits = parse_decimal_digits(raw)?;
    let value = digits.parse::<u32>().map_err(|_| "Invalid size")?;
    if !(MIN_DIMENSION..=MAX_DIMENSION).contains(&value) || !value.is_multiple_of(2) {
        return Err("Invalid size");
    }
    Ok(value)
}

fn parse_size(raw: &str) -> Result<Size, &'static str> {
    let (width, height) = raw.split_once('x').ok_or("Invalid size")?;
    Ok(Size {
        width: parse_dimension(width)?,
        height: parse_dimension(height)?,
    })
}

fn parse_color(raw: &str) -> Result<OutputColor, &'static str> {
    match raw {
        "auto" => Ok(OutputColor::Auto),
        "sdr" => Ok(OutputColor::Sdr),
        "hdr" => Ok(OutputColor::Hdr),
        _ => Err("Invalid color"),
    }
}

#[cfg(test)]
mod tests;
