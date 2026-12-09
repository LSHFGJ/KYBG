//go:build windows

package desktop

import (
	"bytes"
	"crypto/md5"
	"encoding/hex"
	"image"
	_ "image/jpeg"
	_ "image/png"
	"io"
	"math"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"github.com/egoist/mygo/ui"
	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
)

const (
	steamID64IndividualBase uint64 = 76561197960265728

	steamAvatarMaxBytes  = 2 << 20
	steamAvatarMaxDim    = 1024
	steamAvatarMaxPixels = 1024 * 1024

	steamRegistryPath          = `Software\Valve\Steam`
	steamActiveProcessRegPath  = `Software\Valve\Steam\ActiveProcess`
	steamProcessStillActive    = 259
	steamProcessPathBufferSize = 4096
)

type reviewSteamAvatar struct {
	steamID   string
	ownerHash string
	bitmap    *ui.Bitmap

	avatarPath    string
	avatarSize    int64
	avatarModNano int64
}

func readReviewSteamAvatar(previous reviewSteamAvatar) reviewSteamAvatar {
	return readReviewSteamAvatarWith(previous, readActiveSteamSession)
}

func readReviewSteamAvatarWith(
	previous reviewSteamAvatar,
	readSession func() (steamPath, steamID string, ok bool),
) reviewSteamAvatar {
	steamPath, steamID, ok := readSession()
	ownerHash := steamOwnerHash(steamID)
	if !ok || steamPath == "" || ownerHash == "" {
		return reviewSteamAvatar{}
	}

	candidatePath, candidateInfo := findSteamAvatarFile(steamPath, steamID)
	if candidatePath == "" || candidateInfo == nil {
		return reviewSteamAvatar{steamID: steamID, ownerHash: ownerHash}
	}

	size := candidateInfo.Size()
	modNano := candidateInfo.ModTime().UnixNano()
	if sameReviewSteamAvatarFile(previous, steamID, ownerHash, candidatePath, size, modNano) {
		return previous
	}

	return reviewSteamAvatar{
		steamID:       steamID,
		ownerHash:     ownerHash,
		bitmap:        decodeSteamAvatarBitmap(candidatePath, candidateInfo),
		avatarPath:    candidatePath,
		avatarSize:    size,
		avatarModNano: modNano,
	}
}

func sameReviewSteamAvatarFile(previous reviewSteamAvatar, steamID, ownerHash, path string, size, modNano int64) bool {
	return previous.steamID == steamID &&
		previous.ownerHash == ownerHash &&
		previous.avatarPath == path &&
		previous.avatarSize == size &&
		previous.avatarModNano == modNano
}

// steamOwnerHash computes the lowercase MD5 hex digest of a 17-digit ASCII
// SteamID64 to match legacy PUBG replay RecordUserId metadata for local
// correlation only (not authentication).
func steamOwnerHash(steamID string) string {
	if !isASCIISteamID64(steamID) {
		return ""
	}
	sum := md5.Sum([]byte(steamID))
	return hex.EncodeToString(sum[:])
}

func isASCIISteamID64(steamID string) bool {
	if len(steamID) != 17 {
		return false
	}
	for i := 0; i < len(steamID); i++ {
		if steamID[i] < '0' || steamID[i] > '9' {
			return false
		}
	}
	return true
}

func readActiveSteamSession() (string, string, bool) {
	steamPath, activeUser, pid, ok := readSteamRegistrySession()
	if !ok || !isLiveSteamProcess(pid) {
		return "", "", false
	}

	// Re-read after verifying the process to ensure ActiveUser and pid did not
	// change mid-startup, logout, or account switch.
	steamPath2, activeUser2, pid2, ok := readSteamRegistrySession()
	if !ok || steamPath2 != steamPath || activeUser2 != activeUser || pid2 != pid {
		return "", "", false
	}

	steamID := steamID64FromAccountID(activeUser)
	if steamID == "" {
		return "", "", false
	}
	return steamPath, steamID, true
}

func readSteamRegistrySession() (steamPath string, activeUser uint32, pid uint32, ok bool) {
	steamPath, ok = readSteamInstallPath()
	if !ok {
		return "", 0, 0, false
	}
	activeUser, pid, ok = readSteamActiveProcess()
	if !ok {
		return "", 0, 0, false
	}
	return steamPath, activeUser, pid, true
}

