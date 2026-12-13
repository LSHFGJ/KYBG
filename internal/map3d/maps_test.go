package map3d

import (
	"math"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

func TestTelemetryMaps(t *testing.T) {
	for name, slug := range map[string]string{
		"Baltic_Main": "erangel", "Erangel_Main": "erangel", "Desert_Main": "miramar",
		"Tiger_Main": "taego", "DihorOtok_Main": "vikendi", "Savage_Main": "sanhok",
		"Chimera_Main": "paramo", "Summerland_Main": "karakin", "Heaven_Main": "haven",
		"Kiki_Main": "deston", "Neon_Main": "rondo",
	} {
		m, ok := LookupMap(name)
		if !ok || m.Slug != slug {
			t.Fatalf("%s: %+v", name, m)
		}
		bySlug, ok := LookupMap(slug)
		if !ok || bySlug != m {
			t.Fatal(slug)
		}
	}
	if _, ok := LookupMap("unknown"); ok {
		t.Fatal("accepted unknown map")
	}
}

func TestHavenCoordinates(t *testing.T) {
	m, _ := LookupMap("Heaven_Main")
	if m.West != -55 || m.North != -55 || m.East != 1075 || m.South != 1075 {
		t.Fatal(m)
	}
	p, ok := ToWorld(pubgtelemetry.Location{X: 20100, Y: -5500, Z: -255})
	if !ok || p != [3]float32{201, -2.55, -55} {
		t.Fatal(p)
	}
	cell, ok := m.CellAt(float64(p[0]), float64(p[2]))
	if !ok || cell != (Cell{1, 0}) {
		t.Fatal(cell)
	}
}

func TestCoordinateLimits(t *testing.T) {
	m, _ := LookupMap("erangel")
	for _, x := range []float64{-1, 8161, math.Inf(1), math.NaN()} {
		if _, ok := m.CellAt(x, 0); ok {
			t.Errorf("invalid grid coordinate %f", x)
		}
	}
	for _, x := range []float64{math.NaN(), math.MaxFloat64, math.Inf(-1)} {
		if _, ok := ToWorld(pubgtelemetry.Location{Z: x}); ok {
			t.Errorf("invalid altitude %f", x)
		}
	}
	if cell, ok := m.CellAt(255.99, 256); !ok || cell != (Cell{0, 1}) {
		t.Fatal(cell)
	}
}
