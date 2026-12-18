use map3d_core::tactics::{RayCaster, RayHit, RaySpec};

use crate::{
    cli::parse_args,
    eval::{
        build_rotation_route, evaluate_frame, frame_output_to_json, parse_frame, pubg_cm_to_world,
    },
};

struct ClearCaster;

impl RayCaster for ClearCaster {
    fn cast(&mut self, _ray: RaySpec) -> Option<RayHit> {
        None
    }
}

#[test]
fn pubg_cm_to_world_swaps_y_and_z_and_scales() {
    let pt = pubg_cm_to_world([380_000.0, 410_000.0, 2_500.0]).unwrap();
    assert_eq!(pt, [3800.0, 25.0, 4100.0]);
    assert!(pubg_cm_to_world([f64::NAN, 0.0, 0.0]).is_none());
    assert!(pubg_cm_to_world([0.0, f64::INFINITY, 0.0]).is_none());
}

#[test]
fn cli_args_parse_defaults_and_reject_invalid() {
    let cfg = parse_args(["--pack-dir", "/tmp/p", "--map", "erangel"].map(String::from)).unwrap();
    assert_eq!(cfg.variant, "zstd");
    assert_eq!(cfg.budget_bytes, 1536 * 1024 * 1024);

    assert!(parse_args(["--map", "erangel"].map(String::from)).is_err());
    assert!(parse_args(["--pack-dir", "/tmp/p"].map(String::from)).is_err());
    assert!(
        parse_args(
            [
                "--pack-dir",
                "/tmp/p",
                "--map",
                "erangel",
                "--budget-mb",
                "0"
            ]
            .map(String::from)
        )
        .is_err()
    );
    assert!(parse_args(["--bogus", "1"].map(String::from)).is_err());
}

#[test]
fn rotation_route_respects_inside_zone_and_120m_cap() {
    assert!(build_rotation_route([100.0, 10.0, 100.0], [100.0, 100.0, 50.0]).is_none());

    let short = build_rotation_route([200.0, 12.0, 100.0], [100.0, 100.0, 50.0]).unwrap();
    assert!((short.to[0] - 150.0).abs() < 1e-4);
    assert!((short.to[1] - 12.0).abs() < 1e-4);
    assert!((short.to[2] - 100.0).abs() < 1e-4);

    let capped = build_rotation_route([500.0, 12.0, 100.0], [100.0, 100.0, 50.0]).unwrap();
    assert!((capped.to[0] - 380.0).abs() < 1e-4);
}

#[test]
fn evaluate_frame_filters_invalid_members_and_caps_enemy_radius() {
    let line = r#"{
        "id": "m1:100",
        "safe_zone": [10000.0, 10000.0, 5000.0],
        "squads": [
            {"team_id": 1, "members": [[30000.0, 10000.0, 1000.0], [null, 10000.0, 1000.0]]},
            {"team_id": 2, "members": [[34000.0, 10000.0, 1000.0], [80000.0, 10000.0, 1000.0]]},
            {"team_id": 3, "members": []}
        ]
    }"#;
    let frame = parse_frame(line).unwrap();
    let mut caster = ClearCaster;
    let out = evaluate_frame(&mut caster, &frame);
    let s1 = &out.squads[0];
    assert_eq!(frame.squads[0].members.len(), 1);
    assert_eq!(
        (
            s1.team_id,
            s1.t3d_enemy_los_count,
            s1.t3d_enemy_arc_reachable_count,
            s1.t3d_rotation_exposure,
            s1.t3d_max_exposed_arc_mean,
        ),
        (1, 1.0, 1.0, 1.0, 360.0)
    );
}

#[test]
fn evaluate_frame_handles_empty_squad_and_serializes_json() {
    let line = r#"{"id":"m1:200","squads":[{"team_id":3,"members":[]}]}"#;
    let frame = parse_frame(line).unwrap();
    let mut caster = ClearCaster;
    let out = evaluate_frame(&mut caster, &frame);
    let s3 = &out.squads[0];
    assert_eq!(
        (s3.t3d_enemy_los_count, s3.t3d_max_exposed_arc_mean),
        (0.0, 0.0)
    );
    let json = frame_output_to_json(&out);
    assert_eq!(json["id"], "m1:200");
    assert_eq!(json["squads"].as_array().unwrap().len(), 1);
}
