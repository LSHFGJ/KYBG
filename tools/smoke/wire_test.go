package smoke

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"strings"
	"testing"
	"time"
	"unicode/utf8"
)

const (
	maxFrameSize    = 65536
	protocolVersion = 1
	defaultTimeout  = 10 * time.Second

	errCodeUnsupportedVersion = "unsupported_version"
	errCodeInvalidRequest     = "invalid_request"
	errCodeUnknownMethod      = "unknown_method"
)

type rpcRequest struct {
	Version int    `json:"version"`
	ID      string `json:"id,omitempty"`
	Method  string `json:"method,omitempty"`
}

type rpcError struct {
	Code    string `json:"code"`
	Message string `json:"message"`
}

type rpcResponse struct {
	Version int             `json:"version"`
	ID      json.RawMessage `json:"id"`
	Result  json.RawMessage `json:"result"`
	Error   *rpcError       `json:"error"`
}

type helloResult struct {
	Major        int      `json:"major"`
	Minor        int      `json:"minor"`
	Capabilities []string `json:"capabilities"`
}

type statusResult struct {
	State     string          `json:"state"`
	SessionID json.RawMessage `json:"sessionId"`
}

func writeFrame(w io.Writer, payload []byte) error {
	if len(payload) == 0 || len(payload) > maxFrameSize {
		return fmt.Errorf("invalid outbound payload size: %d", len(payload))
	}
	frame := make([]byte, 4+len(payload))
	binary.LittleEndian.PutUint32(frame[:4], uint32(len(payload)))
	copy(frame[4:], payload)
	_, err := w.Write(frame)
	return err
}

func writeRawLength(w io.Writer, length uint32) error {
	var hdr [4]byte
	binary.LittleEndian.PutUint32(hdr[:], length)
	_, err := w.Write(hdr[:])
	return err
}

func readFrame(r io.Reader) ([]byte, error) {
	var hdr [4]byte
	if _, err := io.ReadFull(r, hdr[:]); err != nil {
		return nil, err
	}
	length := binary.LittleEndian.Uint32(hdr[:])
	if length < 1 || length > maxFrameSize {
		return nil, fmt.Errorf("frame length out of range: %d", length)
	}
	payload := make([]byte, length)
	if _, err := io.ReadFull(r, payload); err != nil {
		return nil, err
	}
	if !utf8.Valid(payload) {
		return nil, fmt.Errorf("frame payload is not valid UTF-8")
	}
	return payload, nil
}

func decodeResponse(t *testing.T, raw []byte) rpcResponse {
	t.Helper()
	var resp rpcResponse
	if err := json.Unmarshal(raw, &resp); err != nil {
		t.Fatalf("unmarshal response %q: %v", string(raw), err)
	}
	if resp.Version != protocolVersion {
		t.Fatalf("unexpected response version: got %d, want %d", resp.Version, protocolVersion)
	}
	return resp
}

func assertHelloResult(t *testing.T, resp rpcResponse) {
	t.Helper()
	if resp.Error != nil {
		t.Fatalf("unexpected hello error: %+v", resp.Error)
	}
	var res helloResult
	if err := json.Unmarshal(resp.Result, &res); err != nil {
		t.Fatalf("unmarshal hello result: %v", err)
	}
	if res.Major != 1 || res.Minor != 0 {
		t.Fatalf("unexpected protocol version in hello: %d.%d", res.Major, res.Minor)
	}
	if !hasString(res.Capabilities, "status") {
		t.Fatalf("hello capabilities missing status: %v", res.Capabilities)
	}
}

func assertStatusResult(t *testing.T, resp rpcResponse) {
	t.Helper()
	if resp.Error != nil {
		t.Fatalf("unexpected status error: %+v", resp.Error)
	}
	var res statusResult
	if err := json.Unmarshal(resp.Result, &res); err != nil {
		t.Fatalf("unmarshal status result: %v", err)
	}
	if res.State != "idle" {
		t.Fatalf("unexpected status state: got %q, want %q", res.State, "idle")
	}
	if !bytes.Equal(bytes.TrimSpace(res.SessionID), []byte("null")) {
		t.Fatalf("unexpected sessionId: got %s, want null", string(res.SessionID))
	}
}

func assertErrorResp(t *testing.T, resp rpcResponse, wantCode string) {
	t.Helper()
	if resp.Error == nil {
		t.Fatalf("expected error %q, got success result: %s", wantCode, string(resp.Result))
	}
	if resp.Error.Code != wantCode {
		t.Fatalf("unexpected error code: got %q, want %q", resp.Error.Code, wantCode)
	}
	if strings.TrimSpace(resp.Error.Message) == "" {
		t.Fatalf("error message must not be empty")
	}
}

func assertEchoedID(t *testing.T, resp rpcResponse, wantID string) {
	t.Helper()
	var got string
	if err := json.Unmarshal(resp.ID, &got); err != nil {
		t.Fatalf("expected string id %q, got %s (%v)", wantID, string(resp.ID), err)
	}
	if got != wantID {
		t.Fatalf("unexpected echoed id: got %q, want %q", got, wantID)
	}
}

func assertNullID(t *testing.T, resp rpcResponse) {
	t.Helper()
	if !bytes.Equal(bytes.TrimSpace(resp.ID), []byte("null")) {
		t.Fatalf("expected null id, got %s", string(resp.ID))
	}
}

func hasString(items []string, target string) bool {
	for _, item := range items {
		if item == target {
			return true
		}
	}
	return false
}
