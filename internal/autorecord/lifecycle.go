package autorecord

import (
	"errors"
	"time"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/pubgmatchid"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func (c *controller) checkActiveTarget() {
	state, found, err := c.deps.findState()
	if err != nil {
		return
	}
	if found && state.Target == c.active.target {
		c.missCount = 0
		return
	}
	c.missCount++
	if c.missCount < c.deps.windowMisses {
		return
	}
	prev := c.active
	if !c.stopAndFinalize() || !found {
		return
	}
	c.reopenTargetIfReady(prev, state)
}

func (c *controller) reopenTargetIfReady(prev *segment, state gamewindow.State) {
	if prev != nil && prev.match && state.Target.PID == prev.target.PID {
		c.ongoing = &matchMeta{pid: prev.target.PID, key: prev.matchKey, mode: prev.mode, mapName: prev.mapName}
	}
	if state.Minimized || c.noSpace || c.deps.now().Before(c.retryAt) {
		return
	}
	c.startSegment(state.Target)
}

func (c *controller) handleWorkerDone(err error) {
	seg := c.active
	if seg == nil {
		return
	}
	c.active = nil
	c.missCount = 0
	clean, audioWarn := workerExitOutcome(err)
	if !clean {
		_ = c.lib.Abandon(seg.stagePath)
		c.ongoing = nil
		c.noteFailure(sanitizedWorkerDetail(err, "Recorder exited with an error"))
		return
	}
	c.failBackoff = 0
	c.finishCleanWorkerExit(seg, audioWarn)
}

func (c *controller) finishCleanWorkerExit(seg *segment, audioWarn bool) {
	ended := c.drainTrailingSignals(seg)
	savedPath := c.publishCompletedSegment(seg, audioWarn)
	c.maintainAfterPublish(savedPath)
	c.reopenAfterCleanExit(seg, ended, savedPath != "")
}

func (c *controller) reopenAfterCleanExit(seg *segment, ended, saved bool) {
	state, found, err := c.deps.findState()
	if err != nil || !found {
		c.game, c.ongoing, c.pending = GameNotRunning, nil, nil
		c.emitWaitingIfUnsaved(saved)
		return
	}
	c.preserveOngoingIfProven(seg, ended, state.Target.PID)
	c.game = targetGameState(state.Minimized)
	if c.noSpace || c.deps.now().Before(c.retryAt) {
		return
	}
	if state.Minimized {
		c.emit(stateWaiting, "Waiting for PUBG window to restore")
		return
	}
	if !c.startSegment(state.Target) {
		c.emitWaitingIfUnsaved(saved)
	}
}

func (c *controller) preserveOngoingIfProven(seg *segment, ended bool, pid uint32) {
	c.reconcileTargetPID(pid)
	if seg.match && !ended && c.pending == nil && pid == seg.target.PID {
		c.ongoing = &matchMeta{pid: seg.target.PID, key: seg.matchKey, mode: seg.mode, mapName: seg.mapName}
		return
	}
	c.ongoing = nil
}

func (c *controller) emitWaitingIfUnsaved(saved bool) {
	if !saved && !c.noSpace {
		c.emit(stateWaiting, "Waiting for PUBG")
	}
}

func (c *controller) startSegment(target gamewindow.Target) bool {
	c.runMaintain()
	if c.noSpace {
		return false
	}
	now := c.deps.now().UTC()
	stagePath, err := c.lib.Allocate(now)
	if err != nil {
		c.handleSpaceOrError(err, "Failed to allocate recording file")
		return false
	}
	w, err := c.deps.startWorker(c.cfg.RecorderPath, target, stagePath)
	if err != nil {
		_ = c.lib.Abandon(stagePath)
		c.noteFailure(sanitizedWorkerDetail(err, "Failed to start recorder"))
		return false
	}
	c.active = &segment{target: target, stagePath: stagePath, worker: w, startedAt: now}
	c.missCount = 0
	c.failBackoff = 0
	c.attachBoundMatch(target)
	return true
}

func (c *controller) attachBoundMatch(target gamewindow.Target) {
	var meta *matchMeta
	if c.pending != nil && c.pending.pid == target.PID {
		meta = c.pending
		c.pending = nil
		c.ongoing = nil
	} else if c.ongoing != nil && c.ongoing.pid == target.PID {
		meta = c.ongoing
		c.ongoing = nil
	}
	if meta != nil {
		c.promoteActive(matchsignal.Event{Kind: matchsignal.Started, Key: meta.key, Mode: meta.mode, Map: meta.mapName})
		return
	}
	c.pending, c.ongoing, c.game = nil, nil, GameLobby
	c.emit(stateRecording, "Buffering lobby")
}

