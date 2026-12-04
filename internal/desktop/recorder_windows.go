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
)

const (
	probeTimeout = 500 * time.Millisecond
	startTimeout = 5 * time.Second
	retryDelay   = 150 * time.Millisecond
)

var errIncompatible = errors.New("incompatible recorder")

func connectRecorder(pipe string) (recorderclient.StatusResult, error) {
	result, err := probe(pipe)
	if err == nil {
		return result, nil
	}
	var remote *recorderclient.RemoteError
	if errors.As(err, &remote) || errors.Is(err, errIncompatible) {
		return result, err
	}
	startErr := startRecorder(pipe)
	deadline := time.Now().Add(startTimeout)
	for time.Now().Before(deadline) {
		result, err = probe(pipe)
		if err == nil {
			return result, nil
		}
		time.Sleep(retryDelay)
	}
	if startErr != nil {
		return result, startErr
	}
	return result, err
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
