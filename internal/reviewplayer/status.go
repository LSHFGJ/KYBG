package reviewplayer

import (
	"errors"
	"math"
	"time"
)

// SeekStatus reports a completed native seek and the position read afterward.
// Position can advance during playback and may reflect media seek granularity.
type SeekStatus struct {
	Requested time.Duration
	Position  time.Duration
}

func completedSeek(eventType uint32, result int32) (bool, error) {
	const positionSetEvent = 3
	if eventType != positionSetEvent {
		return false, nil
	}
	if result != 0 {
		return false, errors.New("video seek did not complete")
	}
	return true, nil
}

func seekStatus(requested, position int64) (SeekStatus, error) {
	const nanosPerTick = int64(100)
	if requested < 0 || requested > math.MaxInt64/nanosPerTick || position < 0 || position > math.MaxInt64/nanosPerTick {
		return SeekStatus{}, errors.New("video position is unavailable")
	}
	return SeekStatus{Requested: time.Duration(requested * nanosPerTick), Position: time.Duration(position * nanosPerTick)}, nil
}
