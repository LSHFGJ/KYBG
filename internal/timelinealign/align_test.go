package timelinealign

import (
	"errors"
	"math"
	"testing"
	"time"
)

func testBaseTime() time.Time {
	return time.Date(2026, 12, 6, 16, 0, 0, 0, time.UTC)
}

func assertPosition(t *testing.T, al Alignment, event time.Time, want time.Duration, wantOK bool) {
	t.Helper()
	got, ok := al.Position(event)
	if ok != wantOK || got != want {
		t.Fatalf("Position(%v) = (%v, %v), want (%v, %v)", event, got, ok, want, wantOK)
	}
}

func TestAlignExactAndConservativeExtrapolation(t *testing.T) {
	base := testBaseTime()
	length := 30 * time.Minute
	first := Anchor{Event: base.Add(2 * time.Minute), Position: 90 * time.Second}
	second := Anchor{Event: base.Add(12 * time.Minute), Position: 11*time.Minute + 30*time.Second + 500*time.Millisecond}

	al, err := Align(first, second, length)
	if err != nil {
		t.Fatalf("Align returned unexpected error: %v", err)
	}

	assertPosition(t, al, first.Event, first.Position, true)
	assertPosition(t, al, second.Event, second.Position, true)
	assertPosition(t, al, base.Add(7*time.Minute), 6*time.Minute+30*time.Second+250*time.Millisecond, true)
	// Before first and after second use 1:1 unit slope rather than amplifying the +500ms drift.
	assertPosition(t, al, base.Add(30*time.Second), 0, true)
	assertPosition(t, al, base.Add(30*time.Second-time.Nanosecond), 0, false)
	assertPosition(t, al, base.Add(30*time.Minute+29*time.Second+500*time.Millisecond), length, true)
	assertPosition(t, al, base.Add(30*time.Minute+29*time.Second+501*time.Millisecond), 0, false)
}

func TestAlignPreservesCheckedStartAndEndWithinBounds(t *testing.T) {
	base := testBaseTime()
	length := 10 * time.Minute

	alNeg, err := Align(
		Anchor{Event: base, Position: 0},
		Anchor{Event: base.Add(10 * time.Minute), Position: length - time.Second},
		length,
	)
	if err != nil {
		t.Fatalf("Align(checked start) failed: %v", err)
	}
	assertPosition(t, alNeg, base, 0, true)
	assertPosition(t, alNeg, base.Add(-time.Nanosecond), 0, false)
	assertPosition(t, alNeg, base.Add(10*time.Minute), length-time.Second, true)
	assertPosition(t, alNeg, base.Add(10*time.Minute+time.Second), length, true)
	assertPosition(t, alNeg, base.Add(10*time.Minute+time.Second+time.Nanosecond), 0, false)

	alEnd, err := Align(
		Anchor{Event: base, Position: time.Second},
		Anchor{Event: base.Add(10*time.Minute - time.Second), Position: length},
		length,
	)
	if err != nil {
		t.Fatalf("Align(checked end) failed: %v", err)
	}
	assertPosition(t, alEnd, base.Add(10*time.Minute-time.Second), length, true)
	assertPosition(t, alEnd, base.Add(10*time.Minute), 0, false)
}

func TestAlignMinimumSeparationAndDriftBoundaries(t *testing.T) {
	base := testBaseTime()
	al, err := Align(
		Anchor{Event: base, Position: 10 * time.Second},
		Anchor{Event: base.Add(5 * time.Second), Position: 16 * time.Second},
		time.Minute,
	)
	if err != nil {
		t.Fatalf("Align at exact 5s/1s boundary failed: %v", err)
	}
	assertPosition(t, al, base.Add(2500*time.Millisecond), 13*time.Second, true)
	// Conservative unit-slope extrapolation outside [first, second] avoids 1.2x slope growth.
	assertPosition(t, al, base.Add(35*time.Second), 46*time.Second, true)
	assertPosition(t, al, base.Add(50*time.Second), 0, false)
}

type alignErrorCase struct {
	name    string
	first   Anchor
	second  Anchor
	length  time.Duration
	wantErr error
}

func assertAlignErrorCases(t *testing.T, cases []alignErrorCase) {
	t.Helper()
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if _, err := Align(tc.first, tc.second, tc.length); !errors.Is(err, tc.wantErr) {
				t.Fatalf("Align error = %v, want %v", err, tc.wantErr)
			}
		})
	}
}

