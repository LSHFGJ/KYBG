//go:build windows

package desktop

import (
	"math"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
)

type map3dIndependentClock struct {
	playing  bool
	position time.Duration
	lastTick time.Time
}

func (c *map3dIndependentClock) reset() {
	*c = map3dIndependentClock{}
}

func (c *map3dIndependentClock) toggle(now time.Time) {
	c.playing = !c.playing
	if c.playing {
		c.lastTick = now
		return
	}
	c.lastTick = time.Time{}
}

func (c *map3dIndependentClock) seek(pos, duration time.Duration) {
	c.position = clampMatchTime(pos, duration)
}

func (c *map3dIndependentClock) advance(now time.Time, duration time.Duration) time.Duration {
	if !c.playing {
		c.lastTick = time.Time{}
		return clampMatchTime(c.position, duration)
	}
	if !c.lastTick.IsZero() && now.After(c.lastTick) {
		c.position += now.Sub(c.lastTick)
	}
	c.lastTick = now
	c.position = clampMatchTime(c.position, duration)
	if duration > 0 && c.position >= duration {
		c.playing = false
		c.lastTick = time.Time{}
	}
	return c.position
}

func deriveMatchTime(events []matchreview.Event, videoPos, matchDuration time.Duration) (time.Duration, bool) {
	first, last, count, distinct := seekableEventSpan(events)
	if count == 0 {
		return clampMatchTime(0, matchDuration), false
	}
	var gameTime time.Duration
	if distinct {
		dv := float64(last.VideoTime - first.VideoTime)
		dg := float64(last.GameTime - first.GameTime)
		offset := time.Duration(math.Round(float64(videoPos-first.VideoTime) * dg / dv))
		gameTime = first.GameTime + offset
	} else {
		gameTime = first.GameTime + (videoPos - first.VideoTime)
	}
	return clampMatchTime(gameTime, matchDuration), true
}

func seekableEventSpan(events []matchreview.Event) (first, last matchreview.Event, count int, distinct bool) {
	for _, e := range events {
		if !e.Seekable {
			continue
		}
		if count == 0 {
			first = e
		}
		if e.VideoTime != first.VideoTime {
			last = e
			distinct = true
		}
		count++
	}
	return first, last, count, distinct
}

func clampMatchTime(value, duration time.Duration) time.Duration {
	if value < 0 {
		return 0
	}
	if duration > 0 && value > duration {
		return duration
	}
	return value
}

func needsMap3DFrameTick(playing bool, presentStatus map3d.Status, frameFlags uint32) bool {
	return playing || presentStatus == map3d.Pending || (frameFlags&map3d.FrameStreaming) != 0
}
