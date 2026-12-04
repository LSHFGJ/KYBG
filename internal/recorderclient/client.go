package recorderclient

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"net"
	"time"
)

const callTimeout = 5 * time.Second

type HelloResult struct {
	Major        int      `json:"major"`
	Minor        int      `json:"minor"`
	Capabilities []string `json:"capabilities"`
}

type StatusResult struct {
	State     string  `json:"state"`
	SessionID *string `json:"sessionId"`
}

type RemoteError struct {
	Code    string
	Message string
}

func (e *RemoteError) Error() string { return fmt.Sprintf("%s: %s", e.Code, e.Message) }

func Hello(ctx context.Context, pipeName string) (HelloResult, error) {
	var result HelloResult
	err := call(ctx, pipeName, responseTarget{method: "hello", result: &result})
	return result, err
}

func Status(ctx context.Context, pipeName string) (StatusResult, error) {
	var result StatusResult
	err := call(ctx, pipeName, responseTarget{method: "status", result: &result})
	return result, err
}

type responseTarget struct {
	method string
	result any
}

func call(ctx context.Context, pipeName string, target responseTarget) error {
	if ctx == nil {
		return errors.New("nil context")
	}
	if pipeName == "" {
		var err error
		pipeName, err = DefaultPipeName()
		if err != nil {
			return err
		}
	}
	if !ValidPipeName(pipeName) {
		return errors.New("invalid pipe name")
	}
	ctx, cancel := context.WithTimeout(ctx, callTimeout)
	defer cancel()
	conn, err := dialPipe(ctx, pipeName)
	if err != nil {
		return err
	}
	defer func() { _ = conn.Close() }()
	deadline, _ := ctx.Deadline()
	if err := conn.SetDeadline(deadline); err != nil {
		return err
	}
	stop := context.AfterFunc(ctx, func() { _ = conn.Close() })
	defer stop()
	return exchangeError(ctx, exchange(conn, target))
}

func exchangeError(ctx context.Context, err error) error {
	var remote *RemoteError
	if err == nil || errors.As(err, &remote) {
		return err
	}
	if ctx.Err() != nil {
		return ctx.Err()
	}
	return err
}

func exchange(conn net.Conn, target responseTarget) error {
	var random [16]byte
	if _, err := rand.Read(random[:]); err != nil {
		return err
	}
	id := hex.EncodeToString(random[:])
	if err := writeRequest(conn, id, target.method); err != nil {
		return err
	}
	return readResponse(conn, id, target)
}

// ValidPipeName reports whether name is a valid nonempty pipe leaf.
func ValidPipeName(name string) bool {
	return len(name) <= 128 && name != "." && name != ".." && asciiName.MatchString(name)
}
