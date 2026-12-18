use crate::Point;

use super::{RayCaster, STAND_EYE_M, cast_posture_ray};

const TEAMMATE_LOS_CONFIDENCE: f32 = 0.9;
const AUDIO_CUE_MAX_CONFIDENCE: f32 = 0.8;
const AUDIO_CUE_MAX_AGE_SEC: f32 = 10.0;

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct EnemySignal {
    pub position: Point,
    pub audible_cue: bool,
    pub cue_age_sec: f32,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ObservationContext<'a> {
    pub observer: Point,
    pub teammates: &'a [Point],
    pub enemies: &'a [EnemySignal],
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ObservationSource {
    None,
    SelfLos,
    TeammateLos,
    AudioCue,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct HonestEnemy {
    pub position: Option<Point>,
    pub known: bool,
    pub confidence: f32,
    pub source: ObservationSource,
}

pub fn honest_observation_mask(
    caster: &mut (impl RayCaster + ?Sized),
    ctx: &ObservationContext<'_>,
) -> Vec<HonestEnemy> {
    ctx.enemies
        .iter()
        .map(|&enemy| evaluate_enemy(caster, ctx, enemy))
        .collect()
}

fn evaluate_enemy(
    caster: &mut (impl RayCaster + ?Sized),
    ctx: &ObservationContext<'_>,
    enemy: EnemySignal,
) -> HonestEnemy {
    if cast_posture_ray(caster, [ctx.observer, enemy.position], STAND_EYE_M).is_none() {
        return HonestEnemy {
            position: Some(enemy.position),
            known: true,
            confidence: 1.0,
            source: ObservationSource::SelfLos,
        };
    }
    if ctx
        .teammates
        .iter()
        .any(|&mate| cast_posture_ray(caster, [mate, enemy.position], STAND_EYE_M).is_none())
    {
        return HonestEnemy {
            position: Some(enemy.position),
            known: true,
            confidence: TEAMMATE_LOS_CONFIDENCE,
            source: ObservationSource::TeammateLos,
        };
    }
    if let Some(confidence) = audio_cue_confidence(enemy) {
        return HonestEnemy {
            position: Some(enemy.position),
            known: true,
            confidence,
            source: ObservationSource::AudioCue,
        };
    }
    HonestEnemy {
        position: None,
        known: false,
        confidence: 0.0,
        source: ObservationSource::None,
    }
}

fn audio_cue_confidence(enemy: EnemySignal) -> Option<f32> {
    if !enemy.audible_cue || !enemy.cue_age_sec.is_finite() {
        return None;
    }
    if !(0.0..AUDIO_CUE_MAX_AGE_SEC).contains(&enemy.cue_age_sec) {
        return None;
    }
    let decay = 1.0 - (enemy.cue_age_sec / AUDIO_CUE_MAX_AGE_SEC);
    Some(AUDIO_CUE_MAX_CONFIDENCE * decay)
}
