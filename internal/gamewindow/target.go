package gamewindow

// Target identifies a discovered Steam PUBG top-level client window.
type Target struct {
	HWND uintptr
	PID  uint32
}

// State describes a discovered Steam PUBG window and whether it is currently minimized.
type State struct {
	Target    Target
	Minimized bool
}
