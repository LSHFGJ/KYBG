//go:build !windows

package rawinput

// Controller is a non-Windows stub for foreground raw mouse capture.
type Controller struct{}

// New returns ErrUnsupported on non-Windows platforms.
func New(_ Config) (*Controller, error) {
	return nil, ErrUnsupported
}

// Lock returns ErrUnsupported on non-Windows platforms.
func (c *Controller) Lock() error {
	return ErrUnsupported
}

// Unlock is a no-op on non-Windows platforms.
func (c *Controller) Unlock(_ string) {}

// Locked always returns false on non-Windows platforms.
func (c *Controller) Locked() bool {
	return false
}

// Close is a no-op on non-Windows platforms.
func (c *Controller) Close() error {
	return nil
}
