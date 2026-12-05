//go:build windows

package smoke

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"sync"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recorderclient"
)

const (
	pipePollInterval = 50 * time.Millisecond
	pipeTestTimeout  = 25 * time.Second
)

type pipeServerSpec struct {
	bin  string
	leaf string
}

type pipeServerProc struct {
	leaf   string
	cmd    *exec.Cmd
	stderr *cappedBuffer
	exited chan error
	once   sync.Once
}

func uniquePipeLeaf() string {
	return fmt.Sprintf("kybg-smoke-%d-%d", os.Getpid(), time.Now().UnixNano())
}

func desktopStatusArgs(leaf string) []string {
	return []string{"--status", "--pipe-name", leaf}
}

func startPipeServer(t *testing.T, ctx context.Context, spec pipeServerSpec) *pipeServerProc {
	t.Helper()
	cmd := exec.CommandContext(ctx, spec.bin, "--pipe-name", spec.leaf)
	stderr := &cappedBuffer{}
	cmd.Stderr = stderr
	if err := cmd.Start(); err != nil {
		t.Fatalf("start pipe server: %v", err)
	}

	proc := &pipeServerProc{
		leaf:   spec.leaf,
		cmd:    cmd,
		stderr: stderr,
		exited: make(chan error, 1),
	}
	go func() { proc.exited <- cmd.Wait() }()
	t.Cleanup(proc.close)
	return proc
}

func (p *pipeServerProc) close() {
	p.once.Do(func() {
		killAndWait(p.cmd.Process, p.exited)
	})
}

func verifyStalledClientDoesNotBlock(t *testing.T, ctx context.Context, leaf string) {
	t.Helper()
	stalledConn, err := dialRawPipe(ctx, leaf)
	if err != nil {
		t.Fatalf("dial stalled pipe client: %v", err)
	}
	defer func() { _ = stalledConn.Close() }()

	boundedCtx, cancel := context.WithTimeout(ctx, boundedClientTimeout)
	defer cancel()

	helloRes, err := recorderclient.Hello(boundedCtx, leaf)
	if err != nil {
		t.Fatalf("second client Hello blocked or failed while stalled client held: %v", err)
	}
	verifyProductionHello(t, helloRes)
	verifyProductionStatus(t, boundedCtx, leaf)
}

func runDesktopStatusOnce(t *testing.T, ctx context.Context, spec pipeServerSpec) {
	t.Helper()
	runCtx, cancel := context.WithTimeout(ctx, boundedClientTimeout)
	defer cancel()

	cmd := exec.CommandContext(runCtx, spec.bin, desktopStatusArgs(spec.leaf)...)
	out, err := cmd.CombinedOutput()
	if err != nil {
		t.Fatalf("desktop CLI --status failed (%v): %s", err, string(out))
	}
	var res statusResult
	if err := json.Unmarshal(bytes.TrimSpace(out), &res); err != nil {
		t.Fatalf("unmarshal desktop CLI --status output %q: %v", string(out), err)
	}
	if res.State != "idle" {
		t.Fatalf("unexpected desktop CLI status state: got %q, want %q", res.State, "idle")
	}
	if !bytes.Equal(bytes.TrimSpace(res.SessionID), []byte("null")) {
		t.Fatalf("unexpected desktop CLI sessionId: got %s, want null", string(res.SessionID))
	}
}

func TestWindowsNamedPipeServer(t *testing.T) {
	desktopBin := optionalDesktopBin(t)
	bin := requireRecorderBin(t)
	ctx, cancel := context.WithTimeout(context.Background(), pipeTestTimeout)
	defer cancel()

	leaf := uniquePipeLeaf()
	proc := startPipeServer(t, ctx, pipeServerSpec{bin: bin, leaf: leaf})

	firstHello := waitForPipeHello(t, ctx, proc)
	verifyProductionHello(t, firstHello)
	verifyProductionStatus(t, ctx, leaf)

	t.Run("stalled_client_does_not_block", func(t *testing.T) {
		verifyStalledClientDoesNotBlock(t, ctx, leaf)
	})
	t.Run("raw_pipe_protocol_errors", func(t *testing.T) {
		verifyRawPipeProtocolErrors(t, ctx, leaf)
	})
	t.Run("raw_pipe_oversized_frame", func(t *testing.T) {
		verifyRawPipeOversizedFrame(t, ctx, leaf)
	})
	t.Run("production_client_reconnect", func(t *testing.T) {
		res, err := recorderclient.Hello(ctx, leaf)
		if err != nil {
			t.Fatalf("reconnect Hello failed: %v", err)
		}
		verifyProductionHello(t, res)
		verifyProductionStatus(t, ctx, leaf)
	})
	t.Run("desktop_client_close_and_restart", func(t *testing.T) {
		if desktopBin == "" {
			t.Skipf("%s is not set; skipping desktop CLI --status check", envDesktopBin)
		}
		spec := pipeServerSpec{bin: desktopBin, leaf: leaf}
		runDesktopStatusOnce(t, ctx, spec)
		runDesktopStatusOnce(t, ctx, spec)
	})

	proc.close()
	verifyPipeCleanedUp(t, leaf)
}
