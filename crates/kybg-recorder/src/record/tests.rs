use super::*;

const BASE: &str = "--window 1 --pid 1 --output o --seconds 1";

fn parse_line(line: &str) -> Result<Options, &'static str> {
    parse(line.split_whitespace().map(OsString::from))
}

fn parse_with_base(extra: &str) -> Result<Options, &'static str> {
    parse_line(&format!("{BASE} {extra}"))
}

#[test]
fn parses_defaults_and_optional_flags() {
    let opts = parse_line("--window 42 --pid 9001 --output out.mp4 --seconds 15").unwrap();
    assert_eq!(
        opts.target,
        Target {
            hwnd: 42,
            pid: 9001
        }
    );
    assert_eq!(opts.size, None);
    assert_eq!(opts.fps.get(), 30);
    assert_eq!(opts.bitrate_mbps, None);
    assert_eq!(opts.duration, Duration::from_secs(15));
    assert_eq!(opts.color, OutputColor::Sdr);
    assert_eq!(opts.output, PathBuf::from("out.mp4"));
}

#[test]
fn parses_reordered_optional_flags() {
    let reordered = parse_line(
        "--size 1920x1080 --fps 240 --bitrate-mbps 12 --seconds 3600 --output clip.mp4 --pid 1 --window 1",
    )
    .unwrap();
    assert_eq!(
        reordered.size,
        Some(Size {
            width: 1920,
            height: 1080
        })
    );
    assert_eq!(reordered.fps.get(), 240);
    assert_eq!(reordered.bitrate_mbps.map(NonZeroU32::get), Some(12));
    assert_eq!(reordered.duration, Duration::from_secs(3600));
}

#[test]
fn accepts_boundary_values() {
    let min = parse_with_base("--fps 1 --size 2x2 --bitrate-mbps 1").unwrap();
    assert_eq!(
        min.size,
        Some(Size {
            width: 2,
            height: 2
        })
    );
    assert_eq!(min.fps.get(), 1);
    assert_eq!(min.bitrate_mbps.map(NonZeroU32::get), Some(1));
    assert_eq!(min.duration, Duration::from_secs(1));

    let max = parse_line(&format!(
        "--window {} --pid {} --output b.mp4 --seconds 3600 --fps 240 --bitrate-mbps 60 --size 8192x8192",
        isize::MAX,
        u32::MAX,
    ))
    .unwrap();
    assert_eq!(
        max.target,
        Target {
            hwnd: isize::MAX,
            pid: u32::MAX
        }
    );
    assert_eq!(max.bitrate_mbps.map(NonZeroU32::get), Some(60));
    assert_eq!(
        max.size,
        Some(Size {
            width: 8192,
            height: 8192
        })
    );
}

#[test]
fn supervised_recording_has_an_exclusive_stop_policy() {
    let args = "--window 1 --pid 2 --output clip.mp4";
    let supervised = parse_line(&format!("{args} --until-stop")).unwrap();
    assert!(supervised.until_stop);
    assert!(!parse_with_base("").unwrap().until_stop);
    assert!(parse_with_base("--until-stop").is_err());
    assert!(parse_line(&format!("{args} --until-stop --until-stop")).is_err());
}

#[test]
fn supports_non_utf8_os_string_output() {
    #[cfg(unix)]
    let raw_path = {
        use std::os::unix::ffi::OsStringExt;
        OsString::from_vec(vec![b'o', b'u', b't', 0xff, b'.', b'm', b'p', b'4'])
    };
    #[cfg(windows)]
    let raw_path = {
        use std::os::windows::ffi::OsStringExt;
        OsString::from_wide(&[b'o' as u16, 0xD800, b'.' as u16, b'm' as u16])
    };

    let args = ["--window", "10", "--pid", "20", "--output"]
        .into_iter()
        .map(OsString::from)
        .chain([
            raw_path.clone(),
            OsString::from("--seconds"),
            OsString::from("5"),
        ]);
    let opts = parse(args).unwrap();
    assert_eq!(opts.output.as_os_str(), raw_path);
}

#[test]
fn rejects_missing_and_duplicate_flags() {
    let missing = [
        "",
        "--pid 1 --output o.mp4 --seconds 1",
        "--window 1 --output o.mp4 --seconds 1",
        "--window 1 --pid 1 --seconds 1",
        "--window 1 --pid 1 --output o.mp4",
        "--window 1 --pid 1 --output o.mp4 --seconds",
    ];
    for case in missing {
        assert!(parse_line(case).is_err(), "expected failure for: {case}");
    }

    let duplicates = [
        "--window 2",
        "--pid 2",
        "--output b",
        "--seconds 2",
        "--fps 30 --fps 60",
        "--bitrate-mbps 3 --bitrate-mbps 6",
        "--bitrate-mbps 3 --bitrate-mbps 3",
        "--size 2x2 --size 4x4",
        "--color auto --color sdr",
        "--color hdr --color hdr",
    ];
    for extra in duplicates {
        assert!(
            parse_with_base(extra).is_err(),
            "expected duplicate failure for: {extra}"
        );
    }
}

