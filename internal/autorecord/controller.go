package autorecord

import (
	"context"
	"errors"
	"os"
	"strings"
	"time"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

const (
	stateWaiting   = "waiting"
	stateRecording = "recording"
	stateSaved     = "saved"
	stateError     = "error"

	// Game state values reported on Status.Game.
	GameNotRunning = "not_running"
	GameMinimized  = "minimized"
	GameLobby      = "lobby"
	GameInMatch    = "in_match"

	defaultPollInterval   = 500 * time.Millisecond
	defaultMaintainEvery  = 30 * time.Second
	defaultStopTimeout    = 8 * time.Second
	defaultKillGrace      = 2 * time.Second
	defaultWindowMisses   = 4
	initialFailureBackoff = 2 * time.Second
	maxFailureBackoff     = 30 * time.Second
	maxSeenKeys           = 256
)

var (
	errInvalidConfig               = errors.New("autorecord: invalid configuration")
	_                libraryHandle = (*recordinglibrary.Library)(nil)
)

// Config configures automatic Steam PUBG match recording and library retention.
type Config struct {
	RecorderPath    string
	RecordingDir    string
	DemosDir        string
	CaptureSettings func() CaptureSettings
	MaxBytes        uint64
	ReserveBytes    uint64
}

// Status reports the current automatic recording lifecycle state for UI display.
type Status struct {
	State     string
	Detail    string
	Latest    string
	Game      string
	Match     bool
	Mode      string
	Map       string
	AudioWarn bool
}

type workerHandle interface {
	Done() <-chan error
	Stop() error
	Kill() error
}

type libraryHandle interface {
	Allocate(now time.Time) (string, error)
	Publish(stage string, info recordinglibrary.Info) (string, error)
	Abandon(stage string) error
	MaintainKeeping(path string) error
	Maintain() error
	Close() error
}

type signalPoller interface {
	Poll() ([]matchsignal.Event, error)
}

type controllerDeps struct {
	notify        func(Status)
	findState     func() (gamewindow.State, bool, error)
	openLibrary   func(recordinglibrary.Options) (libraryHandle, error)
	newSignals    func(root string) signalPoller
	startWorker   func(recorderPath string, target gamewindow.Target, output string) (workerHandle, error)
	statFile      func(path string) (os.FileInfo, error)
	now           func() time.Time
	pollInterval  time.Duration
	maintainEvery time.Duration
	stopTimeout   time.Duration
	killGrace     time.Duration
	windowMisses  int
}

type segment struct {
	target    gamewindow.Target
	stagePath string
	worker    workerHandle
	startedAt time.Time
	match     bool
	matchKey  string
	mode      string
	mapName   string
}

type matchMeta struct {
	pid     uint32
	key     string
	mode    string
	mapName string
}

type controller struct {
	cfg          Config
	deps         controllerDeps
	lib          libraryHandle
	signals      signalPoller
	active       *segment
	ongoing      *matchMeta
	pending      *matchMeta
	seen         seenTracker
	latest       string
	game         string
	lastStatus   Status
	hasStatus    bool
	missCount    int
	failBackoff  time.Duration
	retryAt      time.Time
	nextMaintain time.Time
	noSpace      bool
	keptPath     string
}

func runController(ctx context.Context, cfg Config, deps controllerDeps) error {
	ctrl := newController(cfg, normalizeDeps(deps))
	if err := ctrl.init(); err != nil {
		return err
	}
	defer func() { _ = ctrl.lib.Close() }()
	return ctrl.run(ctx)
}

func normalizeDeps(d controllerDeps) controllerDeps {
	if d.statFile == nil {
		d.statFile = os.Stat
	}
	if d.now == nil {
		d.now = time.Now
	}
	if d.pollInterval <= 0 {
		d.pollInterval = defaultPollInterval
	}
	if d.maintainEvery <= 0 {
		d.maintainEvery = defaultMaintainEvery
	}
	if d.stopTimeout <= 0 {
		d.stopTimeout = defaultStopTimeout
	}
	if d.killGrace <= 0 {
		d.killGrace = defaultKillGrace
	}
	if d.windowMisses <= 0 {
		d.windowMisses = defaultWindowMisses
	}
	return d
}

func newController(cfg Config, deps controllerDeps) *controller {
	return &controller{cfg: cfg, deps: deps, seen: newSeenTracker()}
}

func (c *controller) init() error {
	if strings.TrimSpace(c.cfg.RecorderPath) == "" || strings.TrimSpace(c.cfg.RecordingDir) == "" {
		c.emit(stateError, "Recorder path and recording directory are required")
		return errInvalidConfig
	}
	lib, err := c.deps.openLibrary(recordinglibrary.Options{
		Root:         c.cfg.RecordingDir,
		MaxBytes:     c.cfg.MaxBytes,
		ReserveBytes: c.cfg.ReserveBytes,
	})
	if err != nil {
		c.emit(stateError, "Failed to open recording library")
		return err
	}
	c.lib = lib
	if strings.TrimSpace(c.cfg.DemosDir) != "" && c.deps.newSignals != nil {
		c.signals = c.deps.newSignals(c.cfg.DemosDir)
	}
	c.game = GameNotRunning
	c.nextMaintain = c.deps.now()
	c.runMaintain()
	if !c.noSpace {
		c.emit(stateWaiting, "Waiting for PUBG")
	}
	return nil
}

func (c *controller) run(ctx context.Context) error {
	if ctx.Err() != nil {
		return nil
	}
	ticker := time.NewTicker(c.deps.pollInterval)
	defer ticker.Stop()
	c.step(ctx)
	for c.waitNext(ctx, ticker.C) {
	}
	return nil
}

func (c *controller) waitNext(ctx context.Context, ticks <-chan time.Time) bool {
	if ctx.Err() != nil {
		c.shutdown()
		return false
	}
	if c.active == nil {
		select {
		case <-ctx.Done():
			return false
		case <-ticks:
			c.step(ctx)
			return true
		}
	}
	select {
	case <-ctx.Done():
		c.shutdown()
		return false
	case err := <-c.active.worker.Done():
		c.handleWorkerDone(err)
		return true
	case <-ticks:
		c.step(ctx)
		return true
	}
}

func (c *controller) step(ctx context.Context) {
	if ctx.Err() != nil {
		return
	}
	c.maybeMaintain()
	if c.active == nil {
		c.stepWaiting(ctx)
		return
	}
	c.stepActive(ctx)
}

func (c *controller) stepWaiting(ctx context.Context) {
	state, found, err := c.deps.findState()
	if err != nil {
		c.noteFailure("Window discovery failed")
		return
	}
	if !found {
		c.handleNoTargetWaiting()
		return
	}
	c.handleTargetWaiting(ctx, state)
}

func (c *controller) handleNoTargetWaiting() {
	c.failBackoff = 0
	c.game = GameNotRunning
	c.tickMissingTarget()
	if c.lastStatus.State != stateSaved && !c.noSpace {
		c.emit(stateWaiting, "Waiting for PUBG")
	} else if c.lastStatus.Game != GameNotRunning {
		c.emit(c.lastStatus.State, c.lastStatus.Detail)
	}
}

func (c *controller) handleTargetWaiting(ctx context.Context, state gamewindow.State) {
	c.reconcileTargetPID(state.Target.PID)
	c.pollPendingSignals(state.Target.PID)
	if c.noSpace || c.deps.now().Before(c.retryAt) {
		c.game = targetGameState(state.Minimized)
		return
	}
	if state.Minimized {
		c.game = GameMinimized
		c.emit(stateWaiting, "Waiting for PUBG window to restore")
		return
	}
	c.game = GameLobby
	if c.startSegment(state.Target) {
		c.handleSignals(ctx)
	}
}

func (c *controller) stepActive(ctx context.Context) {
	c.checkActiveTarget()
	if c.active != nil {
		c.handleSignals(ctx)
	}
}
