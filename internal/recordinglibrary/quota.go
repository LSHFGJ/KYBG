package recordinglibrary

import (
	"errors"
	"os"
	"path/filepath"
	"sort"
	"strings"
)

func (l *Library) enforceQuotaLocked(entries []managedEntry, keepID string) error {
	sortOldestFirst(entries)
	stageBytes, err := l.activeOwnedStageBytes()
	if err != nil {
		return err
	}
	ownedBytes := sumOwnedBytes(entries) + stageBytes
	freeBytes, err := diskFreeBytes(l.root)
	if err != nil {
		return err
	}
	for _, entry := range entries {
		if l.quotaSatisfied(ownedBytes, freeBytes) {
			return nil
		}
		if !canEvictEntry(entry, keepID) {
			continue
		}
		if !l.tryEvictEntryLocked(entry) {
			continue
		}
		ownedBytes = subtractFloor(ownedBytes, entry.meta.size)
		freeBytes, err = diskFreeBytes(l.root)
		if err != nil {
			return err
		}
	}
	if !l.quotaSatisfied(ownedBytes, freeBytes) {
		return ErrNoSpace
	}
	return nil
}

func (l *Library) tryEvictEntryLocked(entry managedEntry) bool {
	err := safeRemoveMatched(entry.abs, entry.meta.identity())
	if err == nil {
		_ = safeRemoveFile(recordFilePath(l.root, entry.rec.ID))
		return true
	}
	if errors.Is(err, ErrFileChanged) {
		_ = safeRemoveFile(recordFilePath(l.root, entry.rec.ID))
	}
	return false
}

func (l *Library) activeOwnedStageBytes() (uint64, error) {
	stageDir := filepath.Join(l.root, metaDirName, stageDirName)
	dirEntries, err := os.ReadDir(stageDir)
	if err != nil {
		return 0, err
	}
	var total uint64
	for _, entry := range dirEntries {
		if entry.IsDir() {
			continue
		}
		total += l.ownedActiveEntryBytes(stageDir, entry.Name())
	}
	return total, nil
}

func (l *Library) ownedActiveEntryBytes(stageDir, name string) uint64 {
	stageID, ok := stageArtifactID(name)
	if !ok {
		return 0
	}
	fullPath := filepath.Join(stageDir, name)
	if _, active := l.leases[stageID]; active {
		return safeStageFileSize(fullPath)
	}
	if l.hasActiveExternalStageLock(stageID, fullPath) {
		return safeStageFileSize(fullPath)
	}
	return 0
}

func stageArtifactID(name string) (string, bool) {
	if strings.HasSuffix(name, partialExt) {
		id := strings.TrimSuffix(name, partialExt)
		return id, id != ""
	}
	if strings.HasSuffix(name, ".mp4") {
		id := strings.TrimSuffix(name, ".mp4")
		return id, id != ""
	}
	return "", false
}

func (l *Library) hasActiveExternalStageLock(stageID, fullPath string) bool {
	leasePath := filepath.Join(l.root, metaDirName, leasesDirName, stageID+".lock")
	if _, err := os.Lstat(leasePath); errors.Is(err, os.ErrNotExist) {
		return false
	}
	lease, err := acquireFileLock(leasePath, true)
	if err != nil {
		return errors.Is(err, errLockBusy)
	}
	_ = lease.release()
	active, err := isActiveWriter(fullPath)
	return err == nil && active
}

func safeStageFileSize(path string) uint64 {
	meta, err := inspectSafeFile(path)
	if err == nil {
		return meta.size
	}
	if errors.Is(err, ErrUnsafePath) || errors.Is(err, os.ErrNotExist) {
		return 0
	}
	info, lstatErr := os.Lstat(path)
	if lstatErr != nil || !info.Mode().IsRegular() {
		return 0
	}
	return uint64(info.Size())
}

func canEvictEntry(entry managedEntry, keepID string) bool {
	if entry.rec.Pinned || entry.rec.ID == keepID {
		return false
	}
	active, err := isActiveWriter(entry.abs)
	return err == nil && !active
}

func (l *Library) quotaSatisfied(ownedBytes, freeBytes uint64) bool {
	if l.maxBytes > 0 && ownedBytes > l.maxBytes {
		return false
	}
	if l.reserveBytes > 0 && freeBytes < l.reserveBytes {
		return false
	}
	return true
}

func sumOwnedBytes(entries []managedEntry) uint64 {
	var total uint64
	for _, entry := range entries {
		total += entry.meta.size
	}
	return total
}

func subtractFloor(value, delta uint64) uint64 {
	if delta >= value {
		return 0
	}
	return value - delta
}

func sortOldestFirst(entries []managedEntry) {
	sort.Slice(entries, func(i, j int) bool {
		return compareEntryOrder(entries[i].rec, entries[j].rec) < 0
	})
}

func sortNewestFirst(entries []managedEntry) {
	sort.Slice(entries, func(i, j int) bool {
		return compareEntryOrder(entries[i].rec, entries[j].rec) > 0
	})
}

func compareEntryOrder(a, b record) int {
	if !a.Start.Equal(b.Start) {
		if a.Start.Before(b.Start) {
			return -1
		}
		return 1
	}
	if !a.CreatedAt.Equal(b.CreatedAt) {
		if a.CreatedAt.Before(b.CreatedAt) {
			return -1
		}
		return 1
	}
	return strings.Compare(a.RelPath, b.RelPath)
}
