//go:build windows

package desktop

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"

	"golang.org/x/sys/windows"
)

const (
	maxMap3DTelemetryPaths = 64
	map3dEnvPackDirVar     = "KYBG_MAP3D_DIR"
	map3dConfigDirName     = "KYBG"
	map3dConfigFileName    = "map3d.json"
	map3dDefaultSubdir     = "map3d"
	map3dManifestFileName  = "packing.json"
)

type map3dConfig struct {
	PackDir        string            `json:"packDir,omitempty"`
	TelemetryPaths map[string]string `json:"telemetryPaths,omitempty"`
	TelemetryOrder []string          `json:"telemetryOrder,omitempty"`
}

type map3dPackEnv struct {
	envDir       string
	exeDir       string
	localAppData string
}

type map3dPackProbe struct {
	Dir   string
	Valid bool
}

func map3dConfigPath() (string, error) {
	local, err := windows.KnownFolderPath(windows.FOLDERID_LocalAppData, 0)
	if err != nil {
		return "", err
	}
	return filepath.Join(local, map3dConfigDirName, map3dConfigFileName), nil
}

func loadMap3DConfig() (map3dConfig, error) {
	path, err := map3dConfigPath()
	if err != nil {
		return map3dConfig{}, err
	}
	return loadMap3DConfigFile(path)
}

func loadMap3DConfigFile(path string) (map3dConfig, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return map3dConfig{}, nil
		}
		return map3dConfig{}, err
	}
	var cfg map3dConfig
	if err := json.Unmarshal(data, &cfg); err != nil {
		return map3dConfig{}, err
	}
	cfg.normalize()
	return cfg, nil
}

func saveMap3DConfig(cfg map3dConfig) error {
	path, err := map3dConfigPath()
	if err != nil {
		return err
	}
	return saveMap3DConfigFile(path, cfg)
}

func saveMap3DConfigFile(path string, cfg map3dConfig) error {
	cfg.normalize()
	cfg.capTelemetryPaths(maxMap3DTelemetryPaths)
	data, err := json.MarshalIndent(cfg, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return err
	}
	return writeFileAtomic(dir, path, data)
}

func writeFileAtomic(dir, target string, data []byte) error {
	tmp, err := os.CreateTemp(dir, "map3d-*.tmp")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	cleanup := true
	defer func() {
		if cleanup {
			_ = os.Remove(tmpName)
		}
	}()
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Sync(); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Rename(tmpName, target); err != nil {
		return err
	}
	cleanup = false
	return nil
}

func (c *map3dConfig) normalize() {
	if trimmed := strings.TrimSpace(c.PackDir); trimmed != "" {
		c.PackDir = filepath.Clean(trimmed)
	} else {
		c.PackDir = ""
	}
	if len(c.TelemetryPaths) == 0 {
		c.TelemetryPaths = nil
		c.TelemetryOrder = nil
		return
	}
	c.syncTelemetryOrder()
}

func (c *map3dConfig) syncTelemetryOrder() {
	seen := make(map[string]struct{}, len(c.TelemetryPaths))
	order := make([]string, 0, len(c.TelemetryPaths))
	for _, id := range c.TelemetryOrder {
		if c.TelemetryPaths[id] == "" {
			continue
		}
		if _, dup := seen[id]; dup {
			continue
		}
		seen[id] = struct{}{}
		order = append(order, id)
	}
	var missing []string
	for id, path := range c.TelemetryPaths {
		if path == "" {
			delete(c.TelemetryPaths, id)
			continue
		}
		if _, ok := seen[id]; !ok {
			missing = append(missing, id)
		}
	}
	slices.Sort(missing)
	c.TelemetryOrder = append(order, missing...)
}

func (c *map3dConfig) capTelemetryPaths(limit int) {
	if limit <= 0 {
		c.TelemetryPaths = nil
		c.TelemetryOrder = nil
		return
	}
	c.syncTelemetryOrder()
	for len(c.TelemetryOrder) > limit {
		oldest := c.TelemetryOrder[0]
		c.TelemetryOrder = c.TelemetryOrder[1:]
		delete(c.TelemetryPaths, oldest)
	}
}

func (c *map3dConfig) recordTelemetryPath(recordingID, telemetryPath string) bool {
	recordingID = strings.TrimSpace(recordingID)
	telemetryPath = strings.TrimSpace(telemetryPath)
	if recordingID == "" || telemetryPath == "" {
		return false
	}
	if c.TelemetryPaths == nil {
		c.TelemetryPaths = make(map[string]string)
	}
	cleaned := filepath.Clean(telemetryPath)
	c.TelemetryPaths[recordingID] = cleaned
	c.TelemetryOrder = slices.DeleteFunc(c.TelemetryOrder, func(id string) bool { return id == recordingID })
	c.TelemetryOrder = append(c.TelemetryOrder, recordingID)
	c.capTelemetryPaths(maxMap3DTelemetryPaths)
	return true
}

func defaultMap3DPackEnv() map3dPackEnv {
	var env map3dPackEnv
	env.envDir = strings.TrimSpace(os.Getenv(map3dEnvPackDirVar))
	if exe, err := os.Executable(); err == nil {
		env.exeDir = filepath.Dir(exe)
	}
	if local, err := windows.KnownFolderPath(windows.FOLDERID_LocalAppData, 0); err == nil {
		env.localAppData = local
	}
	return env
}

func resolveMap3DPackDir(configured string, env map3dPackEnv) string {
	if trimmed := strings.TrimSpace(configured); trimmed != "" {
		return filepath.Clean(trimmed)
	}
	if trimmed := strings.TrimSpace(env.envDir); trimmed != "" {
		return filepath.Clean(trimmed)
	}
	var candidates []string
	if env.exeDir != "" {
		candidates = append(candidates, filepath.Join(env.exeDir, map3dDefaultSubdir))
	}
	if env.localAppData != "" {
		candidates = append(candidates, filepath.Join(env.localAppData, map3dConfigDirName, map3dDefaultSubdir))
	}
	for _, dir := range candidates {
		if hasMap3DManifest(dir) {
			return dir
		}
	}
	for _, dir := range candidates {
		if dirExists(dir) {
			return dir
		}
	}
	if len(candidates) > 0 {
		return candidates[len(candidates)-1]
	}
	return ""
}

func hasMap3DManifest(dir string) bool {
	if dir == "" {
		return false
	}
	info, err := os.Stat(filepath.Join(dir, map3dManifestFileName))
	return err == nil && info.Mode().IsRegular() && info.Size() > 0
}

func dirExists(dir string) bool {
	if dir == "" {
		return false
	}
	info, err := os.Stat(dir)
	return err == nil && info.IsDir()
}

func probeMap3DPack(configured string) map3dPackProbe {
	dir := resolveMap3DPackDir(configured, defaultMap3DPackEnv())
	return map3dPackProbe{Dir: dir, Valid: hasMap3DManifest(dir)}
}