#[test]
fn rejects_invalid_numeric_and_flag_values() {
    let standalone = [
        "--window 0 --pid 1 --output o --seconds 1",
        "--window -1 --pid 1 --output o --seconds 1",
        "--window +1 --pid 1 --output o --seconds 1",
        "--window 0x10 --pid 1 --output o --seconds 1",
        "--window 1 --pid 0 --output o --seconds 1",
        "--window 1 --pid 1 --output o --seconds 0",
        "--window 1 --pid 1 --output o --seconds 3601",
    ];
    for case in standalone {
        assert!(parse_line(case).is_err(), "expected failure for: {case}");
    }
    for extra in ["--fps 0", "--fps 241", "--extra x", "extra"] {
        assert!(
            parse_with_base(extra).is_err(),
            "expected failure for: {extra}"
        );
    }
    let empty_out = [
        "--window",
        "1",
        "--pid",
        "1",
        "--output",
        "",
        "--seconds",
        "1",
    ];
    assert!(parse(empty_out.into_iter().map(OsString::from)).is_err());
}

#[test]
fn rejects_invalid_size_values() {
    for size in ["3x4", "4x3", "0x4", "8194x4", "1920X1080", "2x2x2", "1920"] {
        assert!(
            parse_with_base(&format!("--size {size}")).is_err(),
            "expected size failure for: {size}"
        );
    }
}

#[test]
fn parses_color_flag_variants() {
    for (flag, expected) in [
        ("auto", OutputColor::Auto),
        ("sdr", OutputColor::Sdr),
        ("hdr", OutputColor::Hdr),
    ] {
        let opts = parse_with_base(&format!("--color {flag}")).unwrap();
        assert_eq!(opts.color, expected);
    }

    let reordered =
        parse_line("--color hdr --window 1 --pid 2 --output clip.mp4 --until-stop").unwrap();
    assert_eq!(reordered.color, OutputColor::Hdr);
    assert!(reordered.until_stop);

    fn assert_traits<T: Copy + Eq + std::fmt::Debug>(value: T) -> T {
        let copied = value;
        assert_eq!(copied, value);
        let _ = format!("{copied:?}");
        copied
    }
    assert_eq!(assert_traits(OutputColor::default()), OutputColor::Sdr);
    assert_eq!(assert_traits(OutputColor::Auto), OutputColor::Auto);
}

#[test]
fn rejects_invalid_color_flag_values() {
    for invalid in ["", "AUTO", "SDR", "HDR", "bt709", "pq", "unknown"] {
        let args = [
            "--window",
            "1",
            "--pid",
            "1",
            "--output",
            "o",
            "--seconds",
            "1",
            "--color",
            invalid,
        ];
        assert!(
            parse(args.into_iter().map(OsString::from)).is_err(),
            "expected color failure for: {invalid}"
        );
    }

    #[cfg(unix)]
    {
        use std::os::unix::ffi::OsStringExt;
        let bad_utf8 = OsString::from_vec(vec![b's', b'd', 0xff]);
        let args = [
            OsString::from("--window"),
            OsString::from("1"),
            OsString::from("--pid"),
            OsString::from("1"),
            OsString::from("--output"),
            OsString::from("o"),
            OsString::from("--seconds"),
            OsString::from("1"),
            OsString::from("--color"),
            bad_utf8,
        ];
        assert!(parse(args.into_iter()).is_err());
    }

    assert!(parse_with_base("--color").is_err());
    assert!(parse_with_base("--color=sdr").is_err());
}

#[test]
fn rejects_invalid_bitrate_mbps_values() {
    for invalid in ["", "0", "61", "-1", "+3", "3.5", "0x10", "3M"] {
        let args = [
            "--window",
            "1",
            "--pid",
            "1",
            "--output",
            "o",
            "--seconds",
            "1",
            "--bitrate-mbps",
            invalid,
        ];
        assert!(
            parse(args.into_iter().map(OsString::from)).is_err(),
            "expected bitrate failure for: {invalid}"
        );
    }

    assert!(parse_with_base("--bitrate-mbps").is_err());
    assert!(parse_with_base("--bitrate-mbps=3").is_err());
}
