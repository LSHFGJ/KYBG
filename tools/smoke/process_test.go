package smoke

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"
)

const (
	envRecorderBin  = "KYBG_RECORDER_BIN"
	envDesktopBin   = "KYBG_DESKTOP_BIN"
	maxStderrBytes  = 16 * 1024
	cleanupWaitTime = 2 * time.Second
)

var stdioArgs = []string{"--stdio"}

type cappedBuffer struct {
	mu  sync.Mutex
	buf bytes.Buffer
}

func (b *cappedBuffer) Write(p []byte) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	rem := maxStderrBytes - b.buf.Len()
	if rem > 0 {
		chunk := p
		if len(chunk) > rem {
			chunk = chunk[:rem]
		}
		_, _ = b.buf.Write(chunk)
	}
	return len(p), nil
}

func (b *cappedBuffer) String() string {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.buf.String()
}

func validateBinPath(bin string) error {
	info, err := os.Stat(bin)
	if err != nil {
		if os.IsNotExist(err) {
			return errors.New("configured executable does not exist")
		}
		return errors.New("configured executable is not accessible")
	}
	if info.IsDir() {
		return errors.New("configured executable is a directory")
	}
	if runtime.GOOS != "windows" && info.Mode()&0o111 == 0 {
		return errors.New("configured file is not executable")
	}
	return nil
}

func requireRecorderBin(t *testing.T) string {
	t.Helper()
	bin := strings.TrimSpace(os.Getenv(envRecorderBin))
	if bin == "" {
		t.Skipf("%s is not set; skipping recorder integration test", envRecorderBin)
	}
	if err := validateBinPath(bin); err != nil {
		t.Fatalf("%s is invalid: %v", envRecorderBin, err)
	}
	return bin
}

func optionalDesktopBin(t *testing.T) string {
	t.Helper()
	bin := strings.TrimSpace(os.Getenv(envDesktopBin))
	if bin == "" {
		return ""
	}
	if err := validateBinPath(bin); err != nil {
		t.Fatalf("%s is invalid: %v", envDesktopBin, err)
	}
	return bin
}

func validateEnvBin(t *testing.T, envName string) {
	t.Helper()
	if bin := strings.TrimSpace(os.Getenv(envName)); bin != "" {
		if err := validateBinPath(bin); err != nil {
			t.Fatalf("%s is invalid: %v", envName, err)
		}
	}
}

func TestConfiguredExecutableValidation(t *testing.T) {
	dir := t.TempDir()
	if err := validateBinPath(filepath.Join(dir, "missing-bin")); err == nil {
		t.Fatalf("expected error for missing executable path")
	}
	if err := validateBinPath(dir); err == nil {
		t.Fatalf("expected error for directory executable path")
	}
	execFile := filepath.Join(dir, "fake-bin")
	if err := os.WriteFile(execFile, []byte("stub"), 0o600); err != nil {
		t.Fatalf("write temp file: %v", err)
	}
	if runtime.GOOS != "windows" && validateBinPath(execFile) == nil {
		t.Fatalf("expected error for non-executable file")
	}
	if err := os.Chmod(execFile, 0o755); err != nil {
		t.Fatalf("chmod temp file: %v", err)
	}
	if err := validateBinPath(execFile); err != nil {
		t.Fatalf("expected valid executable file to pass: %v", err)
	}
	for _, envName := range []string{envRecorderBin, envDesktopBin} {
		validateEnvBin(t, envName)
	}
}

type stdioSession struct {
	ctx    context.Context
	cmd    *exec.Cmd
	stdin  io.WriteCloser
	stdout io.ReadCloser
	stderr *cappedBuffer
	exited chan error
	once   sync.Once
}

func startStdioSession(t *testing.T, ctx context.Context, bin string) *stdioSession {
	t.Helper()
	cmd := exec.CommandContext(ctx, bin, stdioArgs...)
	stderr := &cappedBuffer{}
	cmd.Stderr = stderr

	stdin, err := cmd.StdinPipe()
	if err != nil {
		t.Fatalf("open stdin pipe: %v", err)
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		_ = stdin.Close()
		t.Fatalf("open stdout pipe: %v", err)
	}
	if err := cmd.Start(); err != nil {
		_ = stdin.Close()
		_ = stdout.Close()
		t.Fatalf("start recorder stdio process: %v", err)
	}

	sess := &stdioSession{
		ctx:    ctx,
		cmd:    cmd,
		stdin:  stdin,
		stdout: stdout,
		stderr: stderr,
		exited: make(chan error, 1),
	}
	go func() { sess.exited <- cmd.Wait() }()
	t.Cleanup(sess.close)
	return sess
}

func (s *stdioSession) request(t *testing.T, payload any) rpcResponse {
	t.Helper()
	data, err := json.Marshal(payload)
	if err != nil {
		t.Fatalf("marshal request: %v", err)
	}
	return s.rawRequest(t, data)
}

func (s *stdioSession) rawRequest(t *testing.T, data []byte) rpcResponse {
	t.Helper()
	if err := writeFrame(s.stdin, data); err != nil {
		t.Fatalf("write frame: %v (stderr: %s)", err, s.stderr.String())
	}
	type result struct {
		raw []byte
		err error
	}
	ch := make(chan result, 1)
	go func() {
		raw, err := readFrame(s.stdout)
		ch <- result{raw: raw, err: err}
	}()

	select {
	case res := <-ch:
		if res.err != nil {
			t.Fatalf("read response frame: %v (stderr: %s)", res.err, s.stderr.String())
		}
		return decodeResponse(t, res.raw)
	case <-s.ctx.Done():
		t.Fatalf("timed out waiting for response: %v (stderr: %s)", s.ctx.Err(), s.stderr.String())
		return rpcResponse{}
	}
}

func (s *stdioSession) expectClosed(t *testing.T) {
	t.Helper()
	type readOutcome struct {
		n   int
		err error
	}
	ch := make(chan readOutcome, 1)
	go func() {
		var buf [64]byte
		n, err := s.stdout.Read(buf[:])
		ch <- readOutcome{n: n, err: err}
	}()

	select {
	case out := <-ch:
		if out.n > 0 {
			t.Fatalf("expected closed connection on framing error, received %d bytes", out.n)
		}
		if out.err == nil {
			t.Fatalf("expected read error/EOF on closed connection")
		}
	case <-s.ctx.Done():
		t.Fatalf("timed out waiting for connection close: %v (stderr: %s)", s.ctx.Err(), s.stderr.String())
	}
}

func (s *stdioSession) close() {
	s.once.Do(func() {
		if s.stdin != nil {
			_ = s.stdin.Close()
		}
		killAndWait(s.cmd.Process, s.exited)
	})
}

func killAndWait(proc *os.Process, exited <-chan error) {
	select {
	case waitErr := <-exited:
		_ = waitErr
		return
	default:
	}
	if proc != nil {
		_ = proc.Kill()
	}
	timer := time.NewTimer(cleanupWaitTime)
	defer timer.Stop()
	select {
	case waitErr := <-exited:
		_ = waitErr
	case <-timer.C:
	}
}
