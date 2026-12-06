package recordinglibrary

import (
	"errors"
	"os"
	"path/filepath"
	"time"
)

const maxPublishAttempts = 10000

type publishSpec struct {
	absStage string
	info     Info
	suffix   int
}

// Publish atomically publishes a completed stage file into matches/ or sessions/ without overwriting.
func (l *Library) Publish(stage string, info Info) (string, error) {
	var targetPath string
	err := l.withLibraryLock(func() error {
		if err := ensureLayout(l.root); err != nil {
			return err
		}
		stageID, absStage, err := resolveStagePath(l.root, stage)
		if err != nil {
			return err
		}
		if _, err := inspectSafeFile(absStage); err != nil {
			return err
		}
		active, err := isActiveWriter(absStage)
		if err != nil {
			return err
		}
		if active {
			return ErrActiveStage
		}
		targetPath, err = l.publishStageLocked(stageID, absStage, info)
		if err != nil {
			return err
		}
		l.releaseStageLeaseLocked(stageID)
		return nil
	})
	return targetPath, err
}

func (l *Library) releaseStageLeaseLocked(stageID string) {
	if lease, ok := l.leases[stageID]; ok {
		_ = lease.release()
		delete(l.leases, stageID)
	}
	_ = safeRemoveFile(filepath.Join(l.root, metaDirName, leasesDirName, stageID+".lock"))
}

func (l *Library) publishStageLocked(stageID, absStage string, info Info) (string, error) {
	meta, err := inspectSafeFile(absStage)
	if err != nil {
		return "", err
	}
	if info.Start.IsZero() {
		info.Start = parseStageStart(stageID, meta.modTime)
	}
	stageRel, err := filepath.Rel(l.root, absStage)
	if err != nil {
		return "", err
	}
	var matchID string
	if info.Match {
		matchID = info.MatchID
	}
	rec := record{
		ID: stageID, StageRel: filepath.ToSlash(stageRel),
		Start: info.Start, CreatedAt: time.Now().UTC(),
		FrameOriginUnixNano: normalizeFrameOriginUnixNano(info.FrameOriginUnixNano),
		Match:               info.Match, MatchID: matchID, Mode: info.Mode, Map: info.Map,
		Size: meta.size, State: statePublishing,
	}
	return l.tryPublishSlotsLocked(absStage, rec, info)
}

func (l *Library) tryPublishSlotsLocked(absStage string, rec record, info Info) (string, error) {
	for suffix := 1; suffix <= maxPublishAttempts; suffix++ {
		spec := publishSpec{absStage: absStage, info: info, suffix: suffix}
		targetAbs, done, err := l.attemptPublishSlot(rec, spec)
		if err != nil {
			return "", err
		}
		if done {
			return targetAbs, nil
		}
	}
	return "", errors.New("recordinglibrary: exhausted unique target filenames")
}

func (l *Library) attemptPublishSlot(rec record, spec publishSpec) (string, bool, error) {
	rel := formatTargetRelPath(spec.info, spec.suffix)
	targetAbs := filepath.Join(l.root, filepath.FromSlash(rel))
	if _, err := os.Lstat(targetAbs); !errors.Is(err, os.ErrNotExist) {
		return "", false, nil
	}
	rec.RelPath = rel
	if err := writeRecordAtomic(l.root, rec); err != nil {
		return "", false, err
	}
	err := moveNoOverwrite(spec.absStage, targetAbs)
	if errors.Is(err, os.ErrExist) {
		_ = safeRemoveFile(recordFilePath(l.root, rec.ID))
		return "", false, nil
	}
	if err != nil {
		_ = safeRemoveFile(recordFilePath(l.root, rec.ID))
		return "", false, err
	}
	rec.State = statePublished
	rec.StageRel = ""
	if meta, metaErr := inspectSafeFile(targetAbs); metaErr == nil {
		rec.FileID = meta.fileID()
		rec.ModTimeUnixNano = meta.modTime.UnixNano()
		rec.Size = meta.size
	}
	if err := writeRecordAtomic(l.root, rec); err != nil {
		return "", false, err
	}
	return targetAbs, true, nil
}

// Abandon releases the stage lease and safely removes any abandoned un-published stage or partial file.
func (l *Library) Abandon(stage string) error {
	return l.withLibraryLock(func() error {
		if err := ensureLayout(l.root); err != nil {
			return err
		}
		stageID, absStage, err := resolveStagePath(l.root, stage)
		if err != nil {
			return err
		}
		if err := l.verifyAbandonLeaseLocked(stageID); err != nil {
			return err
		}
		partialPath := filepath.Join(filepath.Dir(absStage), stageID+partialExt)
		if err := removeAbandonedStageFile(partialPath); err != nil {
			return err
		}
		if err := removeAbandonedStageFile(absStage); err != nil {
			return err
		}
		if rec, recErr := readSingleRecord(recordFilePath(l.root, stageID)); recErr == nil && rec.State == statePublishing {
			_ = safeRemoveFile(recordFilePath(l.root, stageID))
		}
		l.releaseStageLeaseLocked(stageID)
		return nil
	})
}

func (l *Library) verifyAbandonLeaseLocked(stageID string) error {
	if _, owned := l.leases[stageID]; owned {
		return nil
	}
	leasePath := filepath.Join(l.root, metaDirName, leasesDirName, stageID+".lock")
	if _, err := os.Lstat(leasePath); errors.Is(err, os.ErrNotExist) {
		return nil
	}
	lease, err := acquireFileLock(leasePath, true)
	if err != nil {
		if errors.Is(err, errLockBusy) {
			return ErrActiveStage
		}
		return err
	}
	return lease.release()
}

func removeAbandonedStageFile(absStage string) error {
	if _, err := os.Lstat(absStage); errors.Is(err, os.ErrNotExist) {
		return nil
	}
	meta, err := inspectSafeFile(absStage)
	if err != nil {
		return err
	}
	active, err := isActiveWriter(absStage)
	if err != nil {
		return err
	}
	if active {
		return ErrActiveStage
	}
	err = safeRemoveMatched(absStage, meta.identity())
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	return err
}
