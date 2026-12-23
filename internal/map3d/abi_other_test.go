//go:build !windows || !amd64

package map3d

import (
	"errors"
	"testing"
)

func TestUnsupportedNativeAPI(t *testing.T) {
	_, openTile := OpenTile(nil)
	_, openWorld := OpenWorld(nil, 0)
	_, create := CreateView(ViewDesc{})
	var tile Tile
	var w World
	var v View
	_, name := tile.Name(0)
	_, neighborhood := w.Neighborhood(&Focus{})
	_, stats := w.Stats()
	_, status, present := v.PresentIfDirty()
	if status != ErrUnsupported {
		t.Fatal(status)
	}
	for i, err := range []error{
		openTile, tile.Cast(nil), name, tile.Close(),
		openWorld, w.LoadTile(1, 2), w.Evict(1, 2), neighborhood, stats, w.QueryRayWorld(nil), w.Clear(), w.Close(),
		create, v.BindWorld(&w), v.Resize(1, 2), v.SetCamera(Camera{}), v.Append(nil), v.SeekMatchUs(0), present, v.ClearTracks(), v.Close(),
	} {
		if !errors.Is(err, ErrUnsupported) {
			t.Errorf("operation %d: %v", i, err)
		}
	}
}
