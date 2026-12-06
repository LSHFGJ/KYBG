//go:build windows

package desktop

import (
	"context"
	"errors"
	"os"
	"os/exec"
	"strconv"
	"sync"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
)

type reviewPlayer struct {
	operation sync.Mutex
	mu        sync.Mutex
	cancel    context.CancelFunc
	done      chan struct{}
}

var errReviewPlayback = errors.New("could not start review playback")

func (p *reviewPlayer) start(ctx context.Context, seek matchreview.Seek, failed func()) error {
	p.operation.Lock()
	defer p.operation.Unlock()
	p.stopPrevious()
	if ctx.Err() != nil {
		return ctx.Err()
	}
	if seek.Position < 0 {
		return errReviewPlayback
	}
	exe, err := os.Executable()
	if err != nil {
		return errReviewPlayback
	}
	playerCtx, cancel := context.WithCancel(ctx)
	cmd := exec.CommandContext(playerCtx, exe, "--review-play", seek.Path, "--review-offset-ms", strconv.FormatInt(seek.Position.Milliseconds(), 10))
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