func readSteamInstallPath() (string, bool) {
	steamKey, err := registry.OpenKey(registry.CURRENT_USER, steamRegistryPath, registry.QUERY_VALUE)
	if err != nil {
		return "", false
	}
	defer func() { _ = steamKey.Close() }()

	rawPath, _, err := steamKey.GetStringValue("SteamPath")
	if err != nil || strings.TrimSpace(rawPath) == "" {
		return "", false
	}
	cleanedPath := filepath.Clean(filepath.FromSlash(strings.TrimSpace(rawPath)))
	if !filepath.IsAbs(cleanedPath) {
		return "", false
	}
	return cleanedPath, true
}

func readSteamActiveProcess() (uint32, uint32, bool) {
	procKey, err := registry.OpenKey(registry.CURRENT_USER, steamActiveProcessRegPath, registry.QUERY_VALUE)
	if err != nil {
		return 0, 0, false
	}
	defer func() { _ = procKey.Close() }()

	activeUser, ok := readRegistryUint32(procKey, "ActiveUser")
	if !ok {
		return 0, 0, false
	}
	pid, ok := readRegistryUint32(procKey, "pid")
	if !ok {
		return 0, 0, false
	}
	return activeUser, pid, true
}

func readRegistryUint32(key registry.Key, name string) (uint32, bool) {
	val, _, err := key.GetIntegerValue(name)
	if err != nil || val == 0 || val > math.MaxUint32 {
		return 0, false
	}
	return uint32(val), true
}

func isLiveSteamProcess(pid uint32) bool {
	if pid == 0 {
		return false
	}
	handle, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION, false, pid)
	if err != nil {
		return false
	}
	defer func() { _ = windows.CloseHandle(handle) }()

	var exitCode uint32
	if err := windows.GetExitCodeProcess(handle, &exitCode); err != nil || exitCode != steamProcessStillActive {
		return false
	}

	var buf [steamProcessPathBufferSize]uint16
	size := uint32(len(buf))
	if err := windows.QueryFullProcessImageName(handle, 0, &buf[0], &size); err != nil || size == 0 {
		return false
	}
	exePath := windows.UTF16ToString(buf[:size])
	return strings.EqualFold(filepath.Base(exePath), "steam.exe")
}

func steamID64FromAccountID(accountID uint32) string {
	if accountID == 0 {
		return ""
	}
	return strconv.FormatUint(steamID64IndividualBase+uint64(accountID), 10)
}

func findSteamAvatarFile(steamPath, steamID string) (string, os.FileInfo) {
	cacheDir := filepath.Join(steamPath, "config", "avatarcache")
	for _, ext := range []string{".png", ".jpg"} {
		candidate := filepath.Join(cacheDir, steamID+ext)
		info, err := os.Lstat(candidate)
		if err != nil || !info.Mode().IsRegular() {
			continue
		}
		return candidate, info
	}
	return "", nil
}

func decodeSteamAvatarBitmap(path string, expectedInfo os.FileInfo) *ui.Bitmap {
	data, ok := readBoundedAvatarBytes(path, expectedInfo)
	if !ok || !validAvatarBounds(data) {
		return nil
	}
	img, _, err := image.Decode(bytes.NewReader(data))
	if err != nil {
		return nil
	}
	return ui.NewBitmap(img)
}

func readBoundedAvatarBytes(path string, expectedInfo os.FileInfo) ([]byte, bool) {
	if expectedInfo.Size() <= 0 || expectedInfo.Size() > steamAvatarMaxBytes {
		return nil, false
	}
	f, ok := openVerifiedRegularFile(path, expectedInfo)
	if !ok {
		return nil, false
	}
	defer func() { _ = f.Close() }()

	data, err := io.ReadAll(io.LimitReader(f, steamAvatarMaxBytes+1))
	if err != nil || len(data) == 0 || len(data) > steamAvatarMaxBytes {
		return nil, false
	}
	return data, true
}

func openVerifiedRegularFile(path string, expectedInfo os.FileInfo) (*os.File, bool) {
	f, err := os.Open(path)
	if err != nil {
		return nil, false
	}
	statInfo, err := f.Stat()
	if err != nil || !statInfo.Mode().IsRegular() || !os.SameFile(expectedInfo, statInfo) {
		_ = f.Close()
		return nil, false
	}
	return f, true
}

func validAvatarBounds(data []byte) bool {
	cfg, _, err := image.DecodeConfig(bytes.NewReader(data))
	if err != nil || cfg.Width <= 0 || cfg.Height <= 0 {
		return false
	}
	if cfg.Width > steamAvatarMaxDim || cfg.Height > steamAvatarMaxDim {
		return false
	}
	return cfg.Width <= steamAvatarMaxPixels/cfg.Height
}
