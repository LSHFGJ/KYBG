//go:build windows

package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"time"

	"github.com/LSHFGJ/KYBG/internal/desktop"
	"github.com/LSHFGJ/KYBG/internal/recorderclient"
)

const statusTimeout = 3 * time.Second

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func run() error {
	status := flag.Bool("status", false, "Print recorder status as JSON")
	pipe := flag.String("pipe-name", "", "Recorder pipe leaf")
	flag.Parse()
	if flag.NArg() != 0 {
		return fmt.Errorf("unexpected arguments")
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
	return desktop.Run(*pipe)
}
