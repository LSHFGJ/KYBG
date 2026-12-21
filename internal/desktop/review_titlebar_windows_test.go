//go:build windows

package desktop

import (
	"errors"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func TestResolveReviewTitleNotice(t *testing.T) {
	matchRec := recordinglibrary.Recording{
		ID:      "rec-1",
		Match:   true,
		MatchID: "12345678-1234-1234-1234-1234567890ab",
	}

	waiting := resolveReviewTitleNotice(&reviewState{selected: matchRec})
	if waiting.kind != reviewNoticeWarning || waiting.text != locales.TelemetryWaitingForPlayer() {
		t.Fatalf("got %+v, want warning %q", waiting, locales.TelemetryWaitingForPlayer())
	}

	loaded := resolveReviewTitleNotice(&reviewState{selected: matchRec, loaded: true})
	if loaded.kind != reviewNoticeNone {
		t.Fatalf("expected no notice when loaded, got %+v", loaded)
	}

	errNotice := resolveReviewTitleNotice(&reviewState{
		selected: matchRec,
		autoImports: map[string]reviewAutoImport{
			"rec-1": {err: errors.New("boom")},
		},
	})
	if errNotice.kind != reviewNoticeError || errNotice.text == "" {
		t.Fatalf("got %+v, want error notice", errNotice)
	}

	hidden := resolveReviewTitleNotice(&reviewState{
		selected:     matchRec,
		catalogError: "broken",
		settingsOpen: true,
	})
	if hidden.kind != reviewNoticeNone {
		t.Fatalf("expected hidden notice while dialog open, got %+v", hidden)
	}
}

func TestFormatReviewTitleMatchInfo(t *testing.T) {
	place, entrants, kills := 3, 28, 6
	damage := 742.4
	full := formatReviewTitleMatchInfo(
		recordinglibrary.Recording{ID: "r1", Map: "Baltic_Main", Mode: "Squad"},
		pubgapi.MatchSummary{
			Placement: &place, Entrants: &entrants, Kills: &kills, Damage: &damage,
			GameMode: "squad-fpp", MatchType: "competitive",
		},
		"2h ago",
	)
	if full.placement != "#3/28" || full.mapName != "Erangel" {
		t.Fatalf("unexpected title header: %+v", full)
	}
	wantMeta := "6 Kills · 742 DMG · Squad FPP · Ranked · 2h ago"
	if full.meta != wantMeta {
		t.Fatalf("got meta %q, want %q", full.meta, wantMeta)
	}

	minimal := formatReviewTitleMatchInfo(
		recordinglibrary.Recording{ID: "r2", Map: "Neon_Main", Mode: "Squad"},
		pubgapi.MatchSummary{},
		"12h ago",
	)
	if minimal.placement != "" || minimal.mapName != "Rondo" || minimal.meta != "Squad · 12h ago" {
		t.Fatalf("unexpected minimal match info: %+v", minimal)
	}
}
