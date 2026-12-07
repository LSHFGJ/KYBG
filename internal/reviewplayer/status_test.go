package reviewplayer

import (
	"math"
	"testing"
	"time"
)

func TestSeekStatus(t *testing.T) {
	status, err := seekStatus(10_000_000, 12_000_000)
	if err != nil || status.Requested != time.Second || status.Position != 1200*time.Millisecond {
		t.Fatalf("seek status = %+v, error = %v", status, err)
	}
	for _, ticks := range []int64{-1, math.MaxInt64} {
		if _, err := seekStatus(0, ticks); err == nil {
			t.Fatalf("position %d should be rejected", ticks)
		}
		if _, err := seekStatus(ticks, 0); err == nil {
			t.Fatalf("request %d should be rejected", ticks)
		}
	}
}

func TestCompletedSeek(t *testing.T) {
	for _, tc := range []struct {
		kind              uint32
		result            int32
		completed, failed bool
	}{
		{6, 0, false, false},
		{3, 0, true, false},
		{3, 1, false, true},
		{3, -1, false, true},
	} {
		completed, err := completedSeek(tc.kind, tc.result)
		if completed != tc.completed || (err != nil) != tc.failed {
			t.Fatalf("event %d result %d: completed=%v, error=%v", tc.kind, tc.result, completed, err)
		}
	}
}
