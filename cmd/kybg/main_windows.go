//go:build windows

package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/LSHFGJ/KYBG/internal/desktop"
	"github.com/LSHFGJ/KYBG/internal/recorderclient"
)

const statusTimeout = 3 * time.Second

const gib = uint64(1024 * 1024 * 1024)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() error {
	status := flag.Bool("status", false, "Print recorder status as JSON")
	calibrationMode := flag.Bool("calibration", false, "Open the offline Calibration Lab window directly")
	playback := reviewFlags()
	pipe := flag.String("pipe-name", "", "Recorder pipe leaf")
	dir := flag.String("recordings-dir", os.Getenv("KYBG_RECORDING_DIR"), "Recordings directory (default: Videos/KYBG; or KYBG_RECORDING_DIR)")
	var replayDir string
	flag.Func("replay-dir", "Absolute PUBG replay directory (default: LocalAppData/TslGame/Saved/Demos)", func(value string) error {
		if err := validateReplayDir(value); err != nil {
			return err
		}
		replayDir = value
		return nil
	})
	maxStorage := flag.Uint64("max-storage-gib", 20, "Recording storage quota in GiB; keeps at least 2 GiB free")
	settings := recordingFlags()
	flag.Parse()
	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected arguments")
	}
	if playback.enabled() {
		return playback.run(*status, *dir)
	}
	if *status {
		ctx, cancel := context.WithTimeout(context.Background(), statusTimeout)
		defer cancel()
		result, err := recorderclient.Status(ctx, *pipe)
		if err != nil {
			return fmt.Errorf("recorder status unavailable")
		}
		return json.NewEncoder(os.Stdout).Encode(result)
	}
	if *maxStorage == 0 || *maxStorage > ^uint64(0)/gib {
		return fmt.Errorf("max-storage-gib must be a positive value within the supported range")
	}
	capture, err := settings()
	if err != nil {
		return err
	}
	return desktop.Run(desktop.Options{
		Pipe: *pipe, RecordingDir: *dir, ReplayDir: replayDir, MaxBytes: *maxStorage * gib, ReserveBytes: 2 * gib,
		CaptureSettings: capture, CalibrationOnly: *calibrationMode,
	})
}

func validateReplayDir(path string) error {
	if strings.TrimSpace(path) == "" || !filepath.IsAbs(path) {
		return fmt.Errorf("replay directory must be a nonempty absolute path")
	}
	return nil
}
