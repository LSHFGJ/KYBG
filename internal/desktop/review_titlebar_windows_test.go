//go:build windows

package desktop

import (
	"errors"
	"testing"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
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

	fetching := resolveReviewTitleNotice(&reviewState{
		selected:            matchRec,
		autoImportRunningID: matchRec.ID,
	})
	if fetching.kind != reviewNoticeProgress || fetching.text != locales.TelemetryFetching() {
		t.Fatalf("got %+v, want progress %q", fetching, locales.TelemetryFetching())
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

func TestReviewNoticeVisualAvoidsPrimaryYellow(t *testing.T) {
	for _, palette := range []*sunbeam.Palette{sunbeam.Light(), sunbeam.Dark()} {
		for _, kind := range []reviewNoticeKind{reviewNoticeInfo, reviewNoticeWarning, reviewNoticeError} {
			icon, tint := reviewNoticeVisual(palette, kind)
			if icon == nil {
				t.Fatalf("expected non-nil icon for kind %d", kind)
			}
			if tint == palette.Primary {
				t.Fatalf("notice kind %d must not use Sunbeam Primary yellow", kind)
			}
		}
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
