use std::num::NonZeroU32;

// Economy HEVC average targets at 60 fps; interpolate by pixel count and scale
// by cadence. These are starting points, not quality or file-size guarantees.
const POINTS: [(u128, u128); 3] = [
    (1_920 * 1_080, 6_000_000),
    (2_560 * 1_440, 11_000_000),
    (3_840 * 2_160, 22_000_000),
];
const REFERENCE_FPS: u128 = 60;
const MIN_FPS: u32 = 15;
const MAX_FPS: u32 = 120;
const MIN_AVERAGE: u128 = 1_000_000;
const MAX_AVERAGE: u128 = 60_000_000;
const MAX_PEAK: u128 = 96_000_000;
const BITS_PER_MEGABIT: u128 = 1_000_000;

pub(super) fn rates(
    dimensions: (u32, u32),
    fps: u32,
    bitrate_mbps: Option<NonZeroU32>,
) -> (u32, u32) {
    let average = match bitrate_mbps {
        Some(value) => u128::from(value.get()) * BITS_PER_MEGABIT,
        None => default_average(dimensions, fps),
    }
    .clamp(MIN_AVERAGE, MAX_AVERAGE);
    let peak = (average * 8 / 5).min(MAX_PEAK);
    (average as u32, peak as u32)
}

fn default_average((width, height): (u32, u32), fps: u32) -> u128 {
    let pixels = u128::from(width) * u128::from(height);
    let cadence = u128::from(fps.clamp(MIN_FPS, MAX_FPS));
    let reference = if pixels <= POINTS[0].0 {
        POINTS[0].1 * pixels / POINTS[0].0
    } else {
        let (low, high) = if pixels <= POINTS[1].0 {
            (POINTS[0], POINTS[1])
        } else {
            (POINTS[1], POINTS[2])
        };
        // Extrapolate above 4K, bounding the input before interpolation.
        let offset = pixels.min(POINTS[2].0 * 4) - low.0;
        low.1 + (high.1 - low.1) * offset / (high.0 - low.0)
    };
    reference * cadence / REFERENCE_FPS
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn economy_targets_scale_with_resolution_and_cadence() {
        assert_eq!((3_000_000, 4_800_000), rates((1920, 1080), 30, None));
        assert_eq!((6_000_000, 9_600_000), rates((1920, 1080), 60, None));
        assert_eq!((5_500_000, 8_800_000), rates((2560, 1440), 30, None));
        assert_eq!((11_000_000, 17_600_000), rates((2560, 1440), 60, None));
        assert_eq!((11_000_000, 17_600_000), rates((3840, 2160), 30, None));
        assert_eq!((22_000_000, 35_200_000), rates((3840, 2160), 60, None));
        assert_eq!((44_000_000, 70_400_000), rates((3840, 2160), 120, None));
    }

    #[test]
    fn explicit_rate_is_independent_of_resolution_and_fps() {
        assert_eq!(
            (1_000_000, 1_600_000),
            rates((3840, 2160), 120, NonZeroU32::new(1))
        );
        assert_eq!(
            (60_000_000, 96_000_000),
            rates((1920, 1080), 30, NonZeroU32::new(60))
        );
        assert_eq!(
            (60_000_000, 96_000_000),
            rates((0, 0), 0, NonZeroU32::new(u32::MAX))
        );
    }

    #[test]
    fn floors_caps_and_extreme_inputs_are_bounded() {
        assert_eq!((1_000_000, 1_600_000), rates((0, 0), 0, None));
        assert_eq!(
            (60_000_000, 96_000_000),
            rates((u32::MAX, u32::MAX), u32::MAX, None)
        );
        assert_eq!(rates((3840, 2160), 15, None), rates((3840, 2160), 0, None));
        assert_eq!(
            rates((3840, 2160), 120, None),
            rates((3840, 2160), u32::MAX, None)
        );
    }

    #[test]
    fn odd_dimensions_interpolate_monotonically() {
        let lower = rates((1920, 1080), 60, None);
        let odd = rates((2301, 1295), 60, None);
        let upper = rates((2560, 1440), 60, None);
        assert!(lower.0 < odd.0 && odd.0 < upper.0);
        assert!(lower.1 < odd.1 && odd.1 < upper.1);
        assert_eq!(odd, rates((1295, 2301), 60, None));
    }
}
