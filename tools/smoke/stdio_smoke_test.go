package smoke

import (
	"context"
	"strings"
	"testing"
)

func TestRecorderStdioHelloAndStatus(t *testing.T) {
	bin := requireRecorderBin(t)
	ctx, cancel := context.WithTimeout(context.Background(), defaultTimeout)
	defer cancel()

	sess := startStdioSession(t, ctx, bin)

	helloResp := sess.request(t, rpcRequest{
		Version: protocolVersion,
		ID:      "Smoke.1_a-Z",
		Method:  "hello",
	})
	assertEchoedID(t, helloResp, "Smoke.1_a-Z")
	assertHelloResult(t, helloResp)

	statusResp := sess.request(t, rpcRequest{
		Version: protocolVersion,
		ID:      "status-2",
		Method:  "status",
	})
	assertEchoedID(t, statusResp, "status-2")
	assertStatusResult(t, statusResp)

	optHello := sess.request(t, map[string]any{
		"version": protocolVersion,
		"id":      "opt-hello-3",
		"method":  "hello",
		"extra":   "ignored",
		"nested":  map[string]any{"flag": true},
	})
	assertEchoedID(t, optHello, "opt-hello-3")
	assertHelloResult(t, optHello)

	optStatus := sess.request(t, map[string]any{
		"version": protocolVersion,
		"id":      "opt-status-4",
		"method":  "status",
		"trace":   123,
	})
	assertEchoedID(t, optStatus, "opt-status-4")
	assertStatusResult(t, optStatus)
}

func TestRecorderStdioProtocolErrors(t *testing.T) {
	bin := requireRecorderBin(t)
	ctx, cancel := context.WithTimeout(context.Background(), defaultTimeout)
	defer cancel()

	sess := startStdioSession(t, ctx, bin)
	verifyVersionAndMethodErrors(t, sess)
	verifyInvalidRequestErrors(t, sess)
}

func verifyVersionAndMethodErrors(t *testing.T, sess *stdioSession) {
	t.Helper()

	unkResp := sess.request(t, rpcRequest{
		Version: protocolVersion,
		ID:      "unk-1",
		Method:  "unknown_op",
	})
	assertEchoedID(t, unkResp, "unk-1")
	assertErrorResp(t, unkResp, errCodeUnknownMethod)

	badVerWithID := sess.request(t, rpcRequest{
		Version: 2,
		ID:      "ver-2",
		Method:  "hello",
	})
	assertEchoedID(t, badVerWithID, "ver-2")
	assertErrorResp(t, badVerWithID, errCodeUnsupportedVersion)

	badVerNoID := sess.request(t, map[string]any{
		"version": 99,
		"method":  "hello",
	})
	assertNullID(t, badVerNoID)
	assertErrorResp(t, badVerNoID, errCodeUnsupportedVersion)
}

func verifyInvalidRequestErrors(t *testing.T, sess *stdioSession) {
	t.Helper()

	malformed := sess.rawRequest(t, []byte("{not-json"))
	assertNullID(t, malformed)
	assertErrorResp(t, malformed, errCodeInvalidRequest)

	badID := sess.request(t, rpcRequest{
		Version: protocolVersion,
		ID:      "bad id!",
		Method:  "hello",
	})
	assertNullID(t, badID)
	assertErrorResp(t, badID, errCodeInvalidRequest)

	tooLongID := sess.request(t, rpcRequest{
		Version: protocolVersion,
		ID:      strings.Repeat("a", 65),
		Method:  "hello",
	})
	assertNullID(t, tooLongID)
	assertErrorResp(t, tooLongID, errCodeInvalidRequest)

	missingMethod := sess.request(t, map[string]any{
		"version": protocolVersion,
		"id":      "missing-method-1",
	})
	assertEchoedID(t, missingMethod, "missing-method-1")
	assertErrorResp(t, missingMethod, errCodeInvalidRequest)
}

func TestRecorderStdioFramingErrors(t *testing.T) {
	bin := requireRecorderBin(t)
	cases := []struct {
		name   string
		length uint32
	}{
		{name: "oversized_frame", length: maxFrameSize + 1},
		{name: "zero_length_frame", length: 0},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			ctx, cancel := context.WithTimeout(context.Background(), defaultTimeout)
			defer cancel()
			sess := startStdioSession(t, ctx, bin)
			if err := writeRawLength(sess.stdin, tc.length); err != nil {
				t.Fatalf("write framing header (%d): %v", tc.length, err)
			}
			sess.expectClosed(t)
		})
	}
}
