use std::io::{self, Read, Write};

use recording_core::{dispatch, read_frame, write_frame};

#[cfg(windows)]
mod windows_pipe;

const MAX_PIPE_LEAF_LEN: usize = 128;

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

fn run() -> Result<(), &'static str> {
    let mut args = std::env::args_os().skip(1);
    match (args.next(), args.next(), args.next(), args.next()) {
        (Some(flag), None, None, None) if flag == "--stdio" => {
            serve(&mut io::stdin().lock(), &mut io::stdout().lock())
                .map_err(|_| "Connection closed")
        }
        (None, None, None, None) => run_pipe(None),
        (Some(flag), Some(name), None, None) if flag == "--pipe-name" => {
            let name = name
                .to_str()
                .filter(|name| valid_leaf(name))
                .ok_or("Invalid pipe name")?;
            run_pipe(Some(name))
        }
        _ => Err("Usage: kybg-recorder [--stdio | --pipe-name NAME]"),
    }
}

#[cfg(windows)]
fn run_pipe(name: Option<&str>) -> Result<(), &'static str> {
    windows_pipe::run(name).map_err(|_| "Named pipe unavailable")
}

#[cfg(not(windows))]
fn run_pipe(_name: Option<&str>) -> Result<(), &'static str> {
    Err("Named pipes are only available on Windows")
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
}
