//go:build windows

package desktop

import (
	"slices"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
)

func TestRecorderStatusRows(t *testing.T) {
	conn := locales.RecorderConnected()
	connecting := locales.RecorderConnecting()
	unavail := locales.RecorderUnavailable()

	tests := []struct {
		name    string
		heading string
		status  autorecord.Status
		wantRec string
		wantG   string
	}{
		{"connecting", connecting, autorecord.Status{State: "waiting"}, connecting, "Not running"},
		{"waiting lobby", conn, autorecord.Status{State: "waiting", Game: autorecord.GameLobby}, "Waiting", "Lobby"},
		{"minimized", conn, autorecord.Status{State: "waiting", Game: autorecord.GameMinimized}, "Waiting", "Minimized"},
		{"buffering", conn, autorecord.Status{State: "recording", Game: autorecord.GameLobby}, "Recording · Lobby", "Lobby"},
		{"in match", conn, autorecord.Status{State: "recording", Match: true, Game: autorecord.GameInMatch, Map: "Baltic_Main", Mode: "Squad"}, "Recording · Match", "In match · Erangel · Squad"},
		{"saved", conn, autorecord.Status{State: "saved", Game: autorecord.GameNotRunning}, "Saved", "Not running"},
		{"error", conn, autorecord.Status{State: "error", Game: autorecord.GameLobby}, "Error", "Lobby"},
		{"unavailable", unavail, autorecord.Status{State: "waiting"}, locales.RecordingUnavailable(), "Not running"},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			rows := recorderStatusRows(tc.heading, tc.status)
			want := []recorderStatusRow{{label: "Recorder", value: tc.wantRec}, {label: "Game", value: tc.wantG}}
			if !slices.Equal(rows, want) {
				t.Fatalf("rows = %+v, want %+v", rows, want)
			}
		})
	}
}

func TestRecorderStatusNote(t *testing.T) {
	if note, danger := recorderStatusNote(locales.RecorderConnected(), "Idle", autorecord.Status{State: "waiting"}); note != "" || danger {
		t.Fatalf("expected no note, got %q danger=%v", note, danger)
	}
	if note, danger := recorderStatusNote(locales.RecorderConnected(), "Idle", autorecord.Status{State: "error", Detail: "Disk full"}); note != "Disk full" || !danger {
		t.Fatalf("got %q danger=%v", note, danger)
	}
	if note, danger := recorderStatusNote(locales.RecorderUnavailable(), "Missing", autorecord.Status{State: "waiting"}); note != "Missing" || !danger {
		t.Fatalf("got %q danger=%v", note, danger)
	}
	if note, danger := recorderStatusNote(locales.RecorderConnected(), "Idle", autorecord.Status{State: "saved", AudioWarn: true}); note != "Game audio was interrupted" || danger {
		t.Fatalf("got %q danger=%v", note, danger)
	}
}

func TestRecorderEncodingRows(t *testing.T) {
	sdr := recorderEncodingRows(autorecord.DefaultCaptureSettings())
	wantSDR := []recorderStatusRow{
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
	if got := recorderColorSummary(autorecord.ColorHDR); got != "HDR · P010 (10-bit)" {
		t.Fatalf("HDR summary = %q", got)
	}
	if got := recorderColorSummary(autorecord.ColorAuto); got != "Auto" {
		t.Fatalf("Auto summary = %q", got)
	}
}
