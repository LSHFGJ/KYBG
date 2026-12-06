//go:build windows

package main

import (
	"errors"
	"flag"
	"math"
	"time"

	"github.com/LSHFGJ/KYBG/internal/reviewplayer"
)

type playbackOptions struct {
	path   string
	offset int64
}

func reviewFlags() *playbackOptions {
	opts := &playbackOptions{offset: -1}
	flag.StringVar(&opts.path, "review-play", "", "Play a local MP4 in a review window")
	flag.Int64Var(&opts.offset, "review-offset-ms", -1, "Start review playback at this position in milliseconds")
	return opts
}

func (opts *playbackOptions) enabled() bool {
	requested := false
	flag.Visit(func(f *flag.Flag) {
		if f.Name == "review-play" || f.Name == "review-offset-ms" {
			requested = true
		}
	})
	return requested
}

func (opts *playbackOptions) run(status bool) error {
	if status {
		return errors.New("choose either review playback or recorder status")
	}
	if opts.path == "" || opts.offset < 0 || opts.offset > math.MaxInt64/int64(time.Millisecond) {
		return errors.New("review playback requires a file and a valid start position")
	}
	return reviewplayer.Run(opts.path, time.Duration(opts.offset)*time.Millisecond)
}
