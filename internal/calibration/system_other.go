//go:build !windows

package calibration

type stubProcessDetector struct{}

// NewSystemProcessDetector returns a non-Windows stub detector that safely reports false.
func NewSystemProcessDetector() ProcessDetector {
	return stubProcessDetector{}
}

func (stubProcessDetector) IsProcessRunning(string) (bool, error) {
	return false, nil
}

// InspectSystemMouse reports unsupported mouse auditing on non-Windows platforms.
func InspectSystemMouse() SystemMouseAudit {
	return SystemMouseAudit{Supported: false}
}
