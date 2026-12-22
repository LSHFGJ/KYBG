use crate::{
    abi::*,
    boundary::{Api, status},
};
use map3d_core::{SceneCacheKey, TrackBuffer, WorldSnapshot};

#[cfg(any(windows, test))]
mod overview;
#[cfg(test)]
mod tests;
#[cfg(test)]
mod tests_pipeline;
mod validate;

#[cfg(windows)]
pub use overview::{OverviewSpan, overview_runs, overview_spans};
#[cfg(any(windows, test))]
pub use validate::{batch_visible, theme_id};
use validate::{normalize_overlay, valid_effects};

pub const SCENE: u32 = 1;
pub const TRACK: u32 = 2;
const IN_FLIGHT: u32 = 4;
pub const STREAMING: u32 = 8;

const _: () = assert!(STREAMING == KYBG_FRAME_STREAMING);

pub struct Frame<'a> {
    pub state: &'a State,
    pub world: Option<&'a WorldSnapshot>,
    pub flags: u32,
}

pub trait Renderer {
    fn ready(&self) -> Api<bool>;
    fn max_in_flight(&self) -> usize {
        1
    }
    fn poll_completed(&mut self) -> Api<usize> {
        Ok(usize::from(self.ready()?))
    }
    fn has_pending_work(&self) -> bool {
        false
    }
    fn draw(&mut self, frame: &Frame<'_>) -> Api<u64>;
    fn shared(&self) -> KybgShared {
        KybgShared {
            bytes: size_of::<KybgShared>() as u32,
            abi: 1,
            ..Default::default()
        }
    }
}

pub struct State {
    pub camera: Option<KybgCamera>,
    pub inv_projection: [f32; 16],
    pub overlay: KybgOverlay,
    pub tracks: TrackBuffer,
    pub size: [u32; 2],
    pub map_revision: u64,
    pub track_epoch: u64,
    cached: Option<SceneCacheKey>,
    track_dirty: bool,
    overlay_dirty: bool,
    in_flight: usize,
    completed: u64,
    bytes: u64,
}

fn key(camera: &KybgCamera, size: [u32; 2], world: Option<&WorldSnapshot>) -> SceneCacheKey {
    SceneCacheKey {
        eye: camera.eye_world.map(f64::to_bits),
        rotation: camera.rotation.map(f32::to_bits),
        projection: camera.projection.map(f32::to_bits),
        generation: camera.generation,
        residents: world.iter().flat_map(|w| w.revisions()).collect(),
        viewport: size,
        floor: camera.visible_floor,
        roles: camera.visible_roles,
        effects: camera.effects,
    }
}

fn matches_camera(old: &SceneCacheKey, camera: &KybgCamera, size: [u32; 2]) -> bool {
    old.generation == camera.generation
        && old.viewport == size
        && old.floor == camera.visible_floor
        && old.roles == camera.visible_roles
        && old.effects == camera.effects
        && old.eye == camera.eye_world.map(f64::to_bits)
        && old.rotation == camera.rotation.map(f32::to_bits)
        && old.projection == camera.projection.map(f32::to_bits)
}

impl State {
    pub fn new(size: [u32; 2]) -> Self {
        Self {
            camera: None,
            inv_projection: [0.; 16],
            overlay: KybgOverlay {
                bytes: size_of::<KybgOverlay>() as u32,
                ..Default::default()
            },
            tracks: TrackBuffer::default(),
            size,
            cached: None,
            track_dirty: false,
            overlay_dirty: false,
            in_flight: 0,
            completed: 0,
            bytes: 0,
            map_revision: 0,
            track_epoch: 0,
        }
    }

    pub fn rebind(&mut self) {
        self.cached = None;
        self.map_revision += 1;
    }

    pub fn set_camera(&mut self, camera: KybgCamera) -> Api<()> {
        if camera.reserved != 0
            || !valid_effects(camera.effects)
            || !camera.eye_world.iter().all(|x| (*x as f32).is_finite())
            || !camera
                .rotation
                .iter()
                .chain(camera.projection.iter())
                .all(|x| x.is_finite())
        {
            return Err(KYBG_INVALID);
        }
        self.inv_projection = inverse(camera.projection)?;
        self.camera = Some(camera);
        Ok(())
    }

    pub fn set_overlay(&mut self, overlay: KybgOverlay) -> Api<()> {
        let normalized = normalize_overlay(overlay)?;
        if self.overlay != normalized {
            self.overlay = normalized;
            self.overlay_dirty = true;
        }
        Ok(())
    }

