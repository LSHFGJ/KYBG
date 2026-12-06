package recordinglibrary

import (
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const (
	matchesDirName  = "matches"
	sessionsDirName = "sessions"
	metaDirName     = ".kybg"
	stageDirName    = "stage"
	leasesDirName   = "leases"
	recordsDirName  = "records"
	libraryLockName = "library.lock"
	partialExt      = ".partial"
	stageTimeLayout = "20060102T150405Z"
	clipTimeLayout  = "2006-01-02_15-04-05"
)

func ensureLayout(root string) error {
	if err := ensureSafeDir(root); err != nil {
		return err
	}
	dirs := []string{
		filepath.Join(root, matchesDirName),
		filepath.Join(root, sessionsDirName),
		filepath.Join(root, metaDirName),
		filepath.Join(root, metaDirName, stageDirName),
		filepath.Join(root, metaDirName, leasesDirName),
		filepath.Join(root, metaDirName, recordsDirName),
	}
	for _, dir := range dirs {
		if err := ensureSafeDir(dir); err != nil {
			return err
		}
	}
	return nil
}

func ensureSafeDir(dir string) error {
	err := checkDirSafe(dir)
	if err == nil {
		return nil
	}
	if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	if mkErr := os.MkdirAll(dir, 0o755); mkErr != nil {
		return mkErr
	}
	return checkDirSafe(dir)
}

func isStrictlyInside(rel string) bool {
	if rel == "." || rel == ".." || filepath.IsAbs(rel) {
		return false
	}
	return !strings.HasPrefix(rel, ".."+string(filepath.Separator))
}

func checkPathComponents(root, absTarget string) error {
	rel, err := filepath.Rel(root, absTarget)
	if err != nil || !isStrictlyInside(rel) {
		return ErrNotOwned
	}
	if err := checkDirSafe(root); err != nil {
		return err
	}
	cur := root
	for _, part := range strings.Split(filepath.Dir(rel), string(filepath.Separator)) {
		if part == "" || part == "." {
			continue
		}
		cur = filepath.Join(cur, part)
		if err := checkDirSafe(cur); err != nil {
			return err
		}
	}
	return nil
}

func resolveUnderRoot(root, rawPath string) (string, string, error) {
	if strings.TrimSpace(rawPath) == "" {
		return "", "", ErrNotOwned
	}
	candidate := filepath.Clean(rawPath)
	if !filepath.IsAbs(candidate) {
		candidate = filepath.Join(root, candidate)
	}
	abs, err := filepath.Abs(candidate)
	if err != nil {
		return "", "", err
	}
	if err := checkPathComponents(root, abs); err != nil {
		return "", "", err
	}
	rel, err := filepath.Rel(root, abs)
	if err != nil {
		return "", "", ErrNotOwned
	}
	return abs, filepath.ToSlash(rel), nil
}

func resolveStagePath(root, stage string) (string, string, error) {
	abs, _, err := resolveUnderRoot(root, stage)
	if err != nil {
		return "", "", err
	}
	stageDir := filepath.Join(root, metaDirName, stageDirName)
	if filepath.Dir(abs) != stageDir {
		return "", "", ErrNotOwned
	}
	base := filepath.Base(abs)
	if !strings.HasSuffix(base, ".mp4") || len(base) <= len(".mp4") {
		return "", "", ErrNotOwned
	}
	return strings.TrimSuffix(base, ".mp4"), abs, nil
}

func newStageID(now time.Time) (string, error) {
	if now.IsZero() {
		now = time.Now().UTC()
	}
	var buf [8]byte
	if _, err := rand.Read(buf[:]); err != nil {
		return "", err
	}
	return now.UTC().Format(stageTimeLayout) + "_" + hex.EncodeToString(buf[:]), nil
}

func parseStageStart(stageID string, fallback time.Time) time.Time {
	prefix, _, ok := strings.Cut(stageID, "_")
	if ok {
		if parsed, err := time.Parse(stageTimeLayout, prefix); err == nil {
			return parsed
		}
	}
	if !fallback.IsZero() {
		return fallback.UTC()
	}
	return time.Now().UTC()
}

func formatTargetRelPath(info Info, suffix int) string {
	dir := sessionsDirName
	if info.Match {
		dir = matchesDirName
	}
	start := info.Start
	if start.IsZero() {
		start = time.Now().UTC()
	}
	parts := []string{start.Format(clipTimeLayout)}
	if mapTok := sanitizeToken(info.Map); mapTok != "" {
		parts = append(parts, mapTok)
	}
	if modeTok := sanitizeToken(info.Mode); modeTok != "" {
		parts = append(parts, modeTok)
	}
	if len(parts) == 1 {
		parts = append(parts, classLabel(info.Match))
	}
	if suffix > 1 {
		parts = append(parts, fmt.Sprintf("%d", suffix))
	}
	name := strings.Join(parts, "_") + ".mp4"
	return filepath.ToSlash(filepath.Join(dir, name))
}

func classLabel(match bool) string {
	if match {
		return "match"
	}
	return "session"
}

func sanitizeToken(raw string) string {
	var b strings.Builder
	prevDash := true
	for _, r := range strings.ToLower(strings.TrimSpace(raw)) {
		if (r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') {
			b.WriteRune(r)
			prevDash = false
			continue
		}
		if !prevDash {
			b.WriteByte('-')
			prevDash = true
		}
	}
	out := strings.Trim(b.String(), "-")
	if len(out) > 32 {
		out = strings.TrimRight(out[:32], "-")
	}
	return out
}
