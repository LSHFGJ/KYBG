const FILETIME_UNIX_EPOCH: i128 = 116_444_736_000_000_000;
const NANOS_PER_SECOND: i128 = 1_000_000_000;
const NANOS_PER_FILETIME_TICK: i128 = 100;
const MAX_BRACKET_NS: i128 = 5_000_000;
const MAX_ORIGIN_DIFFERENCE_NS: u64 = 250_000_000;

pub(super) struct UtcReading {
    pub before: i64,
    pub after: i64,
    pub filetime: u64,
}

#[derive(Debug)]
pub struct ClockSample {
    frame_origin: u64,
    frequency: u64,
    before: i64,
    after: i64,
    filetime: u64,
    origin_ns: i64,
}

impl ClockSample {
    pub(super) fn new(frame_origin: u64, frequency: u64, reading: UtcReading) -> Option<Self> {
        let UtcReading {
            before,
            after,
            filetime,
        } = reading;
        if frequency == 0 || before < 0 || after < before {
            return None;
        }
        let frequency_ns = i128::from(frequency);
        let bracket = i128::from(after - before) * NANOS_PER_SECOND;
        if bracket > MAX_BRACKET_NS * frequency_ns {
            return None;
        }
        // Retain the half-counter tick through the division rather than rounding the midpoint.
        let midpoint_twice = i128::from(before) + i128::from(after);
        let frame_scaled = i128::from(frame_origin)
            .checked_mul(2 * NANOS_PER_FILETIME_TICK)?
            .checked_mul(frequency_ns)?;
        let elapsed_ns =
            (midpoint_twice * NANOS_PER_SECOND).checked_sub(frame_scaled)? / (2 * frequency_ns);
        let utc_ns = (i128::from(filetime) - FILETIME_UNIX_EPOCH) * NANOS_PER_FILETIME_TICK;
        let origin_ns = i64::try_from(utc_ns.checked_sub(elapsed_ns)?).ok()?;
        Some(Self {
            frame_origin,
            frequency,
            before,
            after,
            filetime,
            origin_ns,
        })
    }

    pub fn origin_if_stable(&self, end: &Self) -> Option<i64> {
        if self.frame_origin != end.frame_origin
            || self.frequency != end.frequency
            || end.before < self.after
            || end.filetime < self.filetime
            || self.origin_ns.abs_diff(end.origin_ns) > MAX_ORIGIN_DIFFERENCE_NS
        {
            return None;
        }
        Some(self.origin_ns)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const EPOCH: u64 = FILETIME_UNIX_EPOCH as u64;

    macro_rules! sample {
        ($origin:expr, $frequency:expr, $before:expr, $after:expr, $filetime:expr $(,)?) => {
            ClockSample::new(
                $origin,
                $frequency,
                UtcReading {
                    before: $before,
                    after: $after,
                    filetime: $filetime,
                },
            )
        };
    }

    #[test]
    fn maps_filetime_and_fractional_qpc_midpoint_to_first_frame() {
        let start = sample!(
            10_000_000,
            3_000_000,
            6_000_000,
            6_000_001,
            EPOCH + 30_000_000,
        )
        .unwrap();
        assert_eq!(1_999_999_834, start.origin_ns);
        let before_epoch = sample!(0, 1_000, 0, 0, EPOCH - 1).unwrap();
        assert_eq!(-100, before_epoch.origin_ns);
    }

    #[test]
    fn enforces_bracket_and_invalid_inputs() {
        assert!(sample!(0, 1_000_000, 100, 5_100, EPOCH).is_some());
        assert!(sample!(0, 1_000_000, 100, 5_101, EPOCH).is_none());
        assert!(sample!(0, 0, 0, 0, EPOCH).is_none());
        assert!(sample!(0, 1, -1, 0, EPOCH).is_none());
        assert!(sample!(0, 1, 1, 0, EPOCH).is_none());
        assert!(sample!(0, 1, 0, 0, u64::MAX).is_none());
        assert!(sample!(u64::MAX, u64::MAX, 0, 0, EPOCH).is_none());
    }

    #[test]
    fn accepts_only_consistent_ordered_samples() {
        let start = sample!(0, 1_000, 1_000, 1_000, EPOCH + 10_000_000).unwrap();
        let end = |time| sample!(0, 1_000, 2_000, 2_000, time).unwrap();
        assert_eq!(Some(0), start.origin_if_stable(&end(EPOCH + 22_500_000)));
        assert_eq!(None, start.origin_if_stable(&end(EPOCH + 22_500_001)));
        assert_eq!(None, start.origin_if_stable(&end(EPOCH + 17_499_999)));
        assert_eq!(None, start.origin_if_stable(&end(EPOCH + 9_999_999)));
        assert_eq!(None, end(EPOCH + 20_000_000).origin_if_stable(&start));
        let other = sample!(1, 1_000, 2_000, 2_000, EPOCH + 20_000_000).unwrap();
        assert_eq!(None, start.origin_if_stable(&other));
    }
}
