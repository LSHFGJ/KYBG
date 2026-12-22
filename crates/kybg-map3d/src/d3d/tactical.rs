use super::{
    overlay::{Pair, Stream, pair, resize},
    *,
};
use std::f32::consts::TAU;

const BLUE_RING_HEIGHTS: [f32; 3] = [-10., 2., 22.];
const SAFE_RING_HEIGHTS: [f32; 2] = [1.5, 8.];
const RING_SEGS: usize = 96;
const BLUE_RIB_COUNT: usize = 24;
const BLUE_RIB_BOTTOM: f32 = -25.;
const BLUE_RIB_TOP: f32 = 42.;
const KIND_BLUE_ZONE: f32 = 3.;
const KIND_SAFE_ZONE: f32 = 4.;
const KIND_LOS_CLEAR: f32 = 5.;
const KIND_LOS_BLOCKED: f32 = 6.;
const LOS_MASK: u32 = KYBG_OVERLAY_LOS_CLEAR | KYBG_OVERLAY_LOS_BLOCKED;

#[derive(PartialEq)]
pub struct TacticalKey {
    flags: u32,
    blue_zone: [f32; 4],
    safe_zone: [f32; 4],
    los_start: [f32; 3],
    los_end: [f32; 3],
}

impl TacticalKey {
    pub fn of(o: &KybgOverlay) -> Self {
        Self {
            flags: o.flags,
            blue_zone: o.blue_zone,
            safe_zone: o.safe_zone,
            los_start: o.los_start,
            los_end: o.los_end,
        }
    }
}

pub fn pair_count(overlay: &KybgOverlay) -> usize {
    let mut count = 0;
    if overlay.flags & KYBG_OVERLAY_BLUE_ZONE != 0 {
        count += BLUE_RING_HEIGHTS.len() * RING_SEGS + BLUE_RIB_COUNT;
    }
    if overlay.flags & KYBG_OVERLAY_SAFE_ZONE != 0 {
        count += SAFE_RING_HEIGHTS.len() * RING_SEGS;
    }
    if overlay.flags & LOS_MASK != 0 {
        count += 1;
    }
    count
}

fn push_ring(out: &mut Vec<Pair>, zone: [f32; 4], style: (f32, f32)) {
    let [cx, cy, cz, radius] = zone;
    let (y_offset, kind) = style;
    let y = cy + y_offset;
    for i in 0..RING_SEGS {
        let a0 = (i as f32) * TAU / (RING_SEGS as f32);
        let a1 = ((i + 1) as f32) * TAU / (RING_SEGS as f32);
        let p0 = [cx + radius * a0.cos(), y, cz + radius * a0.sin()];
        let p1 = [cx + radius * a1.cos(), y, cz + radius * a1.sin()];
        out.push(pair([p0, p1], kind));
    }
}

fn push_ribs(out: &mut Vec<Pair>, zone: [f32; 4]) {
    let [cx, cy, cz, radius] = zone;
    for i in 0..BLUE_RIB_COUNT {
        let angle = (i as f32) * TAU / (BLUE_RIB_COUNT as f32);
        let x = cx + radius * angle.cos();
        let z = cz + radius * angle.sin();
        out.push(pair(
            [[x, cy + BLUE_RIB_BOTTOM, z], [x, cy + BLUE_RIB_TOP, z]],
            KIND_BLUE_ZONE,
        ));
    }
}

fn build(overlay: &KybgOverlay) -> (Vec<Pair>, Option<usize>) {
    let mut out = Vec::with_capacity(pair_count(overlay));
    if overlay.flags & KYBG_OVERLAY_BLUE_ZONE != 0 {
        for y in BLUE_RING_HEIGHTS {
            push_ring(&mut out, overlay.blue_zone, (y, KIND_BLUE_ZONE));
        }
        push_ribs(&mut out, overlay.blue_zone);
    }
    if overlay.flags & KYBG_OVERLAY_SAFE_ZONE != 0 {
        for y in SAFE_RING_HEIGHTS {
            push_ring(&mut out, overlay.safe_zone, (y, KIND_SAFE_ZONE));
        }
    }
    let los_pair = if overlay.flags & LOS_MASK != 0 {
        let kind = if overlay.flags & KYBG_OVERLAY_LOS_BLOCKED != 0 {
            KIND_LOS_BLOCKED
        } else {
            KIND_LOS_CLEAR
        };
        let index = out.len();
        out.push(pair([overlay.los_start, overlay.los_end], kind));
        Some(index)
    } else {
        None
    };
    (out, los_pair)
}

#[derive(Default)]
pub struct Tactical {
    pub stream: Option<Stream>,
    last_key: Option<TacticalKey>,
    pub count: usize,
    pub los_pair: Option<usize>,
}

impl Tactical {
    pub fn update(&mut self, gpu: &Device, overlay: &KybgOverlay) -> Win<()> {
        let key = TacticalKey::of(overlay);
        if self.last_key.as_ref() == Some(&key) {
            return Ok(());
        }
        let (pairs, los_pair) = build(overlay);
        resize(gpu, &mut self.stream, pairs.len())?;
        if let Some(stream) = &self.stream {
            stream.write(gpu, (0, &pairs));
        }
        self.last_key = Some(key);
        self.count = pairs.len();
        self.los_pair = los_pair;
        Ok(())
    }
}
