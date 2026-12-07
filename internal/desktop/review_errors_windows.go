//go:build windows

package desktop

import (
	"context"
	"errors"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/LSHFGJ/KYBG/internal/timelinealign"
)

func reviewErrorMessage(err error) string {
	for _, item := range []struct {
		cause   error
		message string
	}{
		{context.DeadlineExceeded, "The telemetry request timed out. Check your connection and try again."},
		{recordinglibrary.ErrReviewChanged, "This review changed in another session. Reselect the recording to reload it, then try again."},
		{recordinglibrary.ErrNotOwned, "This recording is no longer available in the library. Refresh the recordings list."},
		{timelinealign.ErrOutOfBounds, "An anchor is outside the recording. Check the video position."},
		{timelinealign.ErrNonChronological, "Video positions must follow the same order as the selected events."},
		{timelinealign.ErrAnchorsTooClose, "Choose events at least five seconds apart."},
		{timelinealign.ErrDriftExceeded, "The positions do not agree. Find the same two events in the original video and try again."},
		{pubgapi.ErrInvalidMatchID, "Enter a valid Steam match UUID."},
		{pubgapi.ErrMatchNotFound, "The Steam match was not found."},
		{pubgapi.ErrRateLimited, "The PUBG API is rate limited. Try again later."},
		{errReviewPlayback, "Could not start review playback. Check the app and recording, then try again."},
		{matchreview.ErrSource, "Enter one local telemetry file or one Steam match UUID."},
		{matchreview.ErrTelemetry, "The match telemetry could not be read."},
		{matchreview.ErrMatch, "The game map or match time disagrees with this recording."},
		{matchreview.ErrPlayer, "Enter a player name that identifies one player in the match data."},
		{matchreview.ErrMedia, "The recording duration could not be read."},
		{matchreview.ErrAnchor, "Use two different visible events and their exact video times."},
		{matchreview.ErrPosition, "This event has no confirmed position in the recording."},
		{matchreview.ErrLimit, "There are too many events to save this review."},
	} {
		if errors.Is(err, item.cause) {
			return item.message
		}
	}
	return "The review operation failed. Check the selected recording and source, then try again."
}
