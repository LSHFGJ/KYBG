//go:build windows

package smoke

import (
	"context"
	"encoding/json"
	"errors"
	"net"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recorderclient"
	"github.com/Microsoft/go-winio"
)

const (
	boundedClientTimeout = 4 * time.Second
	pipeCleanupTimeout   = 300 * time.Millisecond
)

func dialRawPipe(ctx context.Context, leaf string) (net.Conn, error) {
	return winio.DialPipeContext(ctx, `\\.\pipe\`+leaf)
}

func rawPipeRoundTrip(t *testing.T, conn net.Conn, payload []byte) rpcResponse {
	t.Helper()
	if err := conn.SetDeadline(time.Now().Add(boundedClientTimeout)); err != nil {
		t.Fatalf("set pipe deadline: %v", err)
	}
	if err := writeFrame(conn, payload); err != nil {
		t.Fatalf("write raw pipe frame: %v", err)
	}
	raw, err := readFrame(conn)
	if err != nil {
		t.Fatalf("read raw pipe frame: %v", err)
	}
	return decodeResponse(t, raw)
}

func expectConnClosed(t *testing.T, conn net.Conn) {
	t.Helper()
	if err := conn.SetReadDeadline(time.Now().Add(boundedClientTimeout)); err != nil {
		t.Fatalf("set pipe read deadline: %v", err)
	}
	var buf [64]byte
	n, err := conn.Read(buf[:])
	if n > 0 {
		t.Fatalf("expected closed pipe after framing error, got %d bytes", n)
	}
	if err == nil {
		t.Fatalf("expected read error/EOF after framing error")
	}
}

func verifyRawPipeProtocolErrors(t *testing.T, ctx context.Context, leaf string) {
	t.Helper()
	conn, err := dialRawPipe(ctx, leaf)
	if err != nil {
		t.Fatalf("dial raw pipe for protocol errors: %v", err)
	}
	defer func() { _ = conn.Close() }()

	badVerReq, _ := json.Marshal(rpcRequest{Version: 2, ID: "pipe-ver-1", Method: "hello"})
	verResp := rawPipeRoundTrip(t, conn, badVerReq)
	assertEchoedID(t, verResp, "pipe-ver-1")
	assertErrorResp(t, verResp, errCodeUnsupportedVersion)

	unkReq, _ := json.Marshal(rpcRequest{Version: 1, ID: "pipe-unk-1", Method: "unknown_op"})
	unkResp := rawPipeRoundTrip(t, conn, unkReq)
	assertEchoedID(t, unkResp, "pipe-unk-1")
	assertErrorResp(t, unkResp, errCodeUnknownMethod)

	badJSONResp := rawPipeRoundTrip(t, conn, []byte("{not-json"))
	assertNullID(t, badJSONResp)
	assertErrorResp(t, badJSONResp, errCodeInvalidRequest)
}

func verifyRawPipeOversizedFrame(t *testing.T, ctx context.Context, leaf string) {
	t.Helper()
	conn, err := dialRawPipe(ctx, leaf)
	if err != nil {
		t.Fatalf("dial raw pipe for framing error: %v", err)
	}
	defer func() { _ = conn.Close() }()

	if err := conn.SetWriteDeadline(time.Now().Add(boundedClientTimeout)); err != nil {
		t.Fatalf("set pipe write deadline: %v", err)
	}
	if err := writeRawLength(conn, maxFrameSize+1); err != nil {
		t.Fatalf("write oversized pipe length header: %v", err)
	}
	expectConnClosed(t, conn)
}

func waitForPipeHello(t *testing.T, ctx context.Context, proc *pipeServerProc) recorderclient.HelloResult {
	t.Helper()
	ticker := time.NewTicker(pipePollInterval)
	defer ticker.Stop()

	var lastErr error
	for {
		res, err := recorderclient.Hello(ctx, proc.leaf)
		if err == nil {
			return res
		}
		var remoteErr *recorderclient.RemoteError
		if errors.As(err, &remoteErr) {
			t.Fatalf("unexpected remote error on Hello: %v", err)
		}
		lastErr = err
		select {
		case exitErr := <-proc.exited:
			t.Fatalf("pipe server exited early (%v); stderr: %s", exitErr, proc.stderr.String())
		case <-ctx.Done():
			t.Fatalf("timed out dialing synthetic pipe (last err: %v); stderr: %s", lastErr, proc.stderr.String())
		case <-ticker.C:
		}
	}
}

func verifyProductionHello(t *testing.T, res recorderclient.HelloResult) {
	t.Helper()
	if res.Major != 1 || res.Minor != 0 {
		t.Fatalf("unexpected hello version: %d.%d", res.Major, res.Minor)
	}
	if !hasString(res.Capabilities, "status") {
		t.Fatalf("hello capabilities missing status: %v", res.Capabilities)
	}
}

func verifyProductionStatus(t *testing.T, ctx context.Context, leaf string) {
	t.Helper()
	res, err := recorderclient.Status(ctx, leaf)
	if err != nil {
		t.Fatalf("production client Status failed: %v", err)
	}
	if res.State != "idle" {
		t.Fatalf("unexpected status state: got %q, want %q", res.State, "idle")
	}
	if res.SessionID != nil {
		t.Fatalf("expected nil sessionId, got %q", *res.SessionID)
	}
}

func verifyPipeCleanedUp(t *testing.T, leaf string) {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), pipeCleanupTimeout)
	defer cancel()
	conn, err := dialRawPipe(ctx, leaf)
	if err == nil {
		_ = conn.Close()
		t.Fatalf("synthetic named pipe still accepted connections after server exit")
	}
}
