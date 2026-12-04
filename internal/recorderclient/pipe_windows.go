//go:build windows

package recorderclient

import (
	"context"
	"net"

	"github.com/Microsoft/go-winio"
	"golang.org/x/sys/windows"
)

func DefaultPipeName() (string, error) {
	user, err := windows.GetCurrentProcessToken().GetTokenUser()
	if err != nil {
		return "", err
	}
	return "kybg-recorder-" + user.User.Sid.String(), nil
}

func dialPipe(ctx context.Context, leaf string) (net.Conn, error) {
	return winio.DialPipeContext(ctx, `\\.\pipe\`+leaf)
}
