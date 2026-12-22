//go:build windows

package desktop

import (
	"context"
	"errors"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/LSHFGJ/KYBG/internal/timelinealign"
)

func TestReviewPlaybackArgumentsAndErrors(t *testing.T) {
	root := t.TempDir()
	target := reviewPlaybackTarget{id: "recording-id", root: root, position: 1250 * time.Millisecond}
	want := []string{"--review-recording", "recording-id", "--recordings-dir", root, "--review-offset-ms", "1250"}
	if got := reviewPlayerArgs(target); !slices.Equal(want, got) {
		t.Errorf("playback arguments = %q, want %q", got, want)
	}
	for _, tc := range []struct {
		err  error
		word string
	}{
		{context.DeadlineExceeded, "timed out"},
		{recordinglibrary.ErrReviewChanged, "changed"},
		{recordinglibrary.ErrNotOwned, "no longer available"},
	} {
		if message := reviewErrorMessage(tc.err); !strings.Contains(message, tc.word) {
			t.Errorf("message for %v = %q, want %q", tc.err, message, tc.word)
		}
	}
}

func TestDetectedMatchImportPolicy(t *testing.T) {
	const id = "02345678-1234-4567-8123-456789abcdef"
	a := &app{review: reviewState{selected: recordinglibrary.Recording{ID: "recording", MatchID: id, Match: true}}}
	if a.canImportReview() {
		t.Fatal("manual import enabled for a detected match")
	}
	owners := map[string]reviewMatchOwner{id: {player: "Tester"}}
	if player := reviewAutoImportPlayer(a.review.selected, owners); player != "Tester" {
		t.Fatalf("auto import player = %q", player)
	}
	if player := reviewAutoImportPlayer(a.review.selected, nil); player != "" {
		t.Fatalf("auto import inferred an unconfirmed player: %q", player)
	}
	a.review.selected.MatchID = ""
	if !a.canImportReview() {
		t.Fatal("manual import disabled for a recording without a detected match")
	}
}

func TestReviewErrorMessages(t *testing.T) {
	privatePath := filepath.Join(t.TempDir(), "test-private-recording.mp4")
	if message := reviewErrorMessage(errors.New("open " + privatePath + ": failed")); strings.Contains(message, "test-private-recording") {
		t.Fatalf("error exposed a private path: %s", message)
	}
	if message := reviewErrorMessage(errors.Join(matchreview.ErrAnchor, timelinealign.ErrAnchorsTooClose)); !strings.Contains(message, "five seconds") {
		t.Fatalf("anchor error not explained: %s", message)
	}
}

func TestReviewSourceValidation(t *testing.T) {
	for _, source := range []matchreview.ImportSource{
		{Player: "Player"}, {Player: "Player", Path: "file", MatchID: "id"}, {Path: "file"},
	} {
		if err := validateReviewSource(source); err == nil {
			t.Errorf("source accepted: %#v", source)
		}
	}
	for _, source := range []matchreview.ImportSource{{Player: "Player", Path: "file"}, {Player: "Player", MatchID: "id"}} {
		if err := validateReviewSource(source); err != nil {
			t.Errorf("valid source rejected: %v", err)
		}
	}
}
