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
	_, create := CreateView(ViewDesc{})
	_, focus := w.Neighborhood(nil)
	_, _, present := v.PresentIfDirty()
	for i, err := range []error{open, world, create, focus, present, tile.Cast(nil), w.QueryRayWorld(nil),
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
