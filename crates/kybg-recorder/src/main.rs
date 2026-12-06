use std::ffi::OsString;
use std::io::{self, Read, Write};

use recording_core::{dispatch, read_frame, write_frame};

#[cfg(windows)]
mod capture;
mod record;
#[cfg(windows)]
mod windows_pipe;

const MAX_PIPE_LEAF_LEN: usize = 128;
const USAGE: &str = "Usage: kybg-recorder [--stdio | --pipe-name NAME | record --window HWND --pid PID --output PATH (--seconds SECS | --until-stop) [--fps FPS] [--size WxH] [--bitrate-mbps MBPS] [--color auto|sdr|hdr]]";

type BoxError = Box<dyn std::error::Error + Send + Sync>;

enum Command {
    Stdio,
    Pipe(Option<String>),
    Record(record::Options),
}

fn serve(reader: &mut impl Read, writer: &mut impl Write) -> io::Result<()> {
    loop {
        let Some(request) = read_frame(reader)? else {
            return Ok(());
        };
        let response = dispatch(&request);
        write_frame(writer, &response)?;
        writer.flush()?;
    }
}

fn valid_leaf(value: &str) -> bool {
    !value.is_empty()
        && value.len() <= MAX_PIPE_LEAF_LEN
        && value != "."
        && value != ".."
        && value
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}

fn parse_command(mut args: impl Iterator<Item = OsString>) -> Result<Command, &'static str> {
    let Some(first) = args.next() else {
        return Ok(Command::Pipe(None));
    };
    if first == "record" {
        return record::parse(args).map(Command::Record);
    }
    match (first, args.next(), args.next()) {
        (flag, None, None) if flag == "--stdio" => Ok(Command::Stdio),
        (flag, Some(name), None) if flag == "--pipe-name" => {
            let name = name
                .to_str()
                .filter(|name| valid_leaf(name))
                .ok_or("Invalid pipe name")?;
            Ok(Command::Pipe(Some(name.to_owned())))
        }
        _ => Err(USAGE),
    }
}

fn execute(command: Command) -> Result<(), BoxError> {
    match command {
        Command::Stdio => serve(&mut io::stdin().lock(), &mut io::stdout().lock())
            .map_err(|_| "Connection closed".into()),
        Command::Pipe(name) => run_pipe(name.as_deref()).map_err(Into::into),
        Command::Record(options) => run_record(options),
    }
}

fn run() -> Result<(), BoxError> {
    let command = parse_command(std::env::args_os().skip(1))?;
    execute(command)
}

#[cfg(windows)]
fn run_pipe(name: Option<&str>) -> Result<(), &'static str> {
    windows_pipe::run(name).map_err(|_| "Named pipe unavailable")
}

#[cfg(not(windows))]
fn run_pipe(_name: Option<&str>) -> Result<(), &'static str> {
    Err("Named pipes are only available on Windows")
}

#[cfg(windows)]
fn run_record(options: record::Options) -> Result<(), BoxError> {
    crate::capture::record(options)
}

#[cfg(not(windows))]
fn run_record(_options: record::Options) -> Result<(), BoxError> {
    Err("Recording is only supported on Windows".into())
}

