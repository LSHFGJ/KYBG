package map3d

import (
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const havenRow = `{"slug":"haven","name":"haven/0_0.ktile","origin":[73,0,73],"bounds":[-55,-16,-55,275,25,229]}`
const manifest = `{"tiles":[` + havenRow + `]}`

func writeFixture(t *testing.T, path, data string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(data), 0600); err != nil {
		t.Fatal(err)
	}
}

func bake(t *testing.T, data string) string {
	t.Helper()
	root := t.TempDir()
	writeFixture(t, filepath.Join(root, "packing.json"), data)
	writeFixture(t, filepath.Join(root, "exact_zstd", "haven", "0_0.ktile"), "fixture")
	return root
}

func TestDiscoverAtlas(t *testing.T) {
	root := bake(t, `{"summary":{},"tiles":[{"name":"m3-fixed/scene.ktile"},`+havenRow+`,{"name":"haven/1_0.ktile",
	"origin":[329,0,73],"bounds":[201,-10,-55,459,50,201]}]}`)
	writeFixture(t, filepath.Join(root, "exact_zstd", "haven", "1_0.ktile"), "fixture")
	atlas, err := DiscoverAtlas(root, "Heaven_Main", "exact_zstd")
	if err != nil {
		t.Fatal(err)
	}
	if atlas.Map.Slug != "haven" || atlas.Variant != "exact_zstd" || len(atlas.Tiles) != 2 {
		t.Fatal(atlas)
	}
	tile := atlas.Tiles[Cell{1, 0}]
	if tile.Origin != [3]float32{329, 0, 73} || tile.Name != "haven/1_0.ktile" {
		t.Fatal(tile)
	}
	if atlas.Bounds != [6]float32{-55, -16, -55, 459, 50, 229} {
		t.Fatal(atlas.Bounds)
	}
	if _, err := DiscoverAtlas(root, "haven", ""); err != nil {
		t.Fatal(err)
	}
}

func TestAtlasTraversal(t *testing.T) {
	root := bake(t, manifest)
	for _, value := range []string{"../haven", `..\haven`, "/haven", "haven/..", "haven\x00", "..", "exact_zstd/../exact_zstd"} {
		if _, err := DiscoverAtlas(root, value, "exact_zstd"); err == nil {
			t.Errorf("map %q", value)
		}
		if _, err := DiscoverAtlas(root, "haven", value); err == nil {
			t.Errorf("variant %q", value)
		}
	}
	if _, err := DiscoverAtlas(root+"/../"+filepath.Base(root), "haven", "exact_zstd"); err == nil {
		t.Fatal("root traversal")
	}
	for _, name := range []string{"haven/../0_0.ktile", "../haven/0_0.ktile", "/haven/0_0.ktile", `haven\\0_0.ktile`,
		"haven/00_0.ktile", "haven/-1_0.ktile", "haven/0_0.ktile:stream", "haven/5_0.ktile", "haven//0_0.ktile"} {
		writeFixture(t, filepath.Join(root, "packing.json"), strings.Replace(manifest, "haven/0_0.ktile", name, 1))
		if _, err := DiscoverAtlas(root, "haven", "exact_zstd"); err == nil {
			t.Errorf("tile %q", name)
		}
	}
}

func TestAtlasMalformed(t *testing.T) {
	for _, text := range []string{
		"null", "{}", manifest + "{}", `{"tiles":[` + havenRow + "," + havenRow + `]}`,
		strings.Replace(manifest, "73,0,73", "128,0,128", 1),
		strings.Replace(manifest, "73,0,73", "73,0", 1),
		strings.Replace(manifest, "73,0,73", "73,0,73,0", 1),
		strings.Replace(manifest, "275,25", "-56,25", 1),
		strings.Replace(manifest, "275,25", "275,null", 1),
		strings.Replace(manifest, "-16", "1e100", 1),
		strings.Replace(manifest, `"slug":"haven"`, `"slug":"erangel"`, 1),
	} {
		if _, err := DiscoverAtlas(bake(t, text), "haven", "exact_zstd"); err == nil {
			t.Errorf("accepted %s", text)
		}
	}
}

