//go:build windows

package desktop

import (
	"errors"
	"slices"
	"strings"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func validateReviewSource(source matchreview.ImportSource) error {
	if strings.TrimSpace(source.Player) == "" {
		return errors.New(locales.ErrorPlayerRequired())
	}
	if (strings.TrimSpace(source.Path) == "") == (strings.TrimSpace(source.MatchID) == "") {
		return errors.New(locales.ErrorSourceRequired())
	}
	return nil
}

func reviewAutomaticallyAligned(data matchreview.Review) bool {
	return data.Automatic && slices.ContainsFunc(data.Events, func(event matchreview.Event) bool {
		return event.Seekable
	})
}

func matchRecordings(recordings []recordinglibrary.Recording) []recordinglibrary.Recording {
	matches := make([]recordinglibrary.Recording, 0, len(recordings))
	for _, recording := range recordings {
		if recording.Match {
			matches = append(matches, recording)
		}
	}
	return matches
}
