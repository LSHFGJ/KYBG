//go:build windows

package autorecord

import (
	"errors"
	"os"
	"os/exec"
	"strconv"
	"sync"
	"syscall"

	"github.com/LSHFGJ/KYBG/internal/gamewindow"
	"golang.org/x/sys/windows"
)

type worker struct {
	Done     <-chan error
	cmd      *exec.Cmd
	input    *os.File
	stderr   *stderrMarkerWriter
	stopOnce sync.Once
	stopErr  error
}

type workerTarget struct {
	window   gamewindow.Target
	output   string
	settings CaptureSettings
}

func startWorker(path string, target workerTarget) (*worker, error) {
	if err := target.settings.Validate(); err != nil {
		return nil, err
	}
	reader, writer, err := os.Pipe()
	if err != nil {
		return nil, &workerError{class: "pipe"}
	}
	stderr := &stderrMarkerWriter{}
	cmd := exec.Command(path, target.args()...)
	cmd.Stdin = reader
	cmd.Stderr = stderr
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: windows.CREATE_NO_WINDOW}
	if err := cmd.Start(); err != nil {
		_ = reader.Close()
		_ = writer.Close()
		return nil, classifyStartError(err)
	}
	_ = reader.Close()
	done := make(chan error, 1)
	w := &worker{Done: done, cmd: cmd, input: writer, stderr: stderr}
	go w.wait(cmd, done)
	return w, nil
}

func (t workerTarget) args() []string {
	return []string{
		"record",
		"--window", strconv.FormatUint(uint64(t.window.HWND), 10),
		"--pid", strconv.FormatUint(uint64(t.window.PID), 10),
		"--output", t.output, "--until-stop",
		"--color", string(t.settings.Color), "--size", t.settings.Size,
		"--fps", strconv.FormatUint(uint64(t.settings.FPS), 10),
		"--bitrate-mbps", strconv.FormatUint(uint64(t.settings.BitrateMbps), 10),
	}
}

func (w *worker) wait(cmd *exec.Cmd, done chan<- error) {
	err := cmd.Wait()
	w.stderr.finish()
	_ = w.Stop()
	switch {
	case err != nil:
		err = classifyProcessWaitError(err)
	case w.stderr != nil && w.stderr.matched():
		err = errAudioInterrupted
	}
	done <- err
	close(done)
}

func (w *worker) Stop() error {
	w.stopOnce.Do(func() {
		if w.input.Close() != nil {
			w.stopErr = &workerError{class: "stop"}
		}
	})
	return w.stopErr
}

func (w *worker) Kill() error {
	if w.cmd == nil || w.cmd.Process == nil {
		return nil
	}
	err := w.cmd.Process.Kill()
	if errors.Is(err, os.ErrProcessDone) {
		return nil
	}
	return err
}
