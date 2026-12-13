//go:build windows

package desktop

import (
	"fmt"
	"os"
	"path/filepath"
	"testing"
)

func TestMap3DConfigAtomicRoundtripAndCap(t *testing.T) {
	root := t.TempDir()
	path := filepath.Join(root, "KYBG", "map3d.json")
	packDir := filepath.Join(root, "packs", "pubg")
	var cfg map3dConfig
	cfg.PackDir = packDir
	for i := range 70 {
		id := fmt.Sprintf("rec-%02d", i)
		cfg.recordTelemetryPath(id, filepath.Join(root, "telemetry", id+".json"))
	}
	if err := saveMap3DConfigFile(path, cfg); err != nil {
		t.Fatalf("save config: %v", err)
	}
	loaded, err := loadMap3DConfigFile(path)
	if err != nil {
		t.Fatalf("load config: %v", err)
	}
	if loaded.PackDir != filepath.Clean(packDir) {
		t.Fatalf("pack dir: want %q, got %q", filepath.Clean(packDir), loaded.PackDir)
	}
	if len(loaded.TelemetryPaths) != maxMap3DTelemetryPaths {
		t.Fatalf("telemetry path count: want %d, got %d", maxMap3DTelemetryPaths, len(loaded.TelemetryPaths))
	}
	for i := range 6 {
		evicted := fmt.Sprintf("rec-%02d", i)
		if _, found := loaded.TelemetryPaths[evicted]; found {
			t.Fatalf("expected %q to be evicted", evicted)
		}
	}
	for i := 6; i < 70; i++ {
		kept := fmt.Sprintf("rec-%02d", i)
		if _, found := loaded.TelemetryPaths[kept]; !found {
			t.Fatalf("expected %q to be retained", kept)
		}
	}
}

func TestMap3DConfigRecentUpdateNotEvicted(t *testing.T) {
	root := t.TempDir()
	var cfg map3dConfig
	for i := range maxMap3DTelemetryPaths {
		cfg.recordTelemetryPath(fmt.Sprintf("rec-%02d", i), filepath.Join(root, "t.json"))
	}
	cfg.recordTelemetryPath("rec-00", filepath.Join(root, "updated.json"))
	cfg.recordTelemetryPath("rec-new", filepath.Join(root, "new.json"))
	if _, found := cfg.TelemetryPaths["rec-00"]; !found {
		t.Fatal("recently updated rec-00 should not be evicted")
	}
	if _, found := cfg.TelemetryPaths["rec-01"]; found {
		t.Fatal("oldest rec-01 should be evicted")
	}
}

func TestResolveMap3DPackDirPrecedence(t *testing.T) {
	root := t.TempDir()
	exeDir := filepath.Join(root, "bin")
	localDir := filepath.Join(root, "local")
	envPack := filepath.Join(root, "env-pack")
	customPack := filepath.Join(root, "custom-pack")
	exePack := filepath.Join(exeDir, "map3d")
	localPack := filepath.Join(localDir, "KYBG", "map3d")
	if err := os.MkdirAll(exePack, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(localPack, 0o755); err != nil {
		t.Fatal(err)
	}
	writeManifest := func(dir string) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(dir, map3dManifestFileName), []byte(`{"tiles":[]}`), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	writeManifest(localPack)

	env := map3dPackEnv{envDir: envPack, exeDir: exeDir, localAppData: localDir}
	if got := resolveMap3DPackDir(customPack, env); got != filepath.Clean(customPack) {
		t.Fatalf("configured path should win, got %q", got)
	}
	if got := resolveMap3DPackDir("", env); got != filepath.Clean(envPack) {
		t.Fatalf("env dir should win when configured is empty, got %q", got)
	}

	env.envDir = ""
	if got := resolveMap3DPackDir("", env); got != localPack {
		t.Fatalf("local pack with manifest should win over empty exe pack, got %q", got)
	}
	writeManifest(exePack)
	if got := resolveMap3DPackDir("", env); got != exePack {
		t.Fatalf("exe pack with manifest should win over local pack, got %q", got)
	}
}
