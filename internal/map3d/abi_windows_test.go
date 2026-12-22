//go:build windows && amd64

package map3d

import (
	"errors"
	"testing"

	"golang.org/x/sys/windows"
)

// The caller can validate these contracts without installing the DLL or
// creating a child window.
func TestWorldConfig(t *testing.T) {
	m, _ := LookupMap("haven")
	a := &Atlas{Root: "atlas", Map: m, Variant: "exact_zstd"}
	c, err := worldConfig(a, 1<<20)
	if err != nil {
		t.Fatal(err)
	}
	if windows.BytePtrToString(c.Root) != a.Root || windows.BytePtrToString(c.Map) != a.Map.Slug {
		t.Fatal("root or map changed")
	}
	if windows.BytePtrToString(c.Variant) != a.Variant || c.Budget != 1<<20 {
		t.Fatal("variant or budget changed")
	}
	a.Root = "atlas\x00dir"
	if _, err := worldConfig(a, 1); !errors.Is(err, ErrInvalid) {
		t.Fatal(err)
	}
}

func TestNativeInputGuards(t *testing.T) {
	var tile Tile
	var w World
	var v View
	_, open := OpenTile(nil)
	_, world := OpenWorld(nil, 1)
	_, create := CreateView(ViewDesc{WidthPx: 16385})
	_, focus := w.Neighborhood(nil)
	_, _, present := v.PresentIfDirty()
	_, shared := v.SharedInfo()
	for i, err := range []error{open, world, create, focus, present, shared, tile.Cast(nil), w.QueryRayWorld(nil),
		w.LoadTile(0, 0), w.Clear(), v.BindWorld(nil), v.Append(nil), v.SeekMatchUs(0)} {
		if !errors.Is(err, ErrInvalid) {
			t.Errorf("operation %d: %v", i, err)
		}
	}
}

func TestNativeSignedResult(t *testing.T) {
	if _, err := openResult(uintptr(0xfffffffb), 0); !errors.Is(err, ErrBudget) {
		t.Fatal(err)
	}
	if _, err := openResult(0, 0); !errors.Is(err, ErrInvalid) {
		t.Fatal(err)
	}
}

func TestNativeProcNames(t *testing.T) {
	procs := []*windows.LazyProc{tileOpen, tileCast, tileName, tileClose, worldOpen, worldLoad, worldEvict, worldNeighborhood, worldStats, worldQuery, worldClear, worldClose, viewCreate, viewBind, viewResize, viewCamera, viewAppend, viewSeek, viewPresent, viewShared, viewDestroy, viewSetOverlay}
	names := []string{"kybg_map3d_v1_open", "kybg_map3d_v1_cast", "kybg_map3d_v1_name", "kybg_map3d_v1_close", "kybg_map3d_v1_world_open", "kybg_map3d_v1_load_tile", "kybg_map3d_v1_evict", "kybg_map3d_v1_neighborhood", "kybg_map3d_v1_world_stats", "kybg_map3d_v1_query_ray_world", "kybg_map3d_v1_world_clear", "kybg_map3d_v1_world_close", "kybg_view_v1_create", "kybg_view_v1_bind_world", "kybg_view_v1_resize", "kybg_view_v1_camera", "kybg_view_v1_append", "kybg_view_v1_seek", "kybg_view_v1_present_if_dirty", "kybg_view_v1_shared", "kybg_view_v1_destroy", "kybg_view_v1_set_overlay"}
	for i, proc := range procs {
		if proc == nil || proc.Name != names[i] {
			t.Fatalf("proc %d: %v", i, proc)
		}
	}
}
