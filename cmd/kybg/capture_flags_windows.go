//go:build windows

package main

import (
	"errors"
	"flag"

	"github.com/LSHFGJ/KYBG/internal/autorecord"
)

func recordingFlags() func() (autorecord.CaptureSettings, error) {
	defaults := autorecord.DefaultCaptureSettings()
	size := flag.String("recording-size", defaults.Size, "Recording resolution (WIDTHxHEIGHT)")
	fps := flag.Uint("recording-fps", uint(defaults.FPS), "Recording frame rate")
	bitrate := flag.Uint("recording-bitrate-mbps", uint(defaults.BitrateMbps), "Recording target video bitrate (Mb/s)")
	color := flag.String("recording-color", string(defaults.Color), "Recording output color: sdr, hdr, or auto")
	return func() (autorecord.CaptureSettings, error) {
		if *fps > autorecord.MaxCaptureFPS || *bitrate > autorecord.MaxBitrateMbps {
			return autorecord.CaptureSettings{}, errors.New("recording frame rate or bitrate exceeds the supported range")
		}
		settings := autorecord.CaptureSettings{
			Size: *size, FPS: uint32(*fps), BitrateMbps: uint32(*bitrate),
			Color: autorecord.RecordingColor(*color),
		}
		return settings, settings.Validate()
	}
}
