//go:build windows

package desktop

import (
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
)

func TestDeriveMatchTimeLinearAndSingleAnchor(t *testing.T) {
	duration := 30 * time.Minute
	twoAnchors := []matchreview.Event{
		{ID: "ignored", Seekable: false, GameTime: 100 * time.Second, VideoTime: 999 * time.Second},
		{ID: "a1", Seekable: true, GameTime: 60 * time.Second, VideoTime: 10 * time.Second},
		{ID: "a2", Seekable: true, GameTime: 660 * time.Second, VideoTime: 600 * time.Second},
	}
	got, aligned := deriveMatchTime(twoAnchors, 305*time.Second, duration)
	if !aligned || got != 360*time.Second {
		t.Fatalf("linear interpolation: want (6m0s, true), got (%v, %v)", got, aligned)
	}

	// Extrapolate slightly past last anchor and clamp at 0 and duration.
	gotLow, _ := deriveMatchTime(twoAnchors, 0, duration)
	if gotLow != 49830508475*time.Nanosecond {
		// Check exact formula: 60s + (-10s) * 600 / 590 = 60s - 10.169491525s = 49.830508475s
		t.Fatalf("linear extrapolation: got %v", gotLow)
	}
	clampedMin, _ := deriveMatchTime(twoAnchors, -5*time.Minute, duration)
	if clampedMin != 0 {
		t.Fatalf("clamp min: want 0, got %v", clampedMin)
	}
	clampedMax, _ := deriveMatchTime(twoAnchors, 60*time.Minute, duration)
	if clampedMax != duration {
		t.Fatalf("clamp max: want %v, got %v", duration, clampedMax)
	}

	singleAnchor := []matchreview.Event{
		{ID: "s1", Seekable: true, GameTime: 120 * time.Second, VideoTime: 30 * time.Second},
	}
	gotSingle, aligned := deriveMatchTime(singleAnchor, 90*time.Second, duration)
	if !aligned || gotSingle != 180*time.Second {
		t.Fatalf("single anchor offset: want (3m0s, true), got (%v, %v)", gotSingle, aligned)
	}
}

func TestDeriveMatchTimeUnaligned(t *testing.T) {
	duration := 10 * time.Minute
	unalignedEvents := []matchreview.Event{
		{ID: "u1", Seekable: false, GameTime: 10 * time.Second, VideoTime: 10 * time.Second},
	}
	got, aligned := deriveMatchTime(unalignedEvents, 20*time.Second, duration)
	if aligned || got != 0 {
		t.Fatalf("unaligned fallback: want (0, false), got (%v, %v)", got, aligned)
	}
}

func TestMap3DIndependentClockAndFrameTick(t *testing.T) {
	duration := 10 * time.Minute
	var clock map3dIndependentClock
	start := time.Unix(1000, 0)
	clock.toggle(start)
	if !clock.playing {
		t.Fatal("clock should be playing after toggle")
	}
	pos := clock.advance(start.Add(5*time.Second), duration)
	if pos != 5*time.Second {
		t.Fatalf("advance 5s: want 5s, got %v", pos)
	}
	pos = clock.advance(start.Add(15*time.Minute), duration)
	if pos != duration || clock.playing {
		t.Fatalf("advance past end: want (%v, stopped), got (%v, playing=%v)", duration, pos, clock.playing)
	}
	clock.seek(3*time.Minute, duration)
	if clock.position != 3*time.Minute {
		t.Fatalf("seek: want 3m, got %v", clock.position)
	}
}

func TestNeedsMap3DFrameTick(t *testing.T) {
	if needsMap3DFrameTick(false, map3d.Idle, 0) {
		t.Fatal("paused + Idle must not schedule timer ticks")
	}
	if !needsMap3DFrameTick(false, map3d.Pending, 0) {
		t.Fatal("Pending must schedule frame tick")
	}
	if !needsMap3DFrameTick(true, map3d.Idle, 0) {
		t.Fatal("playing must schedule frame tick")
	}
	if !needsMap3DFrameTick(false, map3d.Idle, map3d.FrameStreaming) {
		t.Fatal("FrameStreaming must schedule frame tick")
	}
	if needsMap3DFrameTick(false, map3d.Idle, map3d.FrameInFlight) {
		t.Fatal("FrameInFlight without Pending or FrameStreaming must not schedule tick")
	}
}
