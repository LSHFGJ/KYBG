package recorderclient

import (
	"bytes"
	"context"
	"errors"
	"io"
	"testing"
	"time"
)

func TestResponsePrecedesCancellation(t *testing.T) {
	cases := []struct {
		name, body string
		remote     bool
	}{
		{"result", `{"version":1,"id":"a","result":{"state":"idle","sessionId":null}}`, false},
		{"remote error", `{"version":1,"id":"a","error":{"code":"unknown_method","message":"Unknown method"}}`, true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			var result StatusResult
			err := readResponse(bytes.NewReader(frame(tc.body)), "a", responseTarget{"status", &result})
			ctx, cancel := context.WithCancel(context.Background())
			cancel()
			got := exchangeError(ctx, err)
			var remote *RemoteError
			if tc.remote {
				if !errors.As(got, &remote) || remote.Code != "unknown_method" {
					t.Fatalf("unexpected error: %v", got)
				}
			} else if got != nil || result.State != "idle" {
				t.Fatalf("result = %+v, error = %v", result, got)
			}
		})
	}
}

func TestFailedIOContextError(t *testing.T) {
	canceled, cancel := context.WithCancel(context.Background())
	cancel()
	expired, stop := context.WithDeadline(context.Background(), time.Now().Add(-time.Second))
	defer stop()
	for _, tc := range []struct {
		ctx  context.Context
		want error
	}{
		{canceled, context.Canceled}, {expired, context.DeadlineExceeded}, {context.Background(), io.EOF},
	} {
		if got := exchangeError(tc.ctx, io.EOF); !errors.Is(got, tc.want) {
			t.Fatalf("error = %v, want %v", got, tc.want)
		}
	}
}
