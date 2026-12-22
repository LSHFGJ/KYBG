use crate::{Cell, Error, Point, Result};
use std::collections::BTreeMap;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct SceneCacheKey {
    pub eye: [u64; 3],
    pub rotation: [u32; 12],
    pub projection: [u32; 16],
    pub generation: u64,
    pub residents: Vec<(Cell, u64)>,
    pub viewport: [u32; 2],
    pub floor: i16,
    pub roles: u16,
    pub effects: u32,
}

const GAP_US: u64 = 15_000_000;
const SAMPLE: u32 = 1;
const INTERPOLATED: u32 = 2;
const BREAK: u32 = 4;
const LOW_FLAG_MASK: u32 = SAMPLE | INTERPOLATED | BREAK;
const TEAM_SHIFT: u32 = 3;
const TEAM_BITS: u32 = 3;
const TEAM_MAX: u32 = 2;
const FLAG_MASK: u32 = LOW_FLAG_MASK | (TEAM_BITS << TEAM_SHIFT);

#[repr(C)]
#[derive(Debug, Default, Clone, Copy, PartialEq)]
pub struct TrackPoint {
    pub anonymous_id: u64,
    pub match_us: i64,
    pub world: Point,
    pub flags: u32,
}

impl TrackPoint {
    fn connects(&self, previous: Self) -> bool {
        self.flags & BREAK == 0 && self.match_us.abs_diff(previous.match_us) <= GAP_US
    }

    fn kind(self) -> u8 {
        ((self.flags >> TEAM_SHIFT) & TEAM_BITS) as u8
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Marker {
    pub id: u64,
    pub start: Point,
    pub position: Point,
    pub kind: u8,
}

impl Marker {
    fn at(samples: &[TrackPoint], time: i64) -> Option<Self> {
        let n = samples.partition_point(|s| s.match_us <= time);
        let a = *samples.get(n.checked_sub(1)?)?;
        let mut position = a.world;
        if a.match_us != time
            && let Some(b) = samples.get(n)
        {
            if !b.connects(a) {
                return None;
            }
            let ratio = (time - a.match_us) as f64 / (b.match_us - a.match_us) as f64;
            position = std::array::from_fn(|i| {
                (f64::from(a.world[i]) * (1. - ratio) + f64::from(b.world[i]) * ratio) as f32
            });
        } else if time.abs_diff(a.match_us) > GAP_US {
            return None;
        }
        Some(Self {
            id: a.anonymous_id,
            start: a.world,
            position,
            kind: a.kind(),
        })
    }
}

pub struct Edge {
    end: i64,
    pub points: [Point; 2],
    pub kind: u8,
}

#[derive(Default)]
pub struct TrackBuffer {
    samples: BTreeMap<u64, Vec<TrackPoint>>,
    history: Vec<Edge>,
    visible: usize,
    markers: Vec<Marker>,
    time: i64,
    revision: u64,
    markers_revision: u64,
}

impl TrackBuffer {
    fn validate(&self, samples: &[TrackPoint]) -> Result<()> {
        let mut last = BTreeMap::new();
        for sample in samples {
            let id = sample.anonymous_id;
            let prev = last
                .insert(id, sample.match_us)
                .or_else(|| self.samples.get(&id)?.last().map(|s| s.match_us));
            if prev.is_some_and(|t| t >= sample.match_us)
                || !sample.world.iter().all(|v| v.is_finite())
                || sample.flags & !FLAG_MASK != 0
                || u32::from(sample.kind()) > TEAM_MAX
            {
                return Err(Error::Invalid);
            }
        }
        Ok(())
    }

    // Each player's stream is chronological. Different players may arrive in any order.
    pub fn append(&mut self, samples: &[TrackPoint]) -> Result<bool> {
        self.validate(samples)?;
        let old_len = self.history.len();
        for &sample in samples {
            let track = self.samples.entry(sample.anonymous_id).or_default();
            if let Some(&prev) = track.last()
                && sample.connects(prev)
            {
                self.history.push(Edge {
                    end: sample.match_us,
                    points: [prev.world, sample.world],
                    kind: sample.kind(),
                });
            }
            track.push(sample);
        }
        self.history[old_len..].sort_by_key(|e| e.end);
        if old_len > 0
            && self
                .history
                .get(old_len)
                .is_some_and(|e| e.end < self.history[old_len - 1].end)
        {
            self.history.sort_by_key(|e| e.end);
            self.revision += 1;
        }
        Ok(self.refresh())
    }

    pub fn seek(&mut self, time: i64) -> bool {
        if self.time == time {
            return false;
        }
        self.time = time;
        self.refresh()
    }

    pub fn seek_window(&mut self, time: i64, window_us: i64) -> bool {
        let before = self.window_bounds(window_us);
        let changed = self.seek(time);
        let after = self.window_bounds(window_us);
        changed || before != after
    }

    fn window_bounds(&self, window_us: i64) -> (usize, usize) {
        let (start, slice) = self.edges_window(window_us);
        (start, slice.len())
    }

    fn refresh(&mut self) -> bool {
        let visible = self.history.partition_point(|e| e.end <= self.time);
        let markers: Vec<_> = self
            .samples
            .values()
            .filter_map(|track| Marker::at(track, self.time))
            .collect();
        let markers_changed = self.markers != markers;
        if markers_changed {
            self.markers_revision += 1;
        }
        let changed = visible != self.visible || markers_changed;
        self.visible = visible;
        self.markers = markers;
        changed
    }

    pub fn edges(&self) -> &[Edge] {
        &self.history[..self.visible]
    }

    pub fn edges_window(&self, window_us: i64) -> (usize, &[Edge]) {
        if window_us <= 0 {
            return (0, self.edges());
        }
        let cutoff = self.time.saturating_sub(window_us);
        let start = self.history[..self.visible].partition_point(|e| e.end < cutoff);
        (start, &self.history[start..self.visible])
    }

    pub fn markers(&self) -> &[Marker] {
        &self.markers
    }

    // A matching revision lets the renderer reuse its uploaded history prefix.
    pub fn revision(&self) -> u64 {
        self.revision
    }

    pub fn markers_revision(&self) -> u64 {
        self.markers_revision
    }
}
