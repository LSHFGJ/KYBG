// Package map3d maps PUBG telemetry into baked world space and provides
// synchronous bindings for the native tile, world and view APIs.
package map3d

import (
	"math"
	"strings"

	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
)

const (
	TileMetres          = 256
	centimetresPerMetre = 100
)

// Map describes the published extent in absolute metres. Geometry bounds
// can overhang the grid or extend past the last clipped cell.
type Map struct {
	Slug                     string
	Theme                    uint32
	West, North, East, South float64
}

type Cell struct{ X, Z int32 }

var telemetryMaps = map[string]Map{
	"baltic_main":     {"erangel", ThemeTemperate, 0, 0, 8160, 8160},
	"desert_main":     {"miramar", ThemeDesert, 0, 0, 8160, 8160},
	"tiger_main":      {"taego", ThemeTemperate, 0, 0, 8160, 8160},
	"dihorotok_main":  {"vikendi", ThemeSnow, 0, 0, 8160, 8160},
	"savage_main":     {"sanhok", ThemeJungle, 0, 0, 4080, 4080},
	"chimera_main":    {"paramo", ThemeVolcanic, 0, 0, 3060, 3060},
	"summerland_main": {"karakin", ThemeDesert, 0, 0, 2040, 2040},
	"heaven_main":     {"haven", ThemeUrban, -55, -55, 1075, 1075},
	"kiki_main":       {"deston", ThemeUrban, 0, 0, 8160, 8160},
	"neon_main":       {"rondo", ThemeUrban, 0, 0, 8160, 8160},
}

// LookupMap accepts official telemetry names and the ten baked slugs.
func LookupMap(name string) (Map, bool) {
	key := strings.ToLower(strings.TrimSpace(name))
	if key == "erangel_main" {
		key = "baltic_main"
	}
	if m, ok := telemetryMaps[key]; ok {
		return m, true
	}
	for _, m := range telemetryMaps {
		if m.Slug == key {
			return m, true
		}
	}
	return Map{}, false
}

// CellAt applies the extent origin only to grid coordinates.
func (m Map) CellAt(east, south float64) (Cell, bool) {
	if !(east >= m.West && east <= m.East && south >= m.North && south <= m.South) {
		return Cell{}, false
	}
	x := int32(math.Floor((east - m.West) / TileMetres))
	z := int32(math.Floor((south - m.North) / TileMetres))
	return Cell{x, z}, true
}

// ToWorld returns absolute east, up, south metres, including heights below
// sea level and aircraft outside the playable extent. No grid offset is added.
func ToWorld(cm pubgtelemetry.Location) ([3]float32, bool) {
	var world [3]float32
	for i, v := range [3]float64{cm.X, cm.Z, cm.Y} {
		m := v / centimetresPerMetre
		if math.IsNaN(m) || math.Abs(m) > math.MaxFloat32 {
			return [3]float32{}, false
		}
		world[i] = float32(m)
	}
	return world, true
}
