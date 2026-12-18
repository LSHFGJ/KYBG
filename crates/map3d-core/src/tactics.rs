mod env;
mod observation;
mod relation;

use crate::{Point, Query, SOLIDS, World, WorldRay, WorldResult};

pub use env::{CoverRoles, MicroEnv, probe_micro_env};
pub use observation::{
    EnemySignal, HonestEnemy, ObservationContext, ObservationSource, honest_observation_mask,
};
pub use relation::{
    Relation3D, RouteSegment, is_wallbang_anomaly, probe_relation, probe_rotation_exposure,
};

pub const ROLE_GROUND: u16 = 0;
pub const ROLE_WALL: u16 = 1;
pub const ROLE_SLAB: u16 = 2;
pub const ROLE_ROOF: u16 = 3;
pub const ROLE_STAIR: u16 = 4;
pub const ROLE_BALCONY: u16 = 5;
pub const ROLE_YARD: u16 = 6;
pub const ROLE_ROCK: u16 = 7;
pub const ROLE_DECK: u16 = 8;

pub const STAND_EYE_M: f32 = 1.5;
pub const CROUCH_EYE_M: f32 = 0.9;

const WORLD_EYE_OFFSET_M: f32 = 1.4;
const MAX_TILE_LOAD_RETRIES: usize = 16;

pub const fn role_bit(role: u16) -> u16 {
    1u16 << role
}

pub const MASK_INDOOR_CEILING: u16 = role_bit(ROLE_ROOF) | role_bit(ROLE_SLAB);
pub const MASK_STAIR_BALCONY: u16 = role_bit(ROLE_STAIR) | role_bit(ROLE_BALCONY);
pub const MASK_WALLBANG_SOLID: u16 =
    role_bit(ROLE_WALL) | role_bit(ROLE_ROCK) | role_bit(ROLE_GROUND) | role_bit(ROLE_SLAB);

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RaySpec {
    pub from: Point,
    pub to: Point,
    pub roles: u16,
}

impl RaySpec {
    pub const fn new(from: Point, to: Point, roles: u16) -> Self {
        Self { from, to, roles }
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct RayHit {
    pub distance_m: f32,
    pub role: u16,
}

pub trait RayCaster {
    fn cast(&mut self, ray: RaySpec) -> Option<RayHit>;
}

impl<T: RayCaster + ?Sized> RayCaster for &mut T {
    fn cast(&mut self, ray: RaySpec) -> Option<RayHit> {
        (**self).cast(ray)
    }
}

impl RayCaster for World {
    fn cast(&mut self, ray: RaySpec) -> Option<RayHit> {
        let req = WorldRay {
            from: add_y(ray.from, -WORLD_EYE_OFFSET_M),
            to: add_y(ray.to, -WORLD_EYE_OFFSET_M),
            query: Query {
                roles: ray.roles,
                floor: None,
            },
        };
        for _ in 0..MAX_TILE_LOAD_RETRIES {
            match self.query_ray_world(req) {
                WorldResult::Blocked(_, hit) => {
                    return Some(RayHit {
                        distance_m: hit.metres,
                        role: hit.role,
                    });
                }
                WorldResult::Missing(cell) => {
                    if self.load_tile(cell).is_err() {
                        return None;
                    }
                }
                WorldResult::Clear | WorldResult::Invalid => return None,
            }
        }
        None
    }
}

pub(crate) fn add_y(point: Point, dy: f32) -> Point {
    [point[0], point[1] + dy, point[2]]
}

pub(crate) fn distance(a: Point, b: Point) -> f32 {
    let dx = b[0] - a[0];
    let dy = b[1] - a[1];
    let dz = b[2] - a[2];
    (dx * dx + dy * dy + dz * dz).sqrt()
}

pub(crate) fn lerp_point(a: Point, b: Point, t: f32) -> Point {
    [
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    ]
}

pub(crate) fn cast_posture_ray(
    caster: &mut (impl RayCaster + ?Sized),
    endpoints: [Point; 2],
    eye_m: f32,
) -> Option<RayHit> {
    let ray = RaySpec::new(
        add_y(endpoints[0], eye_m),
        add_y(endpoints[1], eye_m),
        SOLIDS,
    );
    caster.cast(ray)
}
