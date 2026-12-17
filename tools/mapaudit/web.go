package main

import (
	_ "embed"
	"html/template"
	"io"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

//go:embed report.html
var page string

type webReport struct {
	report
	Bounds   [4]float64   `json:"bounds_m"`
	Coverage [][2]float32 `json:"coverage_xz_m"`
}

// The overview needs only horizontal coordinates, without player keys or timestamps.
func webData(r report, area map3d.Map, rows []measurement) webReport {
	data := webReport{report: r, Bounds: [4]float64{area.West, area.North, area.East, area.South}}
	for _, m := range rows {
		if m.status != outside && m.status != missingTile {
			data.Coverage = append(data.Coverage, [2]float32{m.point[0], m.point[2]})
		}
	}
	return data
}

func writeHTML(w io.Writer, data webReport) error {
	t, err := template.New("audit").Parse(page)
	if err != nil {
		return err
	}
	return t.Execute(w, data)
}