    pub fn append(&mut self, batch: &[KybgTrackPoint]) -> Api<()> {
        self.track_dirty |= self.tracks.append(batch).map_err(status)?;
        Ok(())
    }

    pub fn seek(&mut self, time: i64) {
        self.track_dirty |= self.tracks.seek_window(time, self.overlay.trail_window_us);
    }

    pub fn clear_tracks(&mut self) {
        self.tracks = TrackBuffer::default();
        self.track_dirty = true;
        self.track_epoch += 1;
    }

    fn flags(&self, camera: &KybgCamera, world: Option<&WorldSnapshot>) -> u32 {
        let Some(old) = &self.cached else {
            return SCENE | TRACK;
        };
        if !matches_camera(old, camera, self.size) {
            return SCENE | TRACK;
        }
        let residents = world.iter().flat_map(|w| w.revisions());
        if old.residents.iter().copied().ne(residents) {
            return SCENE | TRACK;
        }
        if self.track_dirty || self.overlay_dirty {
            TRACK
        } else {
            0
        }
    }

    fn submit(&mut self, world: Option<&WorldSnapshot>, gpu: &mut dyn Renderer) -> Api<(i32, u32)> {
        if self.in_flight > 0 {
            let done = gpu.poll_completed()?.min(self.in_flight);
            self.in_flight -= done;
            self.completed += done as u64;
        }
        let Some(camera) = self.camera else {
            return Ok((KYBG_PENDING, 0));
        };
        let frame = Frame {
            state: self,
            world,
            flags: self.flags(&camera, world),
        };
        if self.in_flight >= gpu.max_in_flight() {
            return Ok((KYBG_PENDING, frame.flags | IN_FLIGHT));
        }
        if self.size.contains(&0) || frame.flags == 0 {
            return Ok((KYBG_IDLE, frame.flags));
        }
        let bytes = match gpu.draw(&frame) {
            Ok(bytes) => bytes,
            Err(KYBG_PENDING) => return Ok((KYBG_PENDING, frame.flags)),
            Err(code) => {
                self.cached = None;
                return Err(code);
            }
        };
        let flags = frame.flags;
        let streaming = gpu.has_pending_work();
        if flags & SCENE != 0 {
            self.cached = (!streaming).then(|| key(&camera, frame.state.size, frame.world));
        }
        self.bytes = bytes;
        self.track_dirty = false;
        self.overlay_dirty = false;
        self.in_flight += 1;
        let extra = if streaming { STREAMING } else { 0 };
        Ok((KYBG_OK, flags | IN_FLIGHT | extra))
    }

    pub fn present(
        &mut self,
        world: Option<&WorldSnapshot>,
        gpu: &mut dyn Renderer,
    ) -> Api<(i32, KybgFrameStatus)> {
        let (code, flags) = self.submit(world, gpu)?;
        let out = KybgFrameStatus {
            bytes: size_of::<KybgFrameStatus>() as u32,
            flags,
            resident_bytes: self.bytes,
            reserved_bytes: 0,
            completed_submission: self.completed,
            generation: self.camera.map_or(0, |c| c.generation),
        };
        Ok((code, out))
    }
}

pub fn inverse(matrix: [f32; 16]) -> Api<[f32; 16]> {
    let mut rows = [[0f64; 8]; 4];
    for (r, row) in rows.iter_mut().enumerate() {
        for col in 0..4 {
            row[col] = f64::from(matrix[col * 4 + r]);
        }
        row[4 + r] = 1.;
    }
    for i in 0..4 {
        let pivot = (i..4)
            .max_by(|&a, &b| rows[a][i].abs().total_cmp(&rows[b][i].abs()))
            .unwrap();
        rows.swap(pivot, i);
        let divisor = rows[i][i];
        if divisor == 0. {
            return Err(KYBG_INVALID);
        }
        let basis = rows[i].map(|x| x / divisor);
        rows[i] = basis;
        for (r, row) in rows.iter_mut().enumerate() {
            if r != i {
                let scale = row[i];
                *row = std::array::from_fn(|j| row[j] - scale * basis[j]);
            }
        }
    }
    let result = std::array::from_fn(|i| rows[i % 4][4 + i / 4] as f32);
    result
        .iter()
        .all(|x| x.is_finite())
        .then_some(result)
        .ok_or(KYBG_INVALID)
}
