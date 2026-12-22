package autorecord

import (
	"context"

	"github.com/LSHFGJ/KYBG/internal/matchsignal"
)

func (c *controller) drainUnattachedSignals() {
	if c.signals == nil {
		return
	}
	events, err := c.signals.Poll()
	if err != nil {
		return
	}
	for _, ev := range events {
		c.seen.add(ev.Key)
	}
}

func (c *controller) pollPendingSignals(pid uint32) {
	if c.signals == nil {
		return
	}
	events, err := c.signals.Poll()
	if err != nil {
		return
	}
	for _, ev := range events {
		c.applyPendingEvent(pid, ev)
	}
}

func (c *controller) applyPendingEvent(pid uint32, ev matchsignal.Event) {
	switch ev.Kind {
	case matchsignal.Started:
		if c.seen.has(ev.Key) {
			return
		}
		c.seen.add(ev.Key)
		c.pending = &matchMeta{pid: pid, key: ev.Key, mode: ev.Mode, mapName: ev.Map}
	case matchsignal.Ended:
		if c.ongoing != nil && ev.Key == c.ongoing.key {
			c.ongoing = nil
		}
		if c.pending != nil && ev.Key == c.pending.key {
			c.pending = nil
		}
	}
}

func (c *controller) drainTrailingSignals(seg *segment) bool {
	if c.signals == nil {
		return false
	}
	events, err := c.signals.Poll()
	if err != nil {
		return false
	}
	ended := false
	for _, ev := range events {
		if c.applyTrailingEvent(seg, ev) {
			ended = true
		}
	}
	return ended
}

func (c *controller) applyTrailingEvent(seg *segment, ev matchsignal.Event) bool {
	if ev.Kind == matchsignal.Ended && seg.match && ev.Key == seg.matchKey {
		seg.mode = firstNonEmpty(seg.mode, ev.Mode)
		seg.mapName = firstNonEmpty(seg.mapName, ev.Map)
		return true
	}
	if ev.Kind == matchsignal.Started && !c.seen.has(ev.Key) {
		c.seen.add(ev.Key)
		c.pending = &matchMeta{pid: seg.target.PID, key: ev.Key, mode: ev.Mode, mapName: ev.Map}
		return false
	}
	c.seen.add(ev.Key)
	return false
}

func (c *controller) handleSignals(ctx context.Context) {
	if c.signals == nil {
		return
	}
	events, err := c.signals.Poll()
	if err != nil {
		return
	}
	for _, ev := range events {
		if ctx.Err() != nil {
			return
		}
		c.applyEvent(ev)
	}
}

func (c *controller) applyEvent(ev matchsignal.Event) {
	if c.active == nil {
		c.seen.add(ev.Key)
		return
	}
	switch ev.Kind {
	case matchsignal.Started:
		c.handleStarted(ev)
	case matchsignal.Ended:
		c.handleEnded(ev)
	}
}

func (c *controller) handleStarted(ev matchsignal.Event) {
	if c.seen.has(ev.Key) {
		return
	}
	c.seen.add(ev.Key)
	if !c.active.match {
		c.promoteActive(ev)
		return
	}
	if ev.Key == c.active.matchKey {
		return
	}
	target := c.active.target
	if !c.stopAndFinalize() {
		state, found, err := c.deps.findState()
		if err == nil && found && state.Target.PID == target.PID {
			c.pending = &matchMeta{pid: target.PID, key: ev.Key, mode: ev.Mode, mapName: ev.Map}
		}
		return
	}
	c.reopenAfterSplit(target.PID, ev)
}

func (c *controller) promoteActive(ev matchsignal.Event) {
	c.active.match = true
	c.active.matchKey = ev.Key
	c.active.mode = ev.Mode
	c.active.mapName = ev.Map
	c.game = GameInMatch
	c.emit(stateRecording, formatDetail("Recording match", ev.Mode, ev.Map))
}

func (c *controller) reopenAfterSplit(expectedPID uint32, ev matchsignal.Event) {
	state, found, err := c.deps.findState()
	if err != nil || !found || state.Target.PID != expectedPID {
		if !found {
			c.game = GameNotRunning
		}
		c.pending = nil
		return
	}
	meta := &matchMeta{pid: state.Target.PID, key: ev.Key, mode: ev.Mode, mapName: ev.Map}
	c.game = targetGameState(state.Minimized)
	if c.noSpace || c.deps.now().Before(c.retryAt) {
		c.pending = meta
		return
	}
	if state.Minimized {
		c.pending = meta
		c.emit(stateWaiting, "Waiting for PUBG window to restore")
		return
	}
	c.pending = meta
	c.startSegment(state.Target)
}

func (c *controller) handleEnded(ev matchsignal.Event) {
	if !c.active.match || ev.Key != c.active.matchKey {
		return
	}
	c.ongoing = nil
	c.active.mode = firstNonEmpty(c.active.mode, ev.Mode)
	c.active.mapName = firstNonEmpty(c.active.mapName, ev.Map)
	if !c.stopAndFinalize() {
		return
	}
	if c.noSpace || c.deps.now().Before(c.retryAt) {
		return
	}
	state, found, err := c.deps.findState()
	if err == nil && found && !state.Minimized {
		c.startSegment(state.Target)
	}
}

func (c *controller) reconcileTargetPID(pid uint32) {
	if c.pending != nil && c.pending.pid != pid {
		c.pending = nil
	}
	if c.ongoing != nil && c.ongoing.pid != pid {
		c.ongoing = nil
	}
}

func (c *controller) tickMissingTarget() {
	c.pending, c.ongoing = nil, nil
	c.drainUnattachedSignals()
}