fn main() {
    if let Err(message) = run() {
        eprintln!("{message}");
        std::process::exit(1);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;
    use std::path::PathBuf;
    use std::time::Duration;

    fn parse_strs(items: &[&str]) -> Result<Command, &'static str> {
        parse_command(items.iter().map(OsString::from))
    }

    #[test]
    fn serves_multiple_requests_until_eof() {
        let mut input = Vec::new();
        for method in ["hello", "status"] {
            let request = format!(r#"{{"version":1,"id":"test-1","method":"{method}"}}"#);
            write_frame(&mut input, request.as_bytes()).unwrap();
        }
        let mut output = Vec::new();
        serve(&mut Cursor::new(input), &mut output).unwrap();
        let mut output = Cursor::new(output);
        let hello = String::from_utf8(read_frame(&mut output).unwrap().unwrap()).unwrap();
        let status = String::from_utf8(read_frame(&mut output).unwrap().unwrap()).unwrap();
        assert!(hello.contains("capabilities"));
        assert!(status.contains("idle"));
        assert_eq!(read_frame(&mut output).unwrap(), None);
    }

    #[test]
    fn rejects_invalid_frame_and_pipe_names() {
        assert!(serve(&mut Cursor::new([0; 4]), &mut Vec::new()).is_err());
        assert!(valid_leaf("synthetic-1.pipe"));
        assert!(valid_leaf(&"a".repeat(MAX_PIPE_LEAF_LEN)));
        assert!(!valid_leaf(""));
        assert!(!valid_leaf("."));
        assert!(!valid_leaf(".."));
        assert!(!valid_leaf("é"));
        assert!(!valid_leaf("../other"));
        assert!(!valid_leaf(&"a".repeat(MAX_PIPE_LEAF_LEN + 1)));
    }

    #[test]
    fn parses_existing_cli_modes() {
        assert!(matches!(parse_strs(&[]), Ok(Command::Pipe(None))));
        assert!(matches!(parse_strs(&["--stdio"]), Ok(Command::Stdio)));
        let Ok(Command::Pipe(Some(name))) = parse_strs(&["--pipe-name", "custom.pipe"]) else {
            panic!("expected named pipe command");
        };
        assert_eq!(name, "custom.pipe");
    }

    #[test]
    fn rejects_invalid_existing_cli_modes() {
        let cases: &[&[&str]] = &[
            &["--stdio", "extra"],
            &["--pipe-name"],
            &["--pipe-name", "../bad"],
            &["--pipe-name", "ok", "extra"],
            &["--unknown"],
        ];
        for case in cases {
            assert!(parse_strs(case).is_err());
        }
    }

    #[test]
    fn parses_record_subcommand() {
        let cmd = parse_strs(&[
            "record",
            "--window",
            "123",
            "--pid",
            "456",
            "--output",
            "out.mp4",
            "--seconds",
            "10",
            "--fps",
            "120",
            "--size",
            "1280x720",
        ]);
        let Ok(Command::Record(opts)) = cmd else {
            panic!("expected record command");
        };
        assert_eq!(
            opts.target,
            record::Target {
                hwnd: 123,
                pid: 456
            }
        );
        assert_eq!(
            opts.size,
            Some(record::Size {
                width: 1280,
                height: 720
            })
        );
        assert_eq!(opts.fps.get(), 120);
        assert_eq!(opts.bitrate_mbps, None);
        assert_eq!(opts.duration, Duration::from_secs(10));
        assert_eq!(opts.color, record::OutputColor::Sdr);
        assert_eq!(opts.output, PathBuf::from("out.mp4"));
        assert!(parse_strs(&["record"]).is_err());
    }

    #[test]
    fn parses_record_subcommand_with_color_and_bitrate() {
        let Ok(Command::Record(opts)) = parse_strs(&[
            "record",
            "--window",
            "123",
            "--pid",
            "456",
            "--output",
            "out.mp4",
            "--until-stop",
            "--bitrate-mbps",
            "3",
            "--color",
            "auto",
        ]) else {
            panic!("expected record command with --bitrate-mbps 3 --color auto");
        };
        assert_eq!(opts.fps.get(), 30);
        assert_eq!(opts.size, None);
        assert_eq!(opts.bitrate_mbps.map(std::num::NonZeroU32::get), Some(3));
        assert_eq!(opts.color, record::OutputColor::Auto);
    }

    #[test]
    fn usage_advertises_record_flags() {
        let Err(usage) = parse_strs(&["--unknown"]) else {
            panic!("expected usage error");
        };
        assert!(usage.contains("[--bitrate-mbps MBPS]"));
        assert!(usage.contains("[--color auto|sdr|hdr]"));
    }

    #[cfg(not(windows))]
    #[test]
    fn linux_record_fails_gracefully() {
        let Ok(cmd) = parse_strs(&[
            "record",
            "--window",
            "1",
            "--pid",
            "2",
            "--output",
            "out.mp4",
            "--seconds",
            "3",
        ]) else {
            panic!("expected valid record command");
        };
        assert!(execute(cmd).is_err());
    }
}
