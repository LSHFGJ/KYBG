use super::invalid;
use std::{io, time::Duration};

const HUNDRED_NS_PER_SECOND: u64 = 10_000_000;
const PRECISE_SECONDS: u64 = 429;
const LONG_TIMESCALE: u32 = 1_000_000;
const HOURS_TIMESCALE: u32 = 10_000;
const LONG_SECONDS: u64 = 4_294;
const NANOS_PER_SECOND: u128 = 1_000_000_000;

pub(super) struct Timeline {
    duration_ns: u128,
    timescale: u32,
    end: u32,
    origin: Option<u64>,
    previous: Option<(u64, u32)>,
}

impl Timeline {
    pub fn new(duration: Duration) -> Result<Self, io::Error> {
        if duration.is_zero() {
            return Err(invalid("duration must be positive"));
        }
        let timescale = if duration <= Duration::from_secs(PRECISE_SECONDS) {
            HUNDRED_NS_PER_SECOND as u32
        } else if duration <= Duration::from_secs(LONG_SECONDS) {
            LONG_TIMESCALE
        } else {
            HOURS_TIMESCALE
        };
        let duration_ns = duration.as_nanos();
        let end = round_ticks(duration_ns, timescale)?;
        if end == 0 {
            return Err(invalid("duration rounds to zero media ticks"));
        }
        Ok(Self {
            duration_ns,
            timescale,
            end,
            origin: None,
            previous: None,
        })
    }

    pub fn check(&self, pts: u64) -> Result<u32, io::Error> {
        let origin = self.origin.unwrap_or(pts);
        let elapsed = pts
            .checked_sub(origin)
            .ok_or_else(|| invalid("timestamp precedes first frame"))?;
        if u128::from(elapsed) * 100 >= self.duration_ns {
            return Err(invalid(
                "frame timestamp reaches or exceeds requested duration",
            ));
        }
        let tick = round_ticks(u128::from(elapsed) * 100, self.timescale)?;
        if tick >= self.end {
            return Err(invalid("frame timestamp rounds to the end of the movie"));
        }
        if let Some((previous_pts, previous_tick)) = self.previous {
            if pts <= previous_pts {
                return Err(invalid("timestamps must strictly increase"));
            }
            if tick <= previous_tick {
                return Err(invalid("timestamps collapse to the same media tick"));
            }
        }
        Ok(tick)
    }

    pub fn commit(&mut self, pts: u64, tick: u32) {
        self.origin.get_or_insert(pts);
        self.previous = Some((pts, tick));
    }

    pub fn timescale(&self) -> u32 {
        self.timescale
    }
    pub fn end_tick(&self, elapsed: Duration) -> Result<u32, io::Error> {
        if elapsed.is_zero() || elapsed.as_nanos() > self.duration_ns {
            return Err(invalid("elapsed duration is outside the recording"));
        }
        let (pts, tick) = self
            .previous
            .ok_or_else(|| invalid("movie contains no frames"))?;
        let origin = self
            .origin
            .ok_or_else(|| invalid("movie contains no frames"))?;
        if elapsed.as_nanos() <= u128::from(pts - origin) * 100 {
            return Err(invalid("elapsed duration must follow the last frame"));
        }
        Ok(round_ticks(elapsed.as_nanos(), self.timescale)?.max(tick + 1))
    }
}

fn round_ticks(nanos: u128, timescale: u32) -> Result<u32, io::Error> {
    let ticks = (nanos * u128::from(timescale) + NANOS_PER_SECOND / 2) / NANOS_PER_SECOND;
    u32::try_from(ticks).map_err(|_| invalid("duration exceeds media timescale"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn normalizes_and_preserves_100ns() {
        let mut t = Timeline::new(Duration::from_secs(2)).unwrap();
        assert_eq!(t.check(123).unwrap(), 0);
        t.commit(123, 0);
        assert_eq!(t.check(124).unwrap(), 1);
        assert!(t.check(20_000_123).is_err());
        assert_eq!(t.end_tick(Duration::from_secs(2)).unwrap(), 20_000_000);
    }

    #[test]
    fn long_timeline_rounds_absolute_time_and_rejects_collisions() {
        let mut t = Timeline::new(Duration::from_secs(3_600)).unwrap();
        assert_eq!(t.timescale(), 1_000_000);
        t.commit(100, t.check(100).unwrap());
        assert!(t.check(104).is_err());
        assert_eq!(t.check(105).unwrap(), 1);
        t.commit(105, 1);
        assert_eq!(t.check(115).unwrap(), 2);
        assert_eq!(
            t.end_tick(Duration::from_secs(3_600)).unwrap(),
            3_600_000_000
        );
    }

    #[test]
    fn bounds_duration_and_rejects_end_rounding() {
        assert!(Timeline::new(Duration::ZERO).is_err());
        assert!(Timeline::new(Duration::from_secs(3601)).is_ok());
        let mut t = Timeline::new(Duration::from_secs(430)).unwrap();
        t.commit(0, 0);
        assert!(t.check(4_299_999_999).is_err());
    }

    #[test]
    fn early_end_keeps_the_last_frame_positive() {
        let mut t = Timeline::new(Duration::from_secs(4_300)).unwrap();
        t.commit(100, t.check(100).unwrap());
        let pts = 600;
        t.commit(pts, t.check(pts).unwrap());
        assert!(t.end_tick(Duration::from_nanos(50_000)).is_err());
        assert_eq!(t.end_tick(Duration::from_nanos(50_001)).unwrap(), 2);
        assert_eq!(t.end_tick(Duration::from_millis(250)).unwrap(), 2_500);
        assert!(t.end_tick(Duration::from_secs(4_301)).is_err());
    }
}
