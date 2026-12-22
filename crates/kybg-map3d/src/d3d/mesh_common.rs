use super::*;
use crate::state::theme_id;
use map3d_core::Point;
use std::ops::Range;

#[derive(Clone, Copy, Default)]
pub struct DrawEnv {
    pub sea: Option<f32>,
    pub basemap: Option<[f32; 4]>,
}

pub fn draw_constants(camera: &KybgCamera, origin: Point, env: DrawEnv) -> Uniform {
    let mut data = [0.; 52];
    data[..16].copy_from_slice(&camera.projection);
    data[16..28].copy_from_slice(&camera.rotation);
    for i in 0..3 {
        data[28 + i] = (f64::from(origin[i]) - camera.eye_world[i]) as f32;
    }
    data[31] = origin[1];
    let theme = theme_id(camera.effects);
    let biome = palette::biome(theme);
    let sea_on = biome.has_sea > 0.5 && env.sea.is_some() && camera.visible_floor >= 0;
    let basemap_on = camera.effects & KYBG_EFFECT_BASEMAP != 0 && env.basemap.is_some();
    data[36..39].copy_from_slice(&biome.low);
    data[39] = if sea_on { 1.0 } else { 0.0 };
    data[40..43].copy_from_slice(&biome.high);
    data[43] = theme as f32;
    data[44] = env.sea.unwrap_or(0.0);
    data[45] = origin[0];
    data[46] = origin[2];
    data[47] = if basemap_on { 1.0 } else { 0.0 };
    if basemap_on && let Some([west, north, east, south]) = env.basemap {
        let w = f64::from(east) - f64::from(west);
        let h = f64::from(south) - f64::from(north);
        if w > 0.0 && h > 0.0 {
            data[48] = ((f64::from(origin[0]) - f64::from(west)) / w) as f32;
            data[49] = ((f64::from(origin[2]) - f64::from(north)) / h) as f32;
            data[50] = (1.0 / w) as f32;
            data[51] = (1.0 / h) as f32;
        }
    }
    data
}

pub(super) fn set_material(data: &mut Uniform, biome: &palette::Biome, role: u16) {
    let rgb = if role == 0 {
        biome.slope
    } else {
        biome.roles[role as usize]
    };
    data[32..35].copy_from_slice(&rgb);
    data[35] = f32::from(role);
}

pub(super) fn draw_indexed(gpu: &Device, range: &Range<usize>) {
    if range.is_empty() {
        return;
    }
    unsafe {
        gpu.ctx
            .DrawIndexed(range.len() as u32 * 3, range.start as u32 * 3, 0);
    }
}
