use std::f32::consts::TAU;

use crate::{Point, SOLIDS};

use super::{
    CROUCH_EYE_M, MASK_INDOOR_CEILING, MASK_STAIR_BALCONY, ROLE_BALCONY, ROLE_GROUND, ROLE_ROCK,
    ROLE_STAIR, ROLE_WALL, ROLE_YARD, RayCaster, RayHit, RaySpec, STAND_EYE_M, add_y, role_bit,
};

const INDOOR_RAY_START_Y: f32 = 0.5;
const INDOOR_RAY_HEIGHT_M: f32 = 12.0;
const COVER_RAY_DIST_M: f32 = 4.0;
const COVER_SECTORS: usize = 16;
const ELEV_RING_SAMPLES: usize = 8;
const ELEV_RING_RADIUS_M: f32 = 30.0;
const ELEV_PROBE_TOP_M: f32 = 50.0;
const ELEV_PROBE_BOTTOM_M: f32 = 50.0;

#[derive(Debug, Default, Clone, Copy, PartialEq)]
pub struct CoverRoles {
    pub terrain: f32,
    pub rock: f32,
    pub wall: f32,
    pub yard: f32,
    pub other: f32,
}

impl CoverRoles {
    fn record(&mut self, role: u16) {
        match role {
            ROLE_GROUND => self.terrain += 1.0,
            ROLE_ROCK => self.rock += 1.0,
            ROLE_WALL => self.wall += 1.0,
            ROLE_YARD => self.yard += 1.0,
            _ => self.other += 1.0,
        }
    }

    fn normalize(self, total: f32) -> Self {
        Self {
            terrain: self.terrain / total,
            rock: self.rock / total,
            wall: self.wall / total,
            yard: self.yard / total,
            other: self.other / total,
        }
    }
}

#[derive(Debug, Default, Clone, Copy, PartialEq)]
pub struct MicroEnv {
    pub is_indoors: bool,
    pub cover_crouched_ratio: f32,
    pub cover_standing_ratio: f32,
    pub max_exposed_arc_deg: f32,
    pub cover_roles: CoverRoles,
    pub local_elevation_delta_m: f32,
    pub near_stair_or_balcony: bool,
}

struct CoverRing {
    crouched_ratio: f32,
    standing_ratio: f32,
    max_exposed_arc_deg: f32,
    roles: CoverRoles,
    hit_stair_or_balcony: bool,
}

pub fn probe_micro_env(caster: &mut (impl RayCaster + ?Sized), point: Point) -> MicroEnv {
    let is_indoors = probe_indoors(caster, point);
    let ring = probe_cover_ring(caster, point);
    let local_elevation_delta_m = probe_elevation_delta(caster, point);
    let near_stair_or_balcony =
        ring.hit_stair_or_balcony || probe_vertical_stair_or_balcony(caster, point);
    MicroEnv {
        is_indoors,
        cover_crouched_ratio: ring.crouched_ratio,
        cover_standing_ratio: ring.standing_ratio,
        max_exposed_arc_deg: ring.max_exposed_arc_deg,
        cover_roles: ring.roles,
        local_elevation_delta_m,
        near_stair_or_balcony,
    }
}

fn probe_indoors(caster: &mut (impl RayCaster + ?Sized), point: Point) -> bool {
    let from = add_y(point, INDOOR_RAY_START_Y);
    let to = add_y(from, INDOOR_RAY_HEIGHT_M);
    caster
        .cast(RaySpec::new(from, to, MASK_INDOOR_CEILING))
        .is_some()
}

fn probe_cover_ring(caster: &mut (impl RayCaster + ?Sized), point: Point) -> CoverRing {
    let mut crouched_hits = 0usize;
    let mut standing_hits = 0usize;
    let mut standing_covered = [false; COVER_SECTORS];
    let mut roles = CoverRoles::default();
    let mut hit_stair_or_balcony = false;

    for (i, covered) in standing_covered.iter_mut().enumerate() {
        let theta = i as f32 * (TAU / COVER_SECTORS as f32);
        let dir = [
            theta.cos() * COVER_RAY_DIST_M,
            theta.sin() * COVER_RAY_DIST_M,
        ];
        let crouch_hit = cast_horizontal(caster, add_y(point, CROUCH_EYE_M), dir);
        let stand_hit = cast_horizontal(caster, add_y(point, STAND_EYE_M), dir);
        if crouch_hit.is_some() {
            crouched_hits += 1;
        }
        if stand_hit.is_some() {
            standing_hits += 1;
            *covered = true;
        }
        if let Some(hit) = stand_hit.or(crouch_hit) {
            roles.record(hit.role);
        }
        hit_stair_or_balcony |= is_stair_or_balcony(crouch_hit) || is_stair_or_balcony(stand_hit);
    }

    let denom = COVER_SECTORS as f32;
    CoverRing {
        crouched_ratio: crouched_hits as f32 / denom,
        standing_ratio: standing_hits as f32 / denom,
        max_exposed_arc_deg: max_exposed_arc(&standing_covered),
        roles: roles.normalize(denom),
        hit_stair_or_balcony,
    }
}

fn cast_horizontal(
    caster: &mut (impl RayCaster + ?Sized),
    origin: Point,
    offset_xz: [f32; 2],
) -> Option<RayHit> {
    let to = [
        origin[0] + offset_xz[0],
        origin[1],
        origin[2] + offset_xz[1],
    ];
    caster.cast(RaySpec::new(origin, to, SOLIDS))
}

fn is_stair_or_balcony(hit: Option<RayHit>) -> bool {
    hit.is_some_and(|h| matches!(h.role, ROLE_STAIR | ROLE_BALCONY))
}

fn max_exposed_arc(covered: &[bool; COVER_SECTORS]) -> f32 {
    let mut run = 0usize;
    let mut best = 0usize;
    for i in 0..(COVER_SECTORS * 2) {
        if covered[i % COVER_SECTORS] {
            run = 0;
        } else {
            run = (run + 1).min(COVER_SECTORS);
            best = best.max(run);
        }
    }
    best as f32 * (360.0 / COVER_SECTORS as f32)
}

fn probe_elevation_delta(caster: &mut (impl RayCaster + ?Sized), point: Point) -> f32 {
    let mut sum = 0.0f32;
    let mut count = 0usize;
    let ground_mask = role_bit(ROLE_GROUND);
    for i in 0..ELEV_RING_SAMPLES {
        let theta = i as f32 * (TAU / ELEV_RING_SAMPLES as f32);
        let sx = point[0] + ELEV_RING_RADIUS_M * theta.cos();
        let sz = point[2] + ELEV_RING_RADIUS_M * theta.sin();
        let top_y = point[1] + ELEV_PROBE_TOP_M;
        let ray = RaySpec::new(
            [sx, top_y, sz],
            [sx, point[1] - ELEV_PROBE_BOTTOM_M, sz],
            ground_mask,
        );
        if let Some(hit) = caster.cast(ray) {
            sum += top_y - hit.distance_m;
            count += 1;
        }
    }
    if count == 0 {
        0.0
    } else {
        point[1] - (sum / count as f32)
    }
}

fn probe_vertical_stair_or_balcony(caster: &mut (impl RayCaster + ?Sized), point: Point) -> bool {
    let from = add_y(point, 1.0);
    let to = add_y(point, -2.0);
    caster
        .cast(RaySpec::new(from, to, MASK_STAIR_BALCONY))
        .is_some()
}
