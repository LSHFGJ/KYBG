package recordinglibrary

import (
	"bytes"
	"encoding/json"
	"errors"
)

// MaxReviewBytes bounds the review data associated with a recording.
const MaxReviewBytes = 128 << 10

var (
	ErrReviewChanged = errors.New("recording review changed")
	ErrInvalidReview = errors.New("invalid recording review")
)

// ReviewUpdate replaces the previous review only when it still matches Before.
type ReviewUpdate struct {
	Before []byte
	After  []byte
}

// LoadReview returns review data for a published, owned recording.
func (l *Library) LoadReview(id string) ([]byte, error) {
	var data []byte
	err := l.withLibraryLock(func() error {
		entry, err := l.recordingEntry(id)
		if err != nil {
			return err
		}
		if len(entry.rec.Review) > MaxReviewBytes {
			return ErrInvalidReview
		}
		data = entry.rec.Review
		return nil
	})
	return data, err
}

// SaveReview atomically updates the review while retaining the original recording.
func (l *Library) SaveReview(id string, update ReviewUpdate) error {
	if len(update.After) > MaxReviewBytes || !validReviewObject(update.After) {
		return ErrInvalidReview
	}
	return l.withLibraryLock(func() error {
		entry, err := l.recordingEntry(id)
		if err != nil {
			return err
		}
		if !bytes.Equal(update.Before, entry.rec.Review) {
			return ErrReviewChanged
		}
		entry.rec.Review = update.After
		return writeRecordAtomic(l.root, entry.rec)
	})
}

func validReviewObject(data []byte) bool {
	data = bytes.TrimSpace(data)
	return len(data) > 0 && data[0] == '{' && json.Valid(data)
}
