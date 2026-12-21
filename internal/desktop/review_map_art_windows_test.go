//go:build windows

package desktop

import (
	"os"
	"path/filepath"
	"testing"
)

func TestOpenReviewMapArtPrecedence(t *testing.T) {
	root := t.TempDir()
	packDir := filepath.Join(root, "pack")
	exeDir := filepath.Join(root, "exe")
	file := "erangel-pochinki.jpg"

	write := func(path, content string) {
		t.Helper()
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
			t.Fatal(err)
		}
	}

	readOpened := func() string {
		t.Helper()
		f, err := openReviewMapArt(packDir, exeDir, file)
		if err != nil {
			t.Fatalf("openReviewMapArt failed: %v", err)
		}
		defer func() { _ = f.Close() }()
		data, err := os.ReadFile(f.Name())
		if err != nil {
			t.Fatal(err)
		}
		return string(data)
	}

	write(filepath.Join(exeDir, "review-map-art", file), "exe-legacy")
	if got := readOpened(); got != "exe-legacy" {
		t.Fatalf("got %q, want exe-legacy", got)
	}

	write(filepath.Join(exeDir, "assets", "maps", file), "exe-assets")
	if got := readOpened(); got != "exe-assets" {
		t.Fatalf("got %q, want exe-assets", got)
	}

	write(filepath.Join(packDir, "review-map-art", file), "pack-legacy")
	if got := readOpened(); got != "pack-legacy" {
		t.Fatalf("got %q, want pack-legacy", got)
	}

	write(filepath.Join(packDir, "assets", "maps", file), "pack-assets")
	if got := readOpened(); got != "pack-assets" {
		t.Fatalf("got %q, want pack-assets", got)
	}
}
