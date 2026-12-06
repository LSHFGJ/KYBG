package recordinglibrary

import (
	"path/filepath"
	"strings"
	"time"
)

// Recording describes a validated, published recording currently owned by the library.
type Recording struct {
	ID                  string
	Path                string
	Start               time.Time
	FrameOriginUnixNano int64
	Match               bool
	MatchID             string
	Mode                string
	Map                 string
	Size                uint64
}

// Recordings returns published, currently owned recordings ordered newest first.
func (l *Library) Recordings() ([]Recording, error) {
	if l == nil {
		return nil, ErrLibraryClosed
	}
	var out []Recording
	err := l.withLibraryLock(func() error {
		entries, err := l.reconcilePublishedLocked()
		if err != nil {
			return err
		}
		sortNewestFirst(entries)
		out = make([]Recording, 0, len(entries))
		for _, entry := range entries {
			out = append(out, recordingFromEntry(entry))
		}
		return nil
	})
	return out, err
}

// Recording validates and returns the published, currently owned recording for id.
// It returns ErrNotOwned when the recording is missing, unpublished, unowned, or unsafe.
func (l *Library) Recording(id string) (Recording, error) {
	if l == nil {
		return Recording{}, ErrLibraryClosed
	}
	var found Recording
	err := l.withLibraryLock(func() error {
		entry, err := l.recordingEntry(id)
		if err != nil {
			return err
		}
		found = recordingFromEntry(entry)
		return nil
	})
	return found, err
}

func (l *Library) recordingEntry(id string) (managedEntry, error) {
	if !isValidRecordingID(id) {
		return managedEntry{}, ErrNotOwned
	}
	entries, err := l.reconcilePublishedLocked()
	if err != nil {
		return managedEntry{}, err
	}
	for _, entry := range entries {
		if entry.rec.ID == id {
			return entry, nil
		}
	}
	return managedEntry{}, ErrNotOwned
}

func (l *Library) reconcilePublishedLocked() ([]managedEntry, error) {
	recordsDir := filepath.Join(l.root, metaDirName, recordsDirName)
	if err := checkDirSafe(recordsDir); err != nil {
		return nil, err
	}
	entries, err := reconcileRecords(l.root)
	if err != nil {
		return nil, err
	}
	published := make([]managedEntry, 0, len(entries))
	for _, entry := range entries {
		if isPublishedOwnedEntry(entry) {
			published = append(published, entry)
		}
	}
	return published, nil
}

func isPublishedOwnedEntry(entry managedEntry) bool {
	if entry.meta.size == 0 || entry.rec.State != statePublished || !isValidRecordingID(entry.rec.ID) {
		return false
	}
	return isPublishedRelPath(entry.rec.RelPath)
}

func isPublishedRelPath(rel string) bool {
	return strings.HasPrefix(rel, matchesDirName+"/") || strings.HasPrefix(rel, sessionsDirName+"/")
}

func isValidRecordingID(id string) bool {
	trimmed := strings.TrimSpace(id)
	if trimmed == "" || id != trimmed {
		return false
	}
	if id == "." || id == ".." || strings.ContainsAny(id, "/\\") {
		return false
	}
	return !strings.ContainsRune(id, 0)
}

func recordingFromEntry(entry managedEntry) Recording {
	var matchID string
	if entry.rec.Match {
		matchID = entry.rec.MatchID
	}
	return Recording{
		ID:                  entry.rec.ID,
		Path:                entry.abs,
		Start:               entry.rec.Start,
		FrameOriginUnixNano: normalizeFrameOriginUnixNano(entry.rec.FrameOriginUnixNano),
		Match:               entry.rec.Match,
		MatchID:             matchID,
		Mode:                entry.rec.Mode,
		Map:                 entry.rec.Map,
		Size:                entry.meta.size,
	}
}
