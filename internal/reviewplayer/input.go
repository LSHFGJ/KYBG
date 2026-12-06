package reviewplayer

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"time"
)

func validateInput(path string, offset time.Duration) (string, error) {
	if offset < 0 {
		return "", errors.New("playback offset must be non-negative")
	}
	if path == "" || strings.ContainsRune(path, 0) {
		return "", errors.New("invalid local video path")
	}
	absolute, err := filepath.Abs(path)
	if err != nil {
		return "", errors.New("invalid local video path")
	}
	info, err := os.Stat(absolute)
	if err != nil || !info.Mode().IsRegular() {
		return "", errors.New("local video file is unavailable")
	}
	if !strings.EqualFold(filepath.Ext(absolute), ".mp4") {
		return "", errors.New("video file must be an MP4")
	}
	return absolute, nil
}
