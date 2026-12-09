//go:build windows

package desktop

import (
	"bytes"
	"image"
	"image/color"
	"image/jpeg"
	"image/png"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestSteamID64FromAccountID(t *testing.T) {
	if got := steamID64FromAccountID(0); got != "" {
		t.Fatalf("steamID64FromAccountID(0) = %q, want empty", got)
	}
	if got := steamID64FromAccountID(1); got != "76561197960265729" {
		t.Fatalf("steamID64FromAccountID(1) = %q, want 76561197960265729", got)
	}
	if got := steamID64FromAccountID(^uint32(0)); got != "76561202255233023" {
		t.Fatalf("steamID64FromAccountID(max) = %q, want 76561202255233023", got)
	}
}

func TestSteamOwnerHash(t *testing.T) {
	steamID := steamID64FromAccountID(1)
	const want = "b7cb4ee39cf2ce48ddfa96b2283995b1"
	if got := steamOwnerHash(steamID); got != want {
		t.Fatalf("steamOwnerHash(%q) = %q, want %q", steamID, got, want)
	}
	if got := steamOwnerHash("7656119796026572"); got != "" {
		t.Fatalf("short steamID got %q, want empty", got)
	}
	if got := steamOwnerHash("7656119796026572a"); got != "" {
		t.Fatalf("non-digit steamID got %q, want empty", got)
	}
}

func TestReadReviewSteamAvatarMissingFile(t *testing.T) {
	steamDir, _, steamID := setupSyntheticAvatarCache(t, 1)
	got := readReviewSteamAvatarWith(reviewSteamAvatar{}, func() (string, string, bool) {
		return steamDir, steamID, true
	})
	const wantHash = "b7cb4ee39cf2ce48ddfa96b2283995b1"
	if got.steamID != steamID || got.ownerHash != wantHash || got.bitmap != nil {
		t.Fatalf("missing file: got (%q, %q, %v), want (%q, %q, nil)", got.steamID, got.ownerHash, got.bitmap, steamID, wantHash)
	}
}

func TestReadReviewSteamAvatarReusesUnchangedBitmap(t *testing.T) {
	steamDir, cacheDir, steamID := setupSyntheticAvatarCache(t, 123456)
	session := func() (string, string, bool) { return steamDir, steamID, true }

	pngPath := filepath.Join(cacheDir, steamID+".png")
	mustWriteAvatarFile(t, pngPath, syntheticPNG(t, 16, 16, color.RGBA{R: 20, G: 140, B: 220, A: 255}))

	got := readReviewSteamAvatarWith(reviewSteamAvatar{}, session)
	wantHash := steamOwnerHash(steamID)
	if got.steamID != steamID || got.ownerHash != wantHash || got.bitmap == nil {
		t.Fatalf("valid png: got (%q, %q, %v), want non-nil bitmap and hash %q", got.steamID, got.ownerHash, got.bitmap, wantHash)
	}
	reused := readReviewSteamAvatarWith(got, session)
	if reused.bitmap != got.bitmap || reused.ownerHash != wantHash {
		t.Fatalf("expected unchanged file to reuse bitmap pointer and ownerHash")
	}
}

func TestReadReviewSteamAvatarReloadsAndClears(t *testing.T) {
	steamDir, cacheDir, steamID := setupSyntheticAvatarCache(t, 123456)
	session := func() (string, string, bool) { return steamDir, steamID, true }

	pngPath := filepath.Join(cacheDir, steamID+".png")
	mustWriteAvatarFile(t, pngPath, syntheticPNG(t, 16, 16, color.RGBA{R: 20, G: 140, B: 220, A: 255}))
	first := readReviewSteamAvatarWith(reviewSteamAvatar{}, session)

	mustWriteAvatarFile(t, pngPath, syntheticPNG(t, 24, 24, color.RGBA{R: 220, G: 60, B: 40, A: 255}))
	future := time.Now().Add(2 * time.Second)
	mustChtimes(t, pngPath, future)
	updated := readReviewSteamAvatarWith(first, session)
	if updated.bitmap == nil || updated.bitmap == first.bitmap {
		t.Fatalf("expected updated png to produce a new bitmap")
	}

	cleared := readReviewSteamAvatarWith(updated, func() (string, string, bool) { return "", "", false })
	if cleared.steamID != "" || cleared.ownerHash != "" || cleared.bitmap != nil {
		t.Fatalf("unconfirmed session: got (%q, %q, %v), want empty", cleared.steamID, cleared.ownerHash, cleared.bitmap)
	}
}

func TestReadReviewSteamAvatarRejectsCorruptAndOversized(t *testing.T) {
	steamDir, cacheDir, steamID := setupSyntheticAvatarCache(t, 42)
	session := func() (string, string, bool) { return steamDir, steamID, true }
	jpgPath := filepath.Join(cacheDir, steamID+".jpg")

	mustWriteAvatarFile(t, jpgPath, []byte("not-an-image"))
	got := readReviewSteamAvatarWith(reviewSteamAvatar{}, session)
	if got.steamID != steamID || got.bitmap != nil {
		t.Fatalf("corrupt jpg: got (%q, %v), want (%q, nil)", got.steamID, got.bitmap, steamID)
	}

	mustWriteAvatarFile(t, jpgPath, syntheticJPEG(t, steamAvatarMaxDim+1, 16))
	mustChtimes(t, jpgPath, time.Now().Add(2*time.Second))
	got = readReviewSteamAvatarWith(got, session)
	if got.steamID != steamID || got.bitmap != nil {
		t.Fatalf("oversized dim jpg: got (%q, %v), want (%q, nil)", got.steamID, got.bitmap, steamID)
	}
}

func TestReadReviewSteamAvatarValidJPEG(t *testing.T) {
	steamDir, cacheDir, steamID := setupSyntheticAvatarCache(t, 42)
	jpgPath := filepath.Join(cacheDir, steamID+".jpg")
	mustWriteAvatarFile(t, jpgPath, syntheticJPEG(t, 32, 32))

	got := readReviewSteamAvatarWith(reviewSteamAvatar{}, func() (string, string, bool) {
		return steamDir, steamID, true
	})
	if got.steamID != steamID || got.bitmap == nil {
		t.Fatalf("valid jpg: got (%q, %v), want non-nil bitmap", got.steamID, got.bitmap)
	}
}

func setupSyntheticAvatarCache(t *testing.T, accountID uint32) (steamDir, cacheDir, steamID string) {
	t.Helper()
	steamDir = t.TempDir()
	cacheDir = filepath.Join(steamDir, "config", "avatarcache")
	if err := os.MkdirAll(cacheDir, 0o755); err != nil {
		t.Fatalf("mkdir avatarcache: %v", err)
	}
	return steamDir, cacheDir, steamID64FromAccountID(accountID)
}

func mustWriteAvatarFile(t *testing.T, path string, data []byte) {
	t.Helper()
	if err := os.WriteFile(path, data, 0o644); err != nil {
		t.Fatalf("write %s: %v", path, err)
	}
}

func mustChtimes(t *testing.T, path string, at time.Time) {
	t.Helper()
	if err := os.Chtimes(path, at, at); err != nil {
		t.Fatalf("chtimes %s: %v", path, err)
	}
}

func syntheticPNG(t *testing.T, w, h int, c color.Color) []byte {
	t.Helper()
	img := image.NewNRGBA(image.Rect(0, 0, w, h))
	for y := 0; y < h; y++ {
		for x := 0; x < w; x++ {
			img.Set(x, y, c)
		}
	}
	var buf bytes.Buffer
	if err := png.Encode(&buf, img); err != nil {
		t.Fatalf("encode png: %v", err)
	}
	return buf.Bytes()
}

func syntheticJPEG(t *testing.T, w, h int) []byte {
	t.Helper()
	img := image.NewRGBA(image.Rect(0, 0, w, h))
	var buf bytes.Buffer
	if err := jpeg.Encode(&buf, img, &jpeg.Options{Quality: 75}); err != nil {
		t.Fatalf("encode jpeg: %v", err)
	}
	return buf.Bytes()
}