func (c *controller) stopAndFinalize() bool {
	seg := c.active
	if seg == nil {
		return true
	}
	c.active = nil
	c.missCount = 0
	err := c.stopAndWait(seg)
	clean, audioWarn := workerExitOutcome(err)
	if !clean {
		_ = c.lib.Abandon(seg.stagePath)
		c.noteFailure(sanitizedWorkerDetail(err, "Recorder failed during stop"))
		return false
	}
	c.failBackoff = 0
	savedPath := c.publishCompletedSegment(seg, audioWarn)
	c.maintainAfterPublish(savedPath)
	return true
}

func (c *controller) stopAndWait(seg *segment) error {
	_ = seg.worker.Stop()
	timer := time.NewTimer(c.deps.stopTimeout)
	defer timer.Stop()
	select {
	case err := <-seg.worker.Done():
		return err
	case <-timer.C:
		_ = seg.worker.Kill()
		grace := time.NewTimer(c.deps.killGrace)
		defer grace.Stop()
		select {
		case err := <-seg.worker.Done():
			_ = err
		case <-grace.C:
		}
		return &workerError{class: "timeout"}
	}
}

func (c *controller) publishCompletedSegment(seg *segment, audioWarn bool) string {
	info, err := c.deps.statFile(seg.stagePath)
	if err != nil || info.Size() == 0 {
		_ = c.lib.Abandon(seg.stagePath)
		return ""
	}
	var matchID string
	if seg.match {
		matchID = pubgmatchid.FromReplayName(seg.matchKey)
	}
	var origin int64
	if worker, ok := seg.worker.(interface{ frameOriginUnixNano() int64 }); ok {
		origin = worker.frameOriginUnixNano()
	}
	published, err := c.lib.Publish(seg.stagePath, recordinglibrary.Info{
		Start:               seg.startedAt,
		Match:               seg.match,
		MatchID:             matchID,
		Mode:                seg.mode,
		Map:                 seg.mapName,
		FrameOriginUnixNano: origin,
	})
	if err != nil {
		c.handleSpaceOrError(err, "Failed to save recording")
		return ""
	}
	c.latest = published
	c.emitSaved(seg, audioWarn)
	return published
}

func (c *controller) maintainAfterPublish(published string) {
	if published == "" {
		c.runMaintain()
		return
	}
	c.nextMaintain = c.deps.now().Add(c.deps.maintainEvery)
	err := c.lib.MaintainKeeping(published)
	if err == nil {
		c.noSpace = false
		c.keptPath = ""
		return
	}
	if errors.Is(err, recordinglibrary.ErrNoSpace) {
		c.noSpace = true
		c.keptPath = published
		c.emit(stateError, "Recording quota or disk space full")
		return
	}
	c.emit(stateError, "Recording library maintenance failed")
}

func (c *controller) maybeMaintain() {
	if c.deps.now().Before(c.nextMaintain) {
		return
	}
	c.runMaintain()
}

func (c *controller) runMaintain() {
	c.nextMaintain = c.deps.now().Add(c.deps.maintainEvery)
	err := c.maintainCurrent()
	if err == nil {
		if c.noSpace {
			c.noSpace = false
			c.keptPath = ""
			c.emit(stateWaiting, "Waiting for PUBG")
		}
		return
	}
	if errors.Is(err, recordinglibrary.ErrNoSpace) {
		c.noSpace = true
		c.ongoing = nil
		if c.active != nil {
			c.stopForNoSpace()
		}
		c.emit(stateError, "Recording quota or disk space full")
		return
	}
	c.emit(stateError, "Recording library maintenance failed")
}

func (c *controller) stopForNoSpace() {
	seg := c.active
	if seg == nil {
		return
	}
	c.active = nil
	c.missCount = 0
	clean, audioWarn := workerExitOutcome(c.stopAndWait(seg))
	if !clean {
		_ = c.lib.Abandon(seg.stagePath)
		return
	}
	if published := c.publishCompletedSegment(seg, audioWarn); published != "" {
		c.keptPath = published
		_ = c.lib.MaintainKeeping(published)
	}
}

func (c *controller) shutdown() {
	c.ongoing, c.pending = nil, nil
	seg := c.active
	if seg == nil {
		return
	}
	c.active = nil
	c.missCount = 0
	clean, audioWarn := workerExitOutcome(c.stopAndWait(seg))
	if !clean {
		_ = c.lib.Abandon(seg.stagePath)
		return
	}
	_ = c.publishCompletedSegment(seg, audioWarn)
}
