package recordinglibrary

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// Maintain recovers unlocked completed stages, enforces MaxBytes and ReserveBytes by evicting oldest owned unpinned clips, and returns ErrNoSpace if quota cannot be met.
func (l *Library) Maintain() error {
	return l.withLibraryLock(func() error {
		return l.maintainLocked("")
	})
}

// MaintainKeeping performs Maintain while atomically protecting path for this operation only without mutating pin state.
func (l *Library) MaintainKeeping(path string) error {
	if strings.TrimSpace(path) == "" {
		return ErrNotOwned
	}
	return l.withLibraryLock(func() error {
		return l.maintainLocked(path)
	})
}

func (l *Library) maintainLocked(keepPath string) error {
	if err := ensureLayout(l.root); err != nil {
		return err
	}
	var keepMeta *safeFileMeta
	if keepPath != "" {
		meta, err := l.inspectKeepTargetLocked(keepPath)
		if err != nil {
			return err
		}
		keepMeta = &meta
	}
	if err := l.recoverStagesLocked(); err != nil {
		return err
	}
	entries, err := reconcileRecords(l.root)
	if err != nil {
		return err
	}
	keepID, err := resolveKeepID(entries, keepMeta)
	if err != nil {
		return err
	}
	return l.enforceQuotaLocked(entries, keepID)
}

func (l *Library) inspectKeepTargetLocked(keepPath string) (safeFileMeta, error) {
	abs, _, err := resolveUnderRoot(l.root, keepPath)
	if err != nil {
		return safeFileMeta{}, err
	}
	return inspectSafeFile(abs)
}

func resolveKeepID(entries []managedEntry, keepMeta *safeFileMeta) (string, error) {
	if keepMeta == nil {
		return "", nil
	}
	for _, entry := range entries {
		if entry.meta.identity().matches(keepMeta.identity()) {
			return entry.rec.ID, nil
		}
	}
	return "", ErrNotOwned
}

func (l *Library) recoverStagesLocked() error {
	stageDir := filepath.Join(l.root, metaDirName, stageDirName)
	dirEntries, err := os.ReadDir(stageDir)
	if err != nil {
		return err
	}
	for _, entry := range dirEntries {
		if entry.IsDir() {
			continue
		}
		name := entry.Name()
		full := filepath.Join(stageDir, name)
		switch {
		case strings.HasSuffix(name, partialExt):
			l.recoverPartialLocked(strings.TrimSuffix(name, partialExt), full)
		case strings.HasSuffix(name, ".mp4"):
			l.recoverOneStageLocked(strings.TrimSuffix(name, ".mp4"), full)
		}
	}
	l.pruneOrphanLeasesLocked()
	return nil
}

func (l *Library) hasOwnedStageEvidence(stageID string) bool {
	if _, active := l.leases[stageID]; active {
		return true
	}
	leasePath := filepath.Join(l.root, metaDirName, leasesDirName, stageID+".lock")
	if _, err := os.Lstat(leasePath); err == nil {
		return true
	}
	rec, err := readSingleRecord(recordFilePath(l.root, stageID))
	return err == nil && rec.State == statePublishing
}

func (l *Library) recoverPartialLocked(stageID, partialPath string) {
	if _, active := l.leases[stageID]; active {
		return
	}
	leasePath := filepath.Join(l.root, metaDirName, leasesDirName, stageID+".lock")
	if _, err := os.Lstat(leasePath); errors.Is(err, os.ErrNotExist) {
		return
	}
	lease, err := acquireFileLock(leasePath, true)
	if err != nil {
		return
	}
	meta, err := inspectSafeFile(partialPath)
	if err != nil {
		_ = lease.release()
		return
	}
	active, err := isActiveWriter(partialPath)
	_ = lease.release()
	if err != nil || active {
		return
	}
	if rmErr := safeRemoveMatched(partialPath, meta.identity()); rmErr != nil {
		return
	}
	stagePath := filepath.Join(l.root, metaDirName, stageDirName, stageID+".mp4")
	if _, statErr := os.Lstat(stagePath); errors.Is(statErr, os.ErrNotExist) {
		_ = safeRemoveFile(leasePath)
	}
}

type stageRecoveryPlan struct {
	ready       bool
	removeEmpty bool
	meta        safeFileMeta
	info        Info
}

func (l *Library) recoverOneStageLocked(stageID, stagePath string) {
	if _, active := l.leases[stageID]; active || !l.hasOwnedStageEvidence(stageID) {
		return
	}
	leasePath := filepath.Join(l.root, metaDirName, leasesDirName, stageID+".lock")
	lease, err := acquireFileLock(leasePath, true)
	if err != nil {
		return
	}
	plan := l.prepareStageRecovery(stageID, stagePath)
	_ = lease.release()
	if !plan.ready {
		return
	}
	if plan.removeEmpty {
		if safeRemoveMatched(stagePath, plan.meta.identity()) == nil {
			_ = safeRemoveFile(leasePath)
		}
		return
	}
	if _, pubErr := l.publishStageLocked(stageID, stagePath, plan.info); pubErr == nil {
		_ = safeRemoveFile(leasePath)
	}
}

func (l *Library) prepareStageRecovery(stageID, stagePath string) stageRecoveryPlan {
	if existing, err := readSingleRecord(recordFilePath(l.root, stageID)); err == nil && existing.State == statePublishing {
		finalizeLinkOverlap(l.root, existing)
	}
	meta, err := inspectSafeFile(stagePath)
	if err != nil {
		return stageRecoveryPlan{}
	}
	active, err := isActiveWriter(stagePath)
	if err != nil || active {
		return stageRecoveryPlan{}
	}
	if meta.size == 0 {
		return stageRecoveryPlan{ready: true, removeEmpty: true, meta: meta}
	}
	return stageRecoveryPlan{ready: true, meta: meta, info: recoveredStageInfo(l.root, stageID, meta.modTime)}
}

func recoveredStageInfo(root, stageID string, fallback time.Time) Info {
	if existing, err := readSingleRecord(recordFilePath(root, stageID)); err == nil && existing.State == statePublishing {
		return Info{
			Start: existing.Start,
			Match: existing.Match,
			Mode:  existing.Mode,
			Map:   existing.Map,
		}
	}
	return Info{Start: parseStageStart(stageID, fallback), Match: false}
}

func (l *Library) pruneOrphanLeasesLocked() {
	leaseDir := filepath.Join(l.root, metaDirName, leasesDirName)
	entries, err := os.ReadDir(leaseDir)
	if err != nil {
		return
	}
	for _, entry := range entries {
		if entry.IsDir() || !strings.HasSuffix(entry.Name(), ".lock") {
			continue
		}
		stageID := strings.TrimSuffix(entry.Name(), ".lock")
		if _, active := l.leases[stageID]; active || l.stageArtifactsExist(stageID) {
			continue
		}
		l.tryRemoveUnlockedLease(filepath.Join(leaseDir, entry.Name()))
	}
}

func (l *Library) stageArtifactsExist(stageID string) bool {
	stageDir := filepath.Join(l.root, metaDirName, stageDirName)
	if _, err := os.Lstat(filepath.Join(stageDir, stageID+".mp4")); !errors.Is(err, os.ErrNotExist) {
		return true
	}
	if _, err := os.Lstat(filepath.Join(stageDir, stageID+partialExt)); !errors.Is(err, os.ErrNotExist) {
		return true
	}
	return false
}

func (l *Library) tryRemoveUnlockedLease(leasePath string) {
	lease, err := acquireFileLock(leasePath, true)
	if err != nil {
		return
	}
	_ = lease.release()
	_ = safeRemoveFile(leasePath)
}
