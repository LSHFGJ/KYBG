//go:build windows

package desktop

import (
	"slices"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/autorecord"
)

func TestRecorderEncodingRows(t *testing.T) {
	sdr := recorderEncodingRows(autorecord.DefaultCaptureSettings())
	wantSDR := []recorderEncodingRow{
		{label: "Video", value: "HEVC (NVENC)"},
		{label: "Resolution", value: "1920 × 1080"},
		{label: "Frame rate", value: "60 fps"},
		{label: "Bitrate", value: "3 Mbps · VBR"},
		{label: "Color", value: "SDR · NV12 (8-bit)"},
		{label: "Audio", value: "AAC · 160 kbps · 48 kHz"},
	}
	if !slices.Equal(sdr, wantSDR) {
		t.Fatalf("SDR rows = %+v, want %+v", sdr, wantSDR)
	}

	hdr := recorderColorSummary(autorecord.ColorHDR)
	if hdr != "HDR · P010 (10-bit)" {
		t.Fatalf("HDR summary = %q", hdr)
	}
	auto := recorderColorSummary(autorecord.ColorAuto)
	if auto != "Auto" {
		t.Fatalf("Auto summary = %q", auto)
	}
}