func TestAtlasRequiresLocalTiles(t *testing.T) {
	root := bake(t, manifest)
	if _, err := DiscoverAtlas(root, "haven", "packed"); err == nil {
		t.Fatal("missing variant")
	}
	if _, err := DiscoverAtlas(root, "rondo", "exact_zstd"); err == nil {
		t.Fatal("missing map")
	}
	path := filepath.Join(root, "packed", "haven")
	if err := os.MkdirAll(path, 0700); err != nil {
		t.Fatal(err)
	}
	if _, err := DiscoverAtlas(root, "haven", "packed"); err == nil {
		t.Fatal("missing tile")
	}
}

func TestAtlasRejectsSymlink(t *testing.T) {
	root := bake(t, manifest)
	path := filepath.Join(root, "packed", "haven")
	if err := os.MkdirAll(path, 0700); err != nil {
		t.Fatal(err)
	}
	target := filepath.Join(t.TempDir(), "outside.ktile")
	writeFixture(t, target, "outside")
	if err := os.Symlink(target, filepath.Join(path, "0_0.ktile")); err != nil {
		t.Skip(err)
	}
	if _, err := DiscoverAtlas(root, "haven", "packed"); err == nil {
		t.Fatal("symlink escape")
	}
}

func TestAtlasReadDirValidation(t *testing.T) {
	root := bake(t, manifest)
	// Empty regular tile must be rejected via ReadDir entry Info().
	writeFixture(t, filepath.Join(root, "exact_zstd", "haven", "0_0.ktile"), "")
	if _, err := DiscoverAtlas(root, "haven", "exact_zstd"); err == nil {
		t.Fatal("accepted empty tile")
	}
	// Directory masquerading as tile must be rejected.
	if err := os.Remove(filepath.Join(root, "exact_zstd", "haven", "0_0.ktile")); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(root, "exact_zstd", "haven", "0_0.ktile"), 0700); err != nil {
		t.Fatal(err)
	}
	if _, err := DiscoverAtlas(root, "haven", "exact_zstd"); err == nil {
		t.Fatal("accepted directory as tile")
	}
}

func TestDiscoverAtlasCacheHitCloneAndInvalidation(t *testing.T) {
	root := t.TempDir()
	var rows []string
	for z := range 4 {
		for x := range 4 {
			name := fmt.Sprintf("erangel/%d_%d.ktile", x, z)
			cx := TileMetres*x + TileMetres/2
			cz := TileMetres*z + TileMetres/2
			rows = append(rows, fmt.Sprintf(
				`{"slug":"erangel","name":%q,"origin":[%d,0,%d],"bounds":[%d,-10,%d,%d,20,%d]}`,
				name, cx, cz, cx-TileMetres/2, cz-TileMetres/2, cx+TileMetres/2, cz+TileMetres/2))
			writeFixture(t, filepath.Join(root, "exact_zstd", name), "tile")
		}
	}
	manifestPath := filepath.Join(root, "packing.json")
	data := `{"tiles":[` + strings.Join(rows, ",") + `]}`
	writeFixture(t, manifestPath, data)

	first, err := DiscoverAtlas(root, "erangel", "exact_zstd")
	if err != nil {
		t.Fatal(err)
	}
	if len(first.Tiles) != 16 {
		t.Fatalf("got %d tiles, want 16", len(first.Tiles))
	}
	// Mutate caller's copy and confirm cache returns uncorrupted clone.
	delete(first.Tiles, Cell{0, 0})
	second, err := DiscoverAtlas(root, "erangel", "exact_zstd")
	if err != nil {
		t.Fatal(err)
	}
	if len(second.Tiles) != 16 {
		t.Fatalf("cache was mutated: got %d tiles", len(second.Tiles))
	}
	// Change packing.json mtime and content to invalid -> must invalidate cache.
	writeFixture(t, manifestPath, "{}")
	future := time.Now().Add(2 * time.Second)
	if err := os.Chtimes(manifestPath, future, future); err != nil {
		t.Fatal(err)
	}
	if _, err := DiscoverAtlas(root, "erangel", "exact_zstd"); err == nil {
		t.Fatal("expected cache invalidation error after packing.json change")
	}
}
