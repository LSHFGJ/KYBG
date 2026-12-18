use map3d_core::{
    Point,
    tactics::{RayCaster, RouteSegment, probe_micro_env, probe_relation, probe_rotation_exposure},
};
use serde_json::{Value, json};

const CM_PER_METRE: f64 = 100.0;
const ELEV_CLAMP_M: f32 = 50.0;
const ENEMY_RADIUS_M: f32 = 350.0;
const ROTATION_MAX_STEP_M: f32 = 120.0;

#[derive(Debug, Clone, PartialEq)]
pub struct SquadInput {
    pub team_id: i64,
    pub members: Vec<Point>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct FrameInput {
    pub id: String,
    pub safe_zone: Option<[f32; 3]>,
    pub squads: Vec<SquadInput>,
}

#[derive(Debug, Default, Clone, PartialEq)]
pub struct SquadOutput {
    pub team_id: i64,
    pub t3d_indoors_ratio: f32,
    pub t3d_cover_standing_mean: f32,
    pub t3d_cover_crouched_mean: f32,
    pub t3d_max_exposed_arc_mean: f32,
    pub t3d_cover_terrain_ratio: f32,
    pub t3d_cover_wall_ratio: f32,
    pub t3d_cover_rock_ratio: f32,
    pub t3d_local_elev_delta_mean: f32,
    pub t3d_near_stair_balcony_ratio: f32,
    pub t3d_enemy_los_count: f32,
    pub t3d_enemy_arc_reachable_count: f32,
    pub t3d_rotation_exposure: f32,
}

impl SquadOutput {
    fn zero(team_id: i64) -> Self {
        Self {
            team_id,
            ..Self::default()
        }
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct FrameOutput {
    pub id: String,
    pub squads: Vec<SquadOutput>,
}

#[derive(Default)]
struct EnvSummary {
    indoors_ratio: f32,
    cover_standing_mean: f32,
    cover_crouched_mean: f32,
    max_exposed_arc_mean: f32,
    cover_terrain_ratio: f32,
    cover_wall_ratio: f32,
    cover_rock_ratio: f32,
    local_elev_delta_mean: f32,
    near_stair_balcony_ratio: f32,
}

pub fn pubg_cm_to_world(cm: [f64; 3]) -> Option<Point> {
    let [x_cm, y_cm, z_cm] = cm;
    if !x_cm.is_finite() || !y_cm.is_finite() || !z_cm.is_finite() {
        return None;
    }
    let world = [
        (x_cm / CM_PER_METRE) as f32,
        (z_cm / CM_PER_METRE) as f32,
        (y_cm / CM_PER_METRE) as f32,
    ];
    world.iter().all(|v| v.is_finite()).then_some(world)
}

pub fn parse_frame(line: &str) -> Result<FrameInput, String> {
    let value: Value = serde_json::from_str(line).map_err(|e| format!("invalid json: {e}"))?;
    let id = value
        .get("id")
        .and_then(Value::as_str)
        .ok_or_else(|| "missing string field: id".to_string())?
        .to_string();
    let safe_zone = parse_safe_zone(value.get("safe_zone"));
    let squads = match value.get("squads") {
        Some(Value::Array(items)) => items
            .iter()
            .map(parse_squad)
            .collect::<Result<Vec<_>, _>>()?,
        Some(_) => return Err("field squads must be an array".to_string()),
        None => Vec::new(),
    };
    Ok(FrameInput {
        id,
        safe_zone,
        squads,
    })
}

pub fn evaluate_frame(caster: &mut (impl RayCaster + ?Sized), frame: &FrameInput) -> FrameOutput {
    let squads = (0..frame.squads.len())
        .map(|idx| evaluate_squad(caster, frame, idx))
        .collect();
    FrameOutput {
        id: frame.id.clone(),
        squads,
    }
}

pub fn frame_output_to_json(output: &FrameOutput) -> Value {
    let squads: Vec<Value> = output.squads.iter().map(squad_output_to_json).collect();
    json!({
        "id": output.id,
        "squads": squads,
    })
}

pub fn build_rotation_route(centroid: Point, safe_zone: [f32; 3]) -> Option<RouteSegment> {
    let [sz_x, sz_z, radius] = safe_zone;
    if !radius.is_finite() || radius <= 0.0 {
        return None;
    }
    let dx = sz_x - centroid[0];
    let dz = sz_z - centroid[2];
    let dist = (dx * dx + dz * dz).sqrt();
    if !dist.is_finite() || dist <= radius {
        return None;
    }
    let step = (dist - radius).min(ROTATION_MAX_STEP_M);
    let target = [
        centroid[0] + (dx / dist) * step,
        centroid[1],
        centroid[2] + (dz / dist) * step,
    ];
    Some(RouteSegment::new(centroid, target))
}

fn parse_squad(value: &Value) -> Result<SquadInput, String> {
    let team_id = value
        .get("team_id")
        .and_then(Value::as_i64)
        .ok_or_else(|| "missing integer field: team_id".to_string())?;
    let members = value
        .get("members")
        .and_then(Value::as_array)
        .map(|items| items.iter().filter_map(parse_point_cm).collect())
        .unwrap_or_default();
    Ok(SquadInput { team_id, members })
}

fn parse_point_cm(value: &Value) -> Option<Point> {
    let arr = value.as_array()?;
    if arr.len() != 3 {
        return None;
    }
    let coords = [arr[0].as_f64()?, arr[1].as_f64()?, arr[2].as_f64()?];
    pubg_cm_to_world(coords)
}

fn parse_safe_zone(value: Option<&Value>) -> Option<[f32; 3]> {
    let arr = value?.as_array()?;
    if arr.len() != 3 {
        return None;
    }
    let [x_cm, y_cm, r_cm] = [arr[0].as_f64()?, arr[1].as_f64()?, arr[2].as_f64()?];
    if !x_cm.is_finite() || !y_cm.is_finite() || !r_cm.is_finite() || r_cm <= 0.0 {
        return None;
    }
    let sz = [
        (x_cm / CM_PER_METRE) as f32,
        (y_cm / CM_PER_METRE) as f32,
        (r_cm / CM_PER_METRE) as f32,
    ];
    (sz.iter().all(|v| v.is_finite()) && sz[2] > 0.0).then_some(sz)
}

fn evaluate_squad(
    caster: &mut (impl RayCaster + ?Sized),
    frame: &FrameInput,
    squad_idx: usize,
) -> SquadOutput {
    let squad = &frame.squads[squad_idx];
    if squad.members.is_empty() {
        return SquadOutput::zero(squad.team_id);
    }
    let env = aggregate_micro_env(caster, &squad.members);
    let centroid = mean_point(&squad.members);
    let enemies = collect_nearby_enemies(frame, squad_idx, centroid);
    let (los_count, arc_count) = probe_enemy_relations(caster, &squad.members, &enemies);
    let rotation = frame
        .safe_zone
        .and_then(|sz| build_rotation_route(centroid, sz))
        .map_or(0.0, |route| {
            let route_enemies =
                collect_nearby_enemies(frame, squad_idx, midpoint(route.from, route.to));
            probe_rotation_exposure(caster, route, &route_enemies)
        });
    SquadOutput {
        team_id: squad.team_id,
        t3d_indoors_ratio: finite_or_zero(env.indoors_ratio),
        t3d_cover_standing_mean: finite_or_zero(env.cover_standing_mean),
        t3d_cover_crouched_mean: finite_or_zero(env.cover_crouched_mean),
        t3d_max_exposed_arc_mean: finite_or_zero(env.max_exposed_arc_mean),
        t3d_cover_terrain_ratio: finite_or_zero(env.cover_terrain_ratio),
        t3d_cover_wall_ratio: finite_or_zero(env.cover_wall_ratio),
        t3d_cover_rock_ratio: finite_or_zero(env.cover_rock_ratio),
        t3d_local_elev_delta_mean: finite_or_zero(env.local_elev_delta_mean),
        t3d_near_stair_balcony_ratio: finite_or_zero(env.near_stair_balcony_ratio),
        t3d_enemy_los_count: finite_or_zero(los_count),
        t3d_enemy_arc_reachable_count: finite_or_zero(arc_count),
        t3d_rotation_exposure: finite_or_zero(rotation),
    }
}

fn aggregate_micro_env(caster: &mut (impl RayCaster + ?Sized), members: &[Point]) -> EnvSummary {
    let mut sum = EnvSummary::default();
    for &member in members {
        let env = probe_micro_env(caster, member);
        sum.indoors_ratio += f32::from(env.is_indoors);
        sum.cover_standing_mean += env.cover_standing_ratio;
        sum.cover_crouched_mean += env.cover_crouched_ratio;
        sum.max_exposed_arc_mean += env.max_exposed_arc_deg;
        sum.cover_terrain_ratio += env.cover_roles.terrain;
        sum.cover_wall_ratio += env.cover_roles.wall;
        sum.cover_rock_ratio += env.cover_roles.rock;
        sum.local_elev_delta_mean += env
            .local_elevation_delta_m
            .clamp(-ELEV_CLAMP_M, ELEV_CLAMP_M);
        sum.near_stair_balcony_ratio += f32::from(env.near_stair_or_balcony);
    }
    let denom = members.len() as f32;
    EnvSummary {
        indoors_ratio: sum.indoors_ratio / denom,
        cover_standing_mean: sum.cover_standing_mean / denom,
        cover_crouched_mean: sum.cover_crouched_mean / denom,
        max_exposed_arc_mean: sum.max_exposed_arc_mean / denom,
        cover_terrain_ratio: sum.cover_terrain_ratio / denom,
        cover_wall_ratio: sum.cover_wall_ratio / denom,
        cover_rock_ratio: sum.cover_rock_ratio / denom,
        local_elev_delta_mean: sum.local_elev_delta_mean / denom,
        near_stair_balcony_ratio: sum.near_stair_balcony_ratio / denom,
    }
}

fn collect_nearby_enemies(frame: &FrameInput, squad_idx: usize, center: Point) -> Vec<Point> {
    let own_team = frame.squads[squad_idx].team_id;
    let radius_sq = ENEMY_RADIUS_M * ENEMY_RADIUS_M;
    let mut out = Vec::new();
    for (idx, other) in frame.squads.iter().enumerate() {
        if idx == squad_idx || other.team_id == own_team {
            continue;
        }
        for &pt in &other.members {
            if dist_sq(center, pt) <= radius_sq {
                out.push(pt);
            }
        }
    }
    out
}

fn probe_enemy_relations(
    caster: &mut (impl RayCaster + ?Sized),
    members: &[Point],
    enemies: &[Point],
) -> (f32, f32) {
    let mut los_count = 0.0f32;
    let mut arc_count = 0.0f32;
    for &enemy in enemies {
        let nearest = nearest_member(members, enemy);
        let rel = probe_relation(caster, nearest, enemy);
        if rel.los_standing {
            los_count += 1.0;
        }
        if rel.arc_reachable {
            arc_count += 1.0;
        }
    }
    (los_count, arc_count)
}

fn nearest_member(members: &[Point], target: Point) -> Point {
    let mut best = members[0];
    let mut best_sq = dist_sq(best, target);
    for &pt in &members[1..] {
        let d_sq = dist_sq(pt, target);
        if d_sq < best_sq {
            best = pt;
            best_sq = d_sq;
        }
    }
    best
}

fn mean_point(points: &[Point]) -> Point {
    let mut sum = [0.0f32; 3];
    for p in points {
        sum[0] += p[0];
        sum[1] += p[1];
        sum[2] += p[2];
    }
    let n = points.len() as f32;
    [sum[0] / n, sum[1] / n, sum[2] / n]
}

fn midpoint(a: Point, b: Point) -> Point {
    [
        (a[0] + b[0]) * 0.5,
        (a[1] + b[1]) * 0.5,
        (a[2] + b[2]) * 0.5,
    ]
}

fn dist_sq(a: Point, b: Point) -> f32 {
    let dx = b[0] - a[0];
    let dy = b[1] - a[1];
    let dz = b[2] - a[2];
    dx * dx + dy * dy + dz * dz
}

fn finite_or_zero(v: f32) -> f32 {
    if v.is_finite() { v } else { 0.0 }
}

fn squad_output_to_json(s: &SquadOutput) -> Value {
    json!({
        "team_id": s.team_id,
        "t3d_indoors_ratio": s.t3d_indoors_ratio,
        "t3d_cover_standing_mean": s.t3d_cover_standing_mean,
        "t3d_cover_crouched_mean": s.t3d_cover_crouched_mean,
        "t3d_max_exposed_arc_mean": s.t3d_max_exposed_arc_mean,
        "t3d_cover_terrain_ratio": s.t3d_cover_terrain_ratio,
        "t3d_cover_wall_ratio": s.t3d_cover_wall_ratio,
        "t3d_cover_rock_ratio": s.t3d_cover_rock_ratio,
        "t3d_local_elev_delta_mean": s.t3d_local_elev_delta_mean,
        "t3d_near_stair_balcony_ratio": s.t3d_near_stair_balcony_ratio,
        "t3d_enemy_los_count": s.t3d_enemy_los_count,
        "t3d_enemy_arc_reachable_count": s.t3d_enemy_arc_reachable_count,
        "t3d_rotation_exposure": s.t3d_rotation_exposure,
    })
}
