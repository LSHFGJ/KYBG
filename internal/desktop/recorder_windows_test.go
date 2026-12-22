//go:build windows

package desktop

import (
	"path/filepath"
	"testing"

	"golang.org/x/sys/windows"
)

func TestRecorderCommandUsesCreateNoWindow(t *testing.T) {
	cmd := recorderCommand(filepath.Join(t.TempDir(), "kybg.exe"), "test-pipe")
	if cmd.SysProcAttr == nil {
		t.Fatal("expected SysProcAttr to be set")
	}
	if !cmd.SysProcAttr.HideWindow {
		t.Fatal("expected HideWindow to be true")
	}
	if cmd.SysProcAttr.CreationFlags&windows.CREATE_NO_WINDOW == 0 {
		t.Fatalf("expected CREATE_NO_WINDOW flag, got %#x", cmd.SysProcAttr.CreationFlags)
	}
}
