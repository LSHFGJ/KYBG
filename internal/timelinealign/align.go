// Package timelinealign maps absolute event timestamps to reviewed MP4 media
// positions using exactly two independent visible anchors.
//
// Alignment is never inferred from recording wall-clock start time or replay
// duration alone; callers must supply two verified in-footage anchors.
//
// Conservative mapping strategy:
//   - Between first.Event and second.Event, Position linearly interpolates
//     between first.Position and second.Position so both checked anchors map
//     exactly and a checked start at 0 is preserved.
//   - Before first.Event and after second.Event, Position extrapolates at exact
//     unit slope (1:1 real-time progression) from the nearest anchor so anchor
//     offset jitter (up to 1s) is never amplified across the rest of the video.
//   - Any unaligned receiver, zero timestamp, or mapped position outside
//     [0, length] fails closed by returning (0, false) without clamping.
package timelinealign

import (
	"errors"
	"math"
	"math/bits"
	"time"
)

const (
	// MinAnchorSeparation is the minimum spacing required between the two
	// anchors in both absolute event time and MP4 media position.
	MinAnchorSeparation = 5 * time.Second

	// MaxAnchorDrift is the maximum allowed offset drift between the two
	// anchors before treating the pair as an outlier or recording discontinuity.
	MaxAnchorDrift = 1 * time.Second

	maxAlignLength = time.Duration(math.MaxInt64) - MaxAnchorDrift
)

var (
	// ErrInvalidLength indicates a non-positive or unrepresentable media length.
	ErrInvalidLength = errors.New("timelinealign: media length must be positive and bounded")

	// ErrInvalidAnchor indicates an anchor with a zero event timestamp.
	ErrInvalidAnchor = errors.New("timelinealign: anchor event time must be non-zero")

	// ErrOutOfBounds indicates an anchor media position outside [0, length].
	ErrOutOfBounds = errors.New("timelinealign: anchor position is outside media bounds")

	// ErrNonChronological indicates anchors that are equal or out of order.
	ErrNonChronological = errors.New("timelinealign: anchors must be strictly chronological")

	// ErrAnchorsTooClose indicates anchors spaced less than MinAnchorSeparation apart.
	ErrAnchorsTooClose = errors.New("timelinealign: anchors must be at least 5s apart")

	// ErrDriftExceeded indicates anchor offset drift exceeding MaxAnchorDrift.
	ErrDriftExceeded = errors.New("timelinealign: anchor drift exceeds 1s")
)

// Anchor pairs an absolute event timestamp with its observed position inside
// the reviewed MP4 recording.
type Anchor struct {
	Event    time.Time
	Position time.Duration
}

// Alignment maps absolute event timestamps onto bounded MP4 media positions.
// A zero-value Alignment is invalid and hides all timestamps.
type Alignment struct {
	valid      bool
	first      Anchor
	second     Anchor
	length     time.Duration
	eventDelta time.Duration
	posDelta   time.Duration
}

// Align constructs a verified Alignment from two independent visible anchors
// within a reviewed MP4 recording of duration length.
func Align(first, second Anchor, length time.Duration) (Alignment, error) {
	if err := validateLength(length); err != nil {
		return Alignment{}, err
	}
	first.Event = first.Event.Round(0)
	second.Event = second.Event.Round(0)
	if err := validateAnchor(first, length); err != nil {
		return Alignment{}, err
	}
	if err := validateAnchor(second, length); err != nil {
		return Alignment{}, err
	}
	eventDelta, posDelta, err := validatePair(first, second)
	if err != nil {
		return Alignment{}, err
	}
	return Alignment{
		valid:      true,
		first:      first,
		second:     second,
		length:     length,
		eventDelta: eventDelta,
		posDelta:   posDelta,
	}, nil
}

// Position maps an absolute event timestamp to a media position bounded to
// [0, length]. Invalid alignments, zero timestamps, and events outside the
// reviewed footage return (0, false).
func (a Alignment) Position(event time.Time) (time.Duration, bool) {
	if !a.valid || event.IsZero() {
		return 0, false
	}
	event = event.Round(0)
	if event.Before(a.first.Event) {
		if event.Before(a.first.Event.Add(-a.first.Position)) {
			return 0, false
		}
		return a.first.Position - a.first.Event.Sub(event), true
	}
	if event.After(a.second.Event) {
		remaining := a.length - a.second.Position
		if event.After(a.second.Event.Add(remaining)) {
			return 0, false
		}
		return a.second.Position + event.Sub(a.second.Event), true
	}
	elapsed := event.Sub(a.first.Event)
	return a.first.Position + interpolateDuration(elapsed, a.eventDelta, a.posDelta), true
}

func validateLength(length time.Duration) error {
	if length <= 0 || length > maxAlignLength {
		return ErrInvalidLength
	}
	return nil
}

func validateAnchor(anchor Anchor, length time.Duration) error {
	if anchor.Event.IsZero() {
		return ErrInvalidAnchor
	}
	if anchor.Position < 0 || anchor.Position > length {
		return ErrOutOfBounds
	}
	return nil
}

func validatePair(first, second Anchor) (time.Duration, time.Duration, error) {
	if !second.Event.After(first.Event) || second.Position <= first.Position {
		return 0, 0, ErrNonChronological
	}
	posDelta := second.Position - first.Position
	if posDelta < MinAnchorSeparation || second.Event.Before(first.Event.Add(MinAnchorSeparation)) {
		return 0, 0, ErrAnchorsTooClose
	}
	expected := first.Event.Add(posDelta)
	if second.Event.Before(expected.Add(-MaxAnchorDrift)) || second.Event.After(expected.Add(MaxAnchorDrift)) {
		return 0, 0, ErrDriftExceeded
	}
	return second.Event.Sub(first.Event), posDelta, nil
}

func interpolateDuration(elapsed, eventDelta, posDelta time.Duration) time.Duration {
	if elapsed == 0 {
		return 0
	}
	if elapsed == eventDelta {
		return posDelta
	}
	hi, lo := bits.Mul64(uint64(posDelta), uint64(elapsed))
	quo, rem := bits.Div64(hi, lo, uint64(eventDelta))
	if rem >= uint64(eventDelta)-rem {
		quo++
	}
	return time.Duration(quo)
}
