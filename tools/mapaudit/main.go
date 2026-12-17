// Command mapaudit screens post-match observations against the same native
// detail tiles as the replay viewer. Build alongside kybg_map3d.dll on Windows.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"math"
	"os"
	"strconv"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

const (
	worldBudget      = 256 << 20
	defaultTolerance = 1.25
)

type options struct {
	html                     bool
	root, telemetry, variant string
	tolerance                float64
	reference                *float32
}

func (o *options) setReference(s string) error {
	v, err := strconv.ParseFloat(s, 32)
	if err != nil || !(v >= 0 && v <= math.MaxFloat32) {
		return errors.New("reference must be finite and non-negative")
	}
	reference := float32(v)
	o.reference = &reference
	return nil
}

func main() {
	var o options
	flag.BoolVar(&o.html, "html", false, "write a self-contained interactive HTML report instead of JSON")
	flag.StringVar(&o.root, "pack", os.Getenv("KYBG_MAP3D_DIR"), "directory containing packing.json")
	flag.StringVar(&o.telemetry, "telemetry", "", "raw match telemetry JSON array")
	flag.StringVar(&o.variant, "variant", "", "tile variant (default: viewer preference)")
	flag.Float64Var(&o.tolerance, "tolerance", defaultTolerance, "player height residual threshold in metres")
	flag.Func("reference", "fixed player offset in metres (default: estimate from ground samples)", o.setReference)
	flag.Usage = func() {
		fmt.Fprintln(os.Stderr, "Usage: mapaudit -pack DIR -telemetry FILE [flags] > report.json")
		fmt.Fprintln(os.Stderr, "Windows amd64 with kybg_map3d.dll. Review candidates are not confirmed geometry defects.")
		fmt.Fprintln(os.Stderr, "Interaction points are player positions. Only door destruction events use object coordinates.")
		fmt.Fprintln(os.Stderr, "A positive residual means the observed point is higher than expected above the sampled surface.")
		flag.PrintDefaults()
	}
	flag.Parse()
	if flag.NArg() != 0 || o.root == "" || o.telemetry == "" {
		flag.Usage()
		os.Exit(2)
	}
	if err := run(o); err != nil {
		fmt.Fprintln(os.Stderr, "mapaudit:", err)
		os.Exit(1)
	}
}

func run(o options) error {
	if !(float32(o.tolerance) > 0 && o.tolerance <= math.MaxFloat32) {
		return errors.New("tolerance must be finite and positive")
	}
	f, err := os.Open(o.telemetry)
	if err != nil {
		return err
	}
	defer func() { _ = f.Close() }()
	data, err := readSamples(f)
	if err != nil {
		return err
	}
	if len(data.samples) == 0 {
		return errors.New("no eligible observations in this match")
	}
	atlas, err := map3d.DiscoverAtlas(o.root, data.name, o.variant)
	if err != nil {
		return err
	}
	world, err := map3d.OpenWorld(atlas, worldBudget)
	if err != nil {
		return fmt.Errorf("open detail tiles (requires Windows amd64 and kybg_map3d.dll): %w", err)
	}
	defer func() { _ = world.Close() }()
	rows, err := scan(world, atlas.Map, data.samples)
	if err != nil {
		return err
	}
	r := summarize(rows, float32(o.tolerance), o.reference)
	r.Map, r.Variant, r.Periodic = atlas.Map.Slug, atlas.Variant, data.periodic
	if o.html {
		return writeHTML(os.Stdout, webData(r, atlas.Map, rows))
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	return enc.Encode(r)
}
