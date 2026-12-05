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
	probeTimeout = 500 * time.Millisecond
	startTimeout = 5 * time.Second
	retryDelay   = 150 * time.Millisecond
)

var (
	errIncompatible    = errors.New("incompatible recorder")
	errInvalidPipe     = errors.New("invalid pipe name")
	errRecorderMissing = errors.New("recorder missing")
	errRecorderStart   = errors.New("recorder failed to start")
)

func connectRecorder(pipe string) (recorderclient.StatusResult, error) {
	if pipe != "" && !recorderclient.ValidPipeName(pipe) {
		return recorderclient.StatusResult{}, errInvalidPipe
	}
	deadline := time.Now().Add(startTimeout)
	started := false
	var result recorderclient.StatusResult
	var err error
	for time.Now().Before(deadline) {
		result, err = probe(pipe)
		if err == nil {
			return result, nil
		}
		if !isTransient(err) {
			return result, err
		}
		if errors.Is(err, windows.ERROR_FILE_NOT_FOUND) && !started {
			started = true
			if startErr := startRecorder(pipe); startErr != nil {
				return afterStartFailure(pipe, startErr)
			}
		}
		time.Sleep(retryDelay)
	}
	return result, err
}

func isTransient(err error) bool {
	return errors.Is(err, windows.ERROR_FILE_NOT_FOUND) || errors.Is(err, context.DeadlineExceeded)
}

func afterStartFailure(pipe string, startErr error) (recorderclient.StatusResult, error) {
	result, err := probe(pipe)
	if err == nil {
		return result, nil
	}
	if errors.Is(startErr, os.ErrNotExist) {
		return result, errRecorderMissing
	}
	return result, errRecorderStart
}

func probe(pipe string) (recorderclient.StatusResult, error) {
	ctx, cancel := context.WithTimeout(context.Background(), probeTimeout)
	defer cancel()
	hello, err := recorderclient.Hello(ctx, pipe)
	if err != nil {
		return recorderclient.StatusResult{}, err
	}
	if hello.Major != 1 || !hasStatus(hello.Capabilities) {
		return recorderclient.StatusResult{}, errIncompatible
	}
	return recorderclient.Status(ctx, pipe)
}

func hasStatus(capabilities []string) bool {
	for _, capability := range capabilities {
		if capability == "status" {
			return true
		}
	}
	return false
}

func startRecorder(pipe string) error {
	path, err := os.Executable()
	if err != nil {
		return err
	}
	args := []string{}
	if pipe != "" {
		args = append(args, "--pipe-name", pipe)
	}
	cmd := exec.Command(filepath.Join(filepath.Dir(path), "kybg-recorder.exe"), args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if err := cmd.Start(); err != nil {
		return err
	}
	return cmd.Process.Release()
}
