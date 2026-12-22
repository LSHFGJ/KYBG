//go:build windows

package desktop

import (
	"context"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recorderclient"
	"golang.org/x/sys/windows"
)

const (
	probeTimeout         = 500 * time.Millisecond
	startTimeout         = 5 * time.Second
	retryDelay           = 150 * time.Millisecond
	recorderRefreshDelay = 5 * time.Second
	recorderRestartDelay = 30 * time.Second
)

var (
	errIncompatible    = errors.New("incompatible recorder")
	errInvalidPipe     = errors.New("invalid pipe name")
	errRecorderMissing = errors.New("recorder missing")
	errRecorderStart   = errors.New("recorder failed to start")
)

func connectRecorder(ctx context.Context, pipe string, allowStart bool) (recorderclient.StatusResult, error) {
	if pipe != "" && !recorderclient.ValidPipeName(pipe) {
		return recorderclient.StatusResult{}, errInvalidPipe
	}
	result, err := probe(ctx, pipe)
	if !allowStart || !errors.Is(err, windows.ERROR_FILE_NOT_FOUND) || ctx.Err() != nil {
		return result, err
	}
	if startErr := startRecorder(pipe); startErr != nil {
		return afterStartFailure(ctx, pipe, startErr)
	}
	startCtx, cancel := context.WithTimeout(ctx, startTimeout)
	defer cancel()
	for isTransient(err) && sleepContext(startCtx, retryDelay) {
		result, err = probe(startCtx, pipe)
	}
	return result, err
}

func sleepContext(ctx context.Context, d time.Duration) bool {
	timer := time.NewTimer(d)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-timer.C:
		return true
	}
}

func isTransient(err error) bool {
	return errors.Is(err, windows.ERROR_FILE_NOT_FOUND) || errors.Is(err, context.DeadlineExceeded)
}

func afterStartFailure(ctx context.Context, pipe string, startErr error) (recorderclient.StatusResult, error) {
	result, err := probe(ctx, pipe)
	if err == nil {
		return result, nil
	}
	if errors.Is(startErr, os.ErrNotExist) {
		return result, errRecorderMissing
	}
	return result, errRecorderStart
}

func probe(ctx context.Context, pipe string) (recorderclient.StatusResult, error) {
	probeCtx, cancel := context.WithTimeout(ctx, probeTimeout)
	defer cancel()
	hello, err := recorderclient.Hello(probeCtx, pipe)
	if err != nil {
		return recorderclient.StatusResult{}, err
	}
	if hello.Major != 1 || !hasStatus(hello.Capabilities) {
		return recorderclient.StatusResult{}, errIncompatible
	}
	return recorderclient.Status(probeCtx, pipe)
}

func hasStatus(capabilities []string) bool {
	for _, capability := range capabilities {
		if capability == "status" {
			return true
		}
	}
	return false
}

func recorderCommand(exePath, pipe string) *exec.Cmd {
	args := []string{}
	if pipe != "" {
		args = append(args, "--pipe-name", pipe)
	}
	cmd := exec.Command(filepath.Join(filepath.Dir(exePath), "kybg-recorder.exe"), args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{
		HideWindow:    true,
		CreationFlags: windows.CREATE_NO_WINDOW,
	}
	return cmd
}

func startRecorder(pipe string) error {
	path, err := os.Executable()
	if err != nil {
		return err
	}
	cmd := recorderCommand(path, pipe)
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}
