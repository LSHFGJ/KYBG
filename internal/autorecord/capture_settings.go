package autorecord

import (
	"errors"
	"strconv"
	"strings"
)

type RecordingColor string

const (
	ColorSDR  RecordingColor = "sdr"
	ColorHDR  RecordingColor = "hdr"
	ColorAuto RecordingColor = "auto"
)

const (
	maxCaptureDimension = 8192
	MaxCaptureFPS       = 240
	MaxBitrateMbps      = 60
)

// CaptureSettings are applied when the next recording segment starts.
type CaptureSettings struct {
	Size        string
	FPS         uint32
	BitrateMbps uint32
	Color       RecordingColor
}

func DefaultCaptureSettings() CaptureSettings {
	return CaptureSettings{Size: "1920x1080", FPS: 60, BitrateMbps: 3, Color: ColorSDR}
}

func (s CaptureSettings) Validate() error {
	switch {
	case !validCaptureSize(s.Size):
		return errors.New("resolution must be WIDTHxHEIGHT with even sides from 2 to 8192")
	case s.FPS == 0 || s.FPS > MaxCaptureFPS:
		return errors.New("frame rate must be from 1 to 240 fps")
	case s.BitrateMbps == 0 || s.BitrateMbps > MaxBitrateMbps:
		return errors.New("bitrate must be from 1 to 60 Mb/s")
	case s.Color != ColorSDR && s.Color != ColorHDR && s.Color != ColorAuto:
		return errors.New("recording color must be sdr, hdr, or auto")
	}
	return nil
}

func validCaptureSize(size string) bool {
	width, height, ok := strings.Cut(size, "x")
	return ok && validCaptureSide(width) && validCaptureSide(height)
}

func validCaptureSide(value string) bool {
	side, err := strconv.ParseUint(value, 10, 32)
	return err == nil && side > 0 && side <= maxCaptureDimension && side%2 == 0 &&
		value == strconv.FormatUint(side, 10)
}
