//go:build windows

package desktop

import (
	"context"
	"errors"
	"os"
	"os/exec"
	"strconv"
	"sync"
	"time"
)

type reviewPlayer struct {
	operation sync.Mutex
	mu        sync.Mutex
	cancel    context.CancelFunc
	done      chan struct{}
}

var errReviewPlayback = errors.New("could not start review playback")

type reviewPlaybackTarget struct {
	id, root string
	position time.Duration
}

func reviewPlayerArgs(target reviewPlaybackTarget) []string {
	return []string{"--review-recording", target.id, "--recordings-dir", target.root,
		"--review-offset-ms", strconv.FormatInt(target.position.Milliseconds(), 10)}
}

func (p *reviewPlayer) start(ctx context.Context, target reviewPlaybackTarget, failed func()) error {
	p.operation.Lock()
	defer p.operation.Unlock()
	p.stopPrevious()
	if ctx.Err() != nil {
		return ctx.Err()
	}
	if target.position < 0 || target.id == "" || target.root == "" {
		return errReviewPlayback
	}
	exe, err := os.Executable()
	if err != nil {
		return errReviewPlayback
	}
	playerCtx, cancel := context.WithCancel(ctx)
	cmd := exec.CommandContext(playerCtx, exe, reviewPlayerArgs(target)...)
	if err := cmd.Start(); err != nil {
		cancel()
		return errReviewPlayback
	}
	done := make(chan struct{})
	p.mu.Lock()
	p.cancel, p.done = cancel, done
	p.mu.Unlock()
	go p.wait(playerCtx, cancel, cmd, done, failed)
	return nil
}

func (p *reviewPlayer) stopPrevious() {
	p.mu.Lock()
	cancel, done := p.cancel, p.done
	p.mu.Unlock()
	if cancel != nil {
		cancel()
		<-done
	}
}

func (p *reviewPlayer) stop() {
	p.operation.Lock()
	defer p.operation.Unlock()
	p.stopPrevious()
}

func (p *reviewPlayer) wait(ctx context.Context, cancel context.CancelFunc, cmd *exec.Cmd, done chan struct{}, failed func()) {
	err := cmd.Wait()
	unexpected := err != nil && ctx.Err() == nil
	cancel()
	p.mu.Lock()
	if p.done == done {
		p.cancel, p.done = nil, nil
	}
	p.mu.Unlock()
	close(done)
	if unexpected {
		failed()
	}
}
