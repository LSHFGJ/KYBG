use crate::{Point, SOLIDS};

use super::{
    CROUCH_EYE_M, MASK_WALLBANG_SOLID, RayCaster, RaySpec, STAND_EYE_M, add_y, cast_posture_ray,
    distance, lerp_point,
};

const ARC_MAX_RANGE_M: f32 = 65.0;
const ARC_SEGMENTS: usize = 5;
const ARC_START_Y: f32 = 1.5;
const ARC_END_Y: f32 = 0.5;
const ARC_APEX_RATIO: f32 = 0.25;
const ARC_APEX_MIN_M: f32 = 3.0;
const ARC_APEX_MAX_M: f32 = 15.0;
const ROTATION_SAMPLES: usize = 8;
const WALLBANG_EDGE_TOLERANCE_M: f32 = 0.8;

#[derive(Debug, Default, Clone, Copy, PartialEq)]
pub struct Relation3D {
    pub distance_m: f32,
    pub height_diff_m: f32,
    pub vertical_angle_deg: f32,
    pub los_standing: bool,
    pub los_crouched: bool,
    pub blocker_role: Option<u16>,
    pub blocker_dist_m: Option<f32>,
    pub arc_reachable: bool,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RouteSegment {
    pub from: Point,
    pub to: Point,
}

impl RouteSegment {
    pub const fn new(from: Point, to: Point) -> Self {
        Self { from, to }
    }
}

pub fn probe_relation(
    caster: &mut (impl RayCaster + ?Sized),
    from: Point,
    to: Point,
) -> Relation3D {
    let dx = to[0] - from[0];
    let dy = to[1] - from[1];
    let dz = to[2] - from[2];
    let horiz_dist = (dx * dx + dz * dz).sqrt();
    let distance_m = (dx * dx + dy * dy + dz * dz).sqrt();
    let vertical_angle_deg = if distance_m > 0.0 {
        dy.atan2(horiz_dist).to_degrees()
    } else {
        0.0
    };

    let stand_hit = cast_posture_ray(caster, [from, to], STAND_EYE_M);
    let crouch_hit = cast_posture_ray(caster, [from, to], CROUCH_EYE_M);
    let blocker = stand_hit.or(crouch_hit);
    let arc_reachable = probe_arc_reachable(caster, [from, to], distance_m);

    Relation3D {
        distance_m,
        height_diff_m: dy,
        vertical_angle_deg,
        los_standing: stand_hit.is_none(),
        los_crouched: crouch_hit.is_none(),
        blocker_role: blocker.map(|h| h.role),
        blocker_dist_m: blocker.map(|h| h.distance_m),
        arc_reachable,
    }
}

fn probe_arc_reachable(
    caster: &mut (impl RayCaster + ?Sized),
    endpoints: [Point; 2],
    distance_m: f32,
) -> bool {
    if !distance_m.is_finite() || distance_m > ARC_MAX_RANGE_M {
        return false;
    }
    if distance_m <= 0.1 {
        return true;
    }
    let start = add_y(endpoints[0], ARC_START_Y);
    let end = add_y(endpoints[1], ARC_END_Y);
    let apex_m = (distance_m * ARC_APEX_RATIO).clamp(ARC_APEX_MIN_M, ARC_APEX_MAX_M);
    let mut prev = start;
    for step in 1..=ARC_SEGMENTS {
        let t = step as f32 / ARC_SEGMENTS as f32;
        let lift = 4.0 * apex_m * t * (1.0 - t);
        let next = add_y(lerp_point(start, end, t), lift);
        if caster.cast(RaySpec::new(prev, next, SOLIDS)).is_some() {
            return false;
        }
        prev = next;
    }
    true
}

pub fn probe_rotation_exposure(
    caster: &mut (impl RayCaster + ?Sized),
    route: RouteSegment,
    known_enemies: &[Point],
) -> f32 {
    if known_enemies.is_empty() {
        return 0.0;
    }
    let mut exposed = 0usize;
    for i in 0..ROTATION_SAMPLES {
        let t = (i as f32 + 0.5) / ROTATION_SAMPLES as f32;
        let sample = lerp_point(route.from, route.to, t);
        let visible = known_enemies
            .iter()
            .any(|&enemy| cast_posture_ray(caster, [enemy, sample], STAND_EYE_M).is_none());
        if visible {
            exposed += 1;
        }
    }
    exposed as f32 / ROTATION_SAMPLES as f32
}

pub fn is_wallbang_anomaly(
    caster: &mut (impl RayCaster + ?Sized),
    attacker: Point,
    victim: Point,
) -> bool {
    let dist = distance(attacker, victim);
    if !dist.is_finite() || dist <= 2.0 * WALLBANG_EDGE_TOLERANCE_M {
        return false;
    }
    let endpoints = [attacker, victim];
    blocked_interior(caster, endpoints, STAND_EYE_M)
        && blocked_interior(caster, endpoints, CROUCH_EYE_M)
}

fn blocked_interior(
    caster: &mut (impl RayCaster + ?Sized),
    endpoints: [Point; 2],
    eye_m: f32,
) -> bool {
    let from = add_y(endpoints[0], eye_m);
    let to = add_y(endpoints[1], eye_m);
    let dist = distance(from, to);
    let Some(hit) = caster.cast(RaySpec::new(from, to, MASK_WALLBANG_SOLID)) else {
        return false;
    };
    hit.distance_m > WALLBANG_EDGE_TOLERANCE_M
        && (dist - hit.distance_m) > WALLBANG_EDGE_TOLERANCE_M
}
