//go:build windows

package desktop

import (
	"context"
	"errors"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/LSHFGJ/KYBG/internal/timelinealign"
)

func reviewErrorMessage(err error) string {
	for _, item := range []struct {
		cause   error
		message func() string
	}{
		{context.DeadlineExceeded, locales.ErrorRequestTimeout},
		{recordinglibrary.ErrReviewChanged, locales.ErrorChanged},
		{recordinglibrary.ErrNotOwned, locales.ErrorNotOwned},
		{timelinealign.ErrOutOfBounds, locales.ErrorAnchorBounds},
		{timelinealign.ErrNonChronological, locales.ErrorAnchorOrder},
		{timelinealign.ErrAnchorsTooClose, locales.ErrorAnchorSpacing},
		{timelinealign.ErrDriftExceeded, locales.ErrorAnchorDrift},
		{pubgapi.ErrInvalidMatchID, locales.ErrorMatchID},
		{pubgapi.ErrMatchNotFound, locales.ErrorMatchNotFound},
		{pubgapi.ErrRateLimited, locales.ErrorRateLimit},
		{errReviewPlayback, locales.ErrorPlayback},
		{matchreview.ErrSource, locales.ErrorSource},
		{matchreview.ErrDetectedMatch, locales.ErrorDetectedMatch},
		{matchreview.ErrTelemetry, locales.ErrorTelemetry},
		{matchreview.ErrMatch, locales.ErrorMatch},
		{matchreview.ErrPlayer, locales.ErrorPlayer},
		{matchreview.ErrMedia, locales.ErrorMedia},
		{matchreview.ErrAnchor, locales.ErrorAnchors},
		{matchreview.ErrAutomatic, locales.AlignmentRequired},
		{matchreview.ErrPosition, locales.ErrorPosition},
		{matchreview.ErrLimit, locales.ErrorLimit},
	} {
		if errors.Is(err, item.cause) {
			return item.message()
		}
	}
	return locales.ErrorReview()
}
