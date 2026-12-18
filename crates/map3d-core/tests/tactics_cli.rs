mod support;

use std::{
    fs,
    io::Write,
    path::PathBuf,
    process::{Command, Stdio},
};

use map3d_core::{
    SOLIDS, Source, World,
    tactics::{RayCaster, RaySpec},
};
use serde_json::{Value, json};
use support::{packet, wall};

struct Fixture(PathBuf);

impl Fixture {
    fn new(tag: &str) -> Self {
        let name = format!(
            ".tactics-cli-test-{tag}-{}-{:?}",
            std::process::id(),
            std::thread::current().id()
        );
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join(name);
        let folder = root.join("packed/island");
        fs::create_dir_all(&folder).unwrap();
        let origin = [0.0f32, 0.0, 0.0];
        fs::write(folder.join("0_0.ktile"), packet(&wall(origin, 1), 1)).unwrap();
        let meta = json!({
            "tiles": [{
                "name": "island/0_0.ktile",
                "origin": origin,
                "bounds": [2.0, 0.0, 0.0, 2.0, 4.0, 4.0]
            }]
        });
        fs::write(root.join("packing.json"), meta.to_string()).unwrap();
        Self(root)
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn world_raycaster_auto_loads_missing_tiles() {
    let fixture = Fixture::new("autoload");
    let mut world = World::open(Source::new(&fixture.0, "island", "packed"), 1 << 20).unwrap();
    assert_eq!(world.stats().tiles, 0);

    let hit = world.cast(RaySpec::new([0.5, 1.5, 1.0], [3.5, 1.5, 1.0], SOLIDS));
    assert!(hit.is_some());
    assert_eq!(world.stats().tiles, 1);
}

#[test]
fn cli_exits_nonzero_on_missing_required_args() {
    let bin = env!("CARGO_BIN_EXE_map3d_tactics_cli");
    let out = Command::new(bin)
        .arg("--map")
        .arg("erangel")
        .output()
        .unwrap();
    assert!(!out.status.success());
    let stderr = String::from_utf8_lossy(&out.stderr);
    assert!(stderr.contains("--pack-dir"));
}

#[test]
fn cli_streams_jsonl_and_detects_wall_cover_and_los_blocking() {
    let fixture = Fixture::new("e2e");
    let bin = env!("CARGO_BIN_EXE_map3d_tactics_cli");
    let mut child = Command::new(bin)
        .args([
            "--pack-dir",
            fixture.0.to_str().unwrap(),
            "--map",
            "island",
            "--variant",
            "packed",
            "--budget-mb",
            "16",
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();

    let input = concat!(
        "\n",
        r#"{"id":"f1","safe_zone":[20000.0,100.0,5000.0],"squads":["#,
        r#"{"team_id":1,"members":[[100.0,100.0,0.0]]},"#,
        r#"{"team_id":2,"members":[[300.0,100.0,0.0]]}]}"#,
        "\n"
    );
    child
        .stdin
        .as_mut()
        .unwrap()
        .write_all(input.as_bytes())
        .unwrap();
    let output = child.wait_with_output().unwrap();
    assert!(
        output.status.success(),
        "stderr: {}",
        String::from_utf8_lossy(&output.stderr)
    );

    let stdout = String::from_utf8(output.stdout).unwrap();
    let lines: Vec<&str> = stdout.lines().collect();
    assert_eq!(lines.len(), 1);
    let parsed: Value = serde_json::from_str(lines[0]).unwrap();
    assert_eq!(parsed["id"], "f1");
    let s1 = &parsed["squads"][0];
    assert_eq!(s1["team_id"], 1);
    assert!(s1["t3d_cover_wall_ratio"].as_f64().unwrap() > 0.0);
    assert_eq!(s1["t3d_enemy_los_count"].as_f64().unwrap(), 0.0);
}
