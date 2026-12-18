#![forbid(unsafe_code)]

#[path = "map3d_tactics_cli/cli.rs"]
mod cli;
#[path = "map3d_tactics_cli/eval.rs"]
mod eval;
#[cfg(test)]
#[path = "map3d_tactics_cli/tests.rs"]
mod tests;

use std::{
    io::{self, BufRead, BufReader, BufWriter, Write},
    process::ExitCode,
};

use map3d_core::{Source, World, tactics::RayCaster};

const FLUSH_INTERVAL: usize = 32;

fn main() -> ExitCode {
    match run() {
        Ok(()) => ExitCode::SUCCESS,
        Err(msg) => {
            eprintln!("map3d_tactics_cli: {msg}");
            ExitCode::FAILURE
        }
    }
}

fn run() -> Result<(), String> {
    let config = cli::parse_args(std::env::args().skip(1))?;
    let source = Source::new(&config.pack_dir, &config.map_slug, &config.variant);
    let mut world = World::open(source, config.budget_bytes)
        .map_err(|e| format!("failed to open map world: {e:?}"))?;
    let stdin = io::stdin();
    let stdout = io::stdout();
    process_stream(
        &mut world,
        BufReader::new(stdin.lock()),
        BufWriter::new(stdout.lock()),
    )
}

fn process_stream(
    caster: &mut (impl RayCaster + ?Sized),
    reader: impl BufRead,
    mut writer: impl Write,
) -> Result<(), String> {
    let mut processed = 0usize;
    for (idx, line_res) in reader.lines().enumerate() {
        let line = line_res.map_err(|e| format!("stdin read error at line {}: {e}", idx + 1))?;
        if line.trim().is_empty() {
            continue;
        }
        let frame = eval::parse_frame(&line).map_err(|e| format!("line {}: {e}", idx + 1))?;
        let out = eval::frame_output_to_json(&eval::evaluate_frame(caster, &frame));
        serde_json::to_writer(&mut writer, &out).map_err(|e| format!("stdout write error: {e}"))?;
        writer
            .write_all(b"\n")
            .map_err(|e| format!("stdout write error: {e}"))?;
        processed += 1;
        if processed.is_multiple_of(FLUSH_INTERVAL) {
            writer
                .flush()
                .map_err(|e| format!("stdout flush error: {e}"))?;
        }
    }
    writer
        .flush()
        .map_err(|e| format!("stdout flush error: {e}"))
}
