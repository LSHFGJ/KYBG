use std::num::NonZeroU32;

const TICKS_PER_SECOND: u128 = 10_000_000;

/// Selects real capture frames at a target rate while preserving their presentation times.
pub struct CaptureCadence {
    rate: NonZeroU32,
    origin: Option<i64>,
    last_slot: u128,
}

impl CaptureCadence {
    pub fn new(rate: NonZeroU32) -> Self {
        Self {
            rate,
            origin: None,
            last_slot: 0,
        }
    }

    /// Returns a timestamp in 100 ns units relative to the first selected frame.
    pub fn select(&mut self, capture_ticks: i64) -> Option<u64> {
        let Some(origin) = self.origin else {
            self.origin = Some(capture_ticks);
            return Some(0);
        };
        if capture_ticks <= origin {
            return None;
        }
        let elapsed = capture_ticks.abs_diff(origin);
        // Nearest slots tolerate sub-tick jitter around nominal frame boundaries.
        let slot = (u128::from(elapsed) * u128::from(self.rate.get()) + TICKS_PER_SECOND / 2)
            / TICKS_PER_SECOND;
        if slot <= self.last_slot {
            return None;
        }
        self.last_slot = slot;
        Some(elapsed)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn capture_timestamps_survive_jitter_duplicates_and_gaps() {
        let mut cadence = CaptureCadence::new(NonZeroU32::new(60).unwrap());
        let observations = [9_000, 9_001, 175_665, 175_666, 342_334, 330_000, 5_009_000];
        let selected: Vec<_> = observations
            .into_iter()
            .filter_map(|time| cadence.select(time))
            .collect();
        assert_eq!([0, 166_665, 333_334, 5_000_000].as_slice(), selected);
    }
}
