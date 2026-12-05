//go:build !windows

package recorderclient

import (
	"context"
	"errors"
	"net"
)

func DefaultPipeName() (string, error) { return "", errors.New("windows named pipes are unavailable") }
func dialPipe(context.Context, string) (net.Conn, error) {
	return nil, errors.New("windows named pipes are unavailable")
}
