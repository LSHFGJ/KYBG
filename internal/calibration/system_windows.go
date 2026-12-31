//go:build windows

package calibration

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"unsafe"

	"golang.org/x/sys/windows"
)

const (
	spiGetMouse      uintptr = 0x0003
	spiGetMouseSpeed uintptr = 0x0070
)

var (
	user32DLL                 = windows.NewLazySystemDLL("user32.dll")
	procSystemParametersInfoW = user32DLL.NewProc("SystemParametersInfoW")
)

type windowsProcessDetector struct{}

// NewSystemProcessDetector returns a Windows Toolhelp32 process detector.
func NewSystemProcessDetector() ProcessDetector {
	return windowsProcessDetector{}
}

func (windowsProcessDetector) IsProcessRunning(name string) (bool, error) {
	if name == "" {
		return false, ErrInvalidInput
	}
	snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return false, err
	}
	defer func() { _ = windows.CloseHandle(snap) }()

	var entry windows.ProcessEntry32
	entry.Size = uint32(unsafe.Sizeof(entry))
	if err := windows.Process32First(snap, &entry); err != nil {
		return false, err
	}
	target := filepath.Base(name)
	for {
		exeName := filepath.Base(windows.UTF16ToString(entry.ExeFile[:]))
		if strings.EqualFold(exeName, target) {
			return true, nil
		}
		err = windows.Process32Next(snap, &entry)
		if errors.Is(err, windows.ERROR_NO_MORE_FILES) {
			return false, nil
		}
		if err != nil {
			return false, err
		}
	}
}

// InspectSystemMouse reads Windows Enhance Pointer Precision, pointer speed,
// and default PUBG GameUserSettings.ini existence without modifying system state.
func InspectSystemMouse() SystemMouseAudit {
	var audit SystemMouseAudit
	var mouseParams [3]int32
	okMouse, _, _ := procSystemParametersInfoW.Call(
		spiGetMouse, 0, uintptr(unsafe.Pointer(&mouseParams[0])), 0,
	)
	if okMouse != 0 {
		audit.EnhancePointerPrecision = mouseParams[2] != 0
	}

	var speed int32
	okSpeed, _, _ := procSystemParametersInfoW.Call(
		spiGetMouseSpeed, 0, uintptr(unsafe.Pointer(&speed)), 0,
	)
	if okSpeed != 0 {
		audit.PointerSpeed = int(speed)
	}
	audit.Supported = okMouse != 0 && okSpeed != 0

	if localAppData := os.Getenv("LOCALAPPDATA"); localAppData != "" {
		audit.DefaultINIPath = filepath.Join(
			localAppData, "TslGame", "Saved", "Config", "WindowsNoEditor", "GameUserSettings.ini",
		)
		if _, err := os.Stat(audit.DefaultINIPath); err == nil {
			audit.INIExists = true
		}
	}
	return audit
}