func TestAlignRejectsInvalidLengthAndAnchors(t *testing.T) {
	base := testBaseTime()
	valid := Anchor{Event: base.Add(10 * time.Second), Position: 10 * time.Second}
	assertAlignErrorCases(t, []alignErrorCase{
		{"zero length", Anchor{base, 0}, valid, 0, ErrInvalidLength},
		{"negative length", Anchor{base, 0}, valid, -time.Second, ErrInvalidLength},
		{"unbounded length", Anchor{base, 0}, valid, math.MaxInt64, ErrInvalidLength},
		{"zero first event", Anchor{time.Time{}, 0}, valid, time.Minute, ErrInvalidAnchor},
		{"zero second event", Anchor{base, 0}, Anchor{time.Time{}, 10 * time.Second}, time.Minute, ErrInvalidAnchor},
		{"negative first position", Anchor{base, -time.Millisecond}, valid, time.Minute, ErrOutOfBounds},
		{"second position exceeds length", Anchor{base, 0}, Anchor{base.Add(10 * time.Second), time.Minute + time.Nanosecond}, time.Minute, ErrOutOfBounds},
	})
}

func TestAlignRejectsOrderSpacingAndDrift(t *testing.T) {
	base := testBaseTime()
	assertAlignErrorCases(t, []alignErrorCase{
		{"equal event timestamps", Anchor{base, 0}, Anchor{base, 10 * time.Second}, time.Minute, ErrNonChronological},
		{"reversed anchors", Anchor{base.Add(10 * time.Second), 10 * time.Second}, Anchor{base, 0}, time.Minute, ErrNonChronological},
		{"equal media positions", Anchor{base, 10 * time.Second}, Anchor{base.Add(10 * time.Second), 10 * time.Second}, time.Minute, ErrNonChronological},
		{"too close in both domains", Anchor{base, 0}, Anchor{base.Add(5*time.Second - time.Millisecond), 5*time.Second - time.Millisecond}, time.Minute, ErrAnchorsTooClose},
		{"too close in media only", Anchor{base, 0}, Anchor{base.Add(5 * time.Second), 5*time.Second - time.Millisecond}, time.Minute, ErrAnchorsTooClose},
		{"too close in event only", Anchor{base, 0}, Anchor{base.Add(5*time.Second - time.Millisecond), 5 * time.Second}, time.Minute, ErrAnchorsTooClose},
		{"positive drift exceeds 1s", Anchor{base, 0}, Anchor{base.Add(30 * time.Second), 31*time.Second + time.Nanosecond}, time.Minute, ErrDriftExceeded},
		{"negative drift exceeds 1s", Anchor{base, 0}, Anchor{base.Add(31*time.Second + time.Nanosecond), 30 * time.Second}, time.Minute, ErrDriftExceeded},
		{"far future event no saturation", Anchor{base, 0}, Anchor{base.AddDate(500, 0, 0), 10 * time.Second}, time.Minute, ErrDriftExceeded},
	})
}

func TestPositionFailClosedAndTimezones(t *testing.T) {
	var zero Alignment
	base := testBaseTime()
	assertPosition(t, zero, base, 0, false)

	cst := time.FixedZone("CST", 8*3600)
	al, err := Align(
		Anchor{Event: base, Position: 5 * time.Second},
		Anchor{Event: base.Add(time.Minute).In(cst), Position: 65 * time.Second},
		2*time.Minute,
	)
	if err != nil {
		t.Fatalf("Align across zones failed: %v", err)
	}

	assertPosition(t, al, time.Time{}, 0, false)
	assertPosition(t, al, base.In(cst), 5*time.Second, true)
	assertPosition(t, al, base.AddDate(-400, 0, 0), 0, false)
	assertPosition(t, al, base.AddDate(400, 0, 0), 0, false)
}

func TestInterpolateLargeDurationNoOverflowAndMonotonic(t *testing.T) {
	base := testBaseTime()
	length := 4 * time.Hour
	first := Anchor{Event: base, Position: 0}
	second := Anchor{Event: base.Add(4 * time.Hour), Position: 4*time.Hour - 900*time.Millisecond}

	al, err := Align(first, second, length)
	if err != nil {
		t.Fatalf("Align 4h failed: %v", err)
	}

	prev := time.Duration(-1)
	for step := 0; step <= 240; step++ {
		event := base.Add(time.Duration(step) * time.Minute)
		pos, ok := al.Position(event)
		if !ok {
			t.Fatalf("step %d: expected in-bounds position", step)
		}
		if pos < prev || pos > length {
			t.Fatalf("step %d: non-monotonic or out of bounds: prev=%v pos=%v", step, prev, pos)
		}
		prev = pos
	}
	assertPosition(t, al, base.Add(2*time.Hour), 2*time.Hour-450*time.Millisecond, true)
}
