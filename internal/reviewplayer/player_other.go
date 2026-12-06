//go:build !windows

package reviewplayer

import (
	"errors"
	"time"
)

// Run opens a local MP4 at offset and blocks until the player closes.
func Run(path string, offset time.Duration) error {
	return RunWithObserver(path, offset, nil)
}

// RunWithObserver reports completed seeks on the player thread.
func RunWithObserver(path string, offset time.Duration, _ func(SeekStatus)) error {
	if _, err := validateInput(path, offset); err != nil {
		return err
	}
	return errors.New("native playback requires Windows")
}
