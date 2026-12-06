//go:build windows

package main

import (
	"errors"
	"flag"
	"math"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/LSHFGJ/KYBG/internal/reviewplayer"
)

type playbackOptions struct {
	path      string
	recording string
	offset    int64
}

func reviewFlags() *playbackOptions {
	opts := &playbackOptions{offset: -1}
	flag.StringVar(&opts.path, "review-play", "", "Play a local MP4 in a review window")
	flag.StringVar(&opts.recording, "review-recording", "", "Play an owned recording from the recording library")
	flag.Int64Var(&opts.offset, "review-offset-ms", -1, "Start review playback at this position in milliseconds")
	return opts
}

func (opts *playbackOptions) enabled() bool {
	requested := false
	flag.Visit(func(f *flag.Flag) {
		switch f.Name {
		case "review-play", "review-recording", "review-offset-ms":
			requested = true
		}
	})
	return requested
}

func (opts *playbackOptions) run(status bool, root string) error {
	if status {
		return errors.New("choose either review playback or recorder status")
	}
	if opts.offset < 0 || opts.offset > math.MaxInt64/int64(time.Millisecond) {
		return errors.New("review playback requires a valid start position")
	}
	offset := time.Duration(opts.offset) * time.Millisecond
	switch {
	case opts.path != "" && opts.recording == "":
		return reviewplayer.Run(opts.path, offset)
	case opts.path == "" && opts.recording != "":
		return playOwnedRecording(root, opts.recording, offset)
	default:
		return errors.New("choose one file or owned recording for playback")
	}
}

func playOwnedRecording(root, id string, offset time.Duration) error {
	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: root})
	if err != nil {
		return err
	}
	defer func() { _ = lib.Close() }()
	recording, lease, err := lib.LockRecording(id)
	if err != nil {
		return err
	}
	defer func() { _ = lease.Close() }()
	return reviewplayer.Run(recording.Path, offset)
}
