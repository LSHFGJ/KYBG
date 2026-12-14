use crate::{abi::*, boundary::Api};

const EFFECTS_MASK: u32 =
    KYBG_EFFECT_CREASE | KYBG_EFFECT_SSAO | KYBG_EFFECT_BASEMAP | KYBG_THEME_MASK;
const THEME_NIBBLE_MASK: u32 = 0xF;
const OVERLAY_MASK: u32 = KYBG_OVERLAY_BLUE_ZONE
    | KYBG_OVERLAY_SAFE_ZONE
    | KYBG_OVERLAY_LOS_CLEAR
    | KYBG_OVERLAY_LOS_BLOCKED;
const LOS_MASK: u32 = KYBG_OVERLAY_LOS_CLEAR | KYBG_OVERLAY_LOS_BLOCKED;
#[cfg(any(windows, test))]
const ROLE_COUNT: u16 = 12;
#[cfg(any(windows, test))]
const ROLE_GROUND: u16 = 0;
#[cfg(any(windows, test))]
const ROLE_ROOF: u16 = 3;
#[cfg(any(windows, test))]
const ROLE_DSM: u16 = 9;
#[cfg(any(windows, test))]
const ROLE_OFFICIAL_MAP: u16 = 11;

#[cfg(any(windows, test))]
pub fn theme_id(effects: u32) -> usize {
    ((effects & KYBG_THEME_MASK) >> KYBG_THEME_SHIFT) as usize
}

pub fn valid_effects(effects: u32) -> bool {
    effects & !EFFECTS_MASK == 0
        && ((effects >> KYBG_THEME_SHIFT) & THEME_NIBBLE_MASK) <= KYBG_THEME_URBAN
}

#[cfg(any(windows, test))]
pub fn batch_visible(camera: &KybgCamera, role: u16, floor: i16) -> bool {
    if role >= ROLE_COUNT || camera.visible_roles & (1 << role) == 0 {
        return false;
    }
    if camera.visible_floor == KYBG_FLOOR_ANY {
        return true;
    }
    let level_ok = floor == KYBG_FLOOR_UNLEVELLED || floor <= camera.visible_floor;
    if camera.visible_floor >= 0 {
        return role != ROLE_ROOF && level_ok;
    }
    let surface = matches!(role, ROLE_GROUND | ROLE_ROOF | ROLE_DSM | ROLE_OFFICIAL_MAP);
    !surface && level_ok
}

fn valid_zone(zone: [f32; 4]) -> bool {
    zone.iter().all(|v| v.is_finite()) && zone[3] > 0.
}

fn valid_point(point: [f32; 3]) -> bool {
    point.iter().all(|v| v.is_finite())
}

pub fn normalize_overlay(overlay: KybgOverlay) -> Api<KybgOverlay> {
    if overlay.flags & !OVERLAY_MASK != 0
        || (overlay.flags & LOS_MASK) == LOS_MASK
        || overlay.trail_window_us < 0
    {
        return Err(KYBG_INVALID);
    }
    let has_blue = overlay.flags & KYBG_OVERLAY_BLUE_ZONE != 0;
    let has_safe = overlay.flags & KYBG_OVERLAY_SAFE_ZONE != 0;
    let has_los = overlay.flags & LOS_MASK != 0;
    if (has_blue && !valid_zone(overlay.blue_zone))
        || (has_safe && !valid_zone(overlay.safe_zone))
        || (has_los && (!valid_point(overlay.los_start) || !valid_point(overlay.los_end)))
    {
        return Err(KYBG_INVALID);
    }
    Ok(KybgOverlay {
        bytes: size_of::<KybgOverlay>() as u32,
        flags: overlay.flags,
        trail_window_us: overlay.trail_window_us,
        blue_zone: if has_blue { overlay.blue_zone } else { [0.; 4] },
        safe_zone: if has_safe { overlay.safe_zone } else { [0.; 4] },
        los_start: if has_los { overlay.los_start } else { [0.; 3] },
        los_end: if has_los { overlay.los_end } else { [0.; 3] },
    })
}
