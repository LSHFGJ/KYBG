package recordinglibrary

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const (
	statePublishing = "publishing"
	statePublished  = "published"
)

type record struct {
	ID                  string          `json:"id"`
	RelPath             string          `json:"relPath"`
	StageRel            string          `json:"stageRel,omitempty"`
	FileID              string          `json:"fileId,omitempty"`
	ModTimeUnixNano     int64           `json:"modTimeUnixNano,omitempty"`
	Start               time.Time       `json:"start"`
	CreatedAt           time.Time       `json:"createdAt"`
	FrameOriginUnixNano int64           `json:"frameOriginUnixNano,omitempty"`
	Match               bool            `json:"match"`
	MatchID             string          `json:"matchId,omitempty"`
	Mode                string          `json:"mode,omitempty"`
	Map                 string          `json:"map,omitempty"`
	Size                uint64          `json:"size"`
	Pinned              bool            `json:"pinned"`
	State               string          `json:"state"`
	Review              json.RawMessage `json:"review,omitempty"`
}

func normalizeFrameOriginUnixNano(v int64) int64 {
	if v <= 0 {
		return 0
	}
	return v
}

type fileIdentity struct {
	fileID          string
	size            uint64
	modTimeUnixNano int64
}

func (id fileIdentity) matches(expected fileIdentity) bool {
	if expected.fileID == "" || id.fileID != expected.fileID {
		return false
	}
	if id.size != expected.size {
		return false
	}
	return expected.modTimeUnixNano == 0 || id.modTimeUnixNano == expected.modTimeUnixNano
}

func (r record) expectedIdentity() fileIdentity {
	return fileIdentity{
		fileID:          r.FileID,
		size:            r.Size,
		modTimeUnixNano: r.ModTimeUnixNano,
	}
}

type managedEntry struct {
	rec  record
	abs  string
	meta safeFileMeta
}

func recordFilePath(root, id string) string {
	return filepath.Join(root, metaDirName, recordsDirName, id+".json")
}

func writeRecordAtomic(root string, rec record) error {
	dir := filepath.Join(root, metaDirName, recordsDirName)
	data, err := json.Marshal(rec)
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dir, rec.ID+".*.tmp")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		_ = os.Remove(tmpName)
		return err
	}
	if err := tmp.Close(); err != nil {
		_ = os.Remove(tmpName)
		return err
	}
	if err := replaceFileAtomic(tmpName, recordFilePath(root, rec.ID)); err != nil {
		_ = os.Remove(tmpName)
		return err
	}
	return nil
}

func loadAllRecords(root string) ([]record, error) {
	dir := filepath.Join(root, metaDirName, recordsDirName)
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	out := make([]record, 0, len(entries))
	for _, entry := range entries {
		if entry.IsDir() || !strings.HasSuffix(entry.Name(), ".json") {
			continue
		}
		rec, err := readSingleRecord(filepath.Join(dir, entry.Name()))
		if err != nil {
			if errors.Is(err, ErrUnsafePath) {
				continue
			}
			return nil, err
		}
		out = append(out, rec)
	}
	return out, nil
}

func readSingleRecord(path string) (record, error) {
	if _, err := inspectSafeFile(path); err != nil {
		return record{}, err
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return record{}, err
	}
	var rec record
	if err := json.Unmarshal(data, &rec); err != nil {
		return record{}, err
	}
	return rec, nil
}

func reconcileRecords(root string) ([]managedEntry, error) {
	recs, err := loadAllRecords(root)
	if err != nil {
		return nil, err
	}
	entries := make([]managedEntry, 0, len(recs))
	for _, rec := range recs {
		entry, keep, err := reconcileOne(root, rec)
		if err != nil {
			return nil, err
		}
		if keep {
			entries = append(entries, entry)
		}
	}
	return entries, nil
}

func reconcileOne(root string, rec record) (managedEntry, bool, error) {
	if rec.State == statePublishing {
		finalizeLinkOverlap(root, rec)
	}
	targetAbs := filepath.Join(root, filepath.FromSlash(rec.RelPath))
	if err := checkPathComponents(root, targetAbs); err != nil {
		if errors.Is(err, ErrUnsafePath) || errors.Is(err, ErrNotOwned) {
			return managedEntry{}, false, nil
		}
		return managedEntry{}, false, err
	}
	meta, err := inspectSafeFile(targetAbs)
	if err != nil {
		return handleInspectError(root, rec, err)
	}
	if rec.State == statePublished && !meta.identity().matches(rec.expectedIdentity()) {
		_ = safeRemoveFile(recordFilePath(root, rec.ID))
		return managedEntry{}, false, nil
	}
	return finalizeValidEntry(root, rec, meta)
}

func handleInspectError(root string, rec record, err error) (managedEntry, bool, error) {
	if os.IsNotExist(err) {
		_ = safeRemoveFile(recordFilePath(root, rec.ID))
		return managedEntry{}, false, nil
	}
	if errors.Is(err, ErrUnsafePath) {
		return managedEntry{}, false, nil
	}
	return managedEntry{}, false, err
}

func finalizeValidEntry(root string, rec record, meta safeFileMeta) (managedEntry, bool, error) {
	if rec.State == statePublishing {
		rec.State = statePublished
		rec.StageRel = ""
		rec.FrameOriginUnixNano = normalizeFrameOriginUnixNano(rec.FrameOriginUnixNano)
		rec.FileID = meta.fileID()
		rec.ModTimeUnixNano = meta.modTime.UnixNano()
		rec.Size = meta.size
		if err := writeRecordAtomic(root, rec); err != nil {
			return managedEntry{}, false, err
		}
	}
	targetAbs := filepath.Join(root, filepath.FromSlash(rec.RelPath))
	return managedEntry{rec: rec, abs: targetAbs, meta: meta}, true, nil
}

func finalizeLinkOverlap(root string, rec record) {
	if rec.StageRel == "" {
		return
	}
	stageAbs := filepath.Join(root, filepath.FromSlash(rec.StageRel))
	targetAbs := filepath.Join(root, filepath.FromSlash(rec.RelPath))
	fiStage, errA := os.Lstat(stageAbs)
	fiTarget, errB := os.Lstat(targetAbs)
	if errA != nil || errB != nil {
		return
	}
	if !fiStage.Mode().IsRegular() || !fiTarget.Mode().IsRegular() {
		return
	}
	if os.SameFile(fiStage, fiTarget) {
		_ = os.Remove(stageAbs)
	}
}
