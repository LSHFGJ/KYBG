//go:build windows

package desktop

import (
	"context"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/autorecord"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo/ui"
)

func newSmokeApp(t *testing.T) *app {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	settings := autorecord.DefaultCaptureSettings()
	a := &app{
		ctx:     ctx,
		cancel:  cancel,
		done:    make(chan struct{}),
		heading: locales.RecorderConnected(),
		detail:  locales.RecorderStatusAvailable(),
		auto:    autorecord.Status{State: "waiting", Game: autorecord.GameLobby},
	}
	a.captureSettings.Store(&settings)
	a.ensureSignals()
	rec1 := recordinglibrary.Recording{
		ID: "rec-1", Match: true, Map: "Baltic_Main", Mode: "squad",
		MatchID: "match-1", Start: time.Now().Add(-10 * time.Minute),
	}
	rec2 := recordinglibrary.Recording{
		ID: "rec-2", Match: true, Map: "Desert_Main", Mode: "duo",
		MatchID: "match-2", Start: time.Now().Add(-30 * time.Minute),
	}
	p1, e1, k1, d1 := 2, 25, 5, 620.0
	p2, e2, k2, d2 := 1, 50, 9, 1140.0
	a.review = reviewState{
		ctx: ctx, cancel: cancel,
		map3d: newMap3DState(), recordings: []recordinglibrary.Recording{rec1, rec2},
		selected: rec1, loaded: true, catalogError: "Sample catalog warning",
		summaries: map[string]pubgapi.MatchSummary{
			"rec-1": {Placement: &p1, Entrants: &e1, Kills: &k1, Damage: &d1},
			"rec-2": {Placement: &p2, Entrants: &e2, Kills: &k2, Damage: &d2},
		},
		data: matchreview.Review{
			Duration: 20 * time.Minute,
			Events: []matchreview.Event{
				{ID: "e1", VideoTime: 3 * time.Minute, Label: "Eliminated Enemy", Seekable: true},
				{ID: "e2", VideoTime: 3*time.Minute + 5*time.Second, Label: "Knocked Enemy2", Seekable: true},
				{ID: "e3", VideoTime: 8 * time.Minute, Label: "Eliminated Enemy3", Seekable: true},
			},
		},
	}
	a.reviewAccounts.manual = []string{"Tester", "SecondAcc"}
	a.reviewAccounts.active = "Tester"
	a.syncBoundSignals()
	return a
}

func TestDesktopUISmokeInteractions(t *testing.T) {
	a := newSmokeApp(t)
	defer a.cancel()
	tt := ui.NewTester(a.view, 1240, 680)
	tt.Frame()

	exerciseSettingsAndDialogs(t, tt)
	exerciseHeaderAndStatus(t, tt)
	exerciseTimelineAndVideo(t, tt)
	exerciseMap3DControls(t, tt)
	exerciseTableAndResize(t, tt)

	if got := tt.Untracked(); len(got) > 0 {
		t.Fatalf("unexpected untracked signal reads: %v", got)
	}
	if got := tt.OwnedWrites(); len(got) > 0 {
		t.Fatalf("unexpected signal writes in component/effect: %v", got)
	}
	if got := tt.StoreWrites(); len(got) > 0 {
		t.Fatalf("unexpected store writes: %v", got)
	}
	if got := tt.StaticEffects(); len(got) > 0 {
		t.Fatalf("unexpected static effects: %v", got)
	}
}

func exerciseSettingsAndDialogs(t *testing.T, tt *ui.Tester) {
	t.Helper()
	for _, name := range []string{
		locales.Settings(), locales.SettingsGeneral(), locales.SettingsAdvanced(),
		locales.RecordingSettings(), "1920 × 1080", "2560 × 1440",
		"60", "120", locales.RecordingDefaults(), locales.Save(),
		locales.ImportTelemetry(), locales.FromTelemetryMatchID(), locales.Cancel(),
		locales.ImportTelemetry(), locales.FromTelemetryJSON(), locales.Cancel(),
	} {
		if err := tt.Click(name); err != nil {
			t.Fatalf("click %q failed: %v", name, err)
		}
		tt.Frame()
	}
	exerciseAccountMenus(t, tt)
}

func exerciseAccountMenus(t *testing.T, tt *ui.Tester) {
	t.Helper()
	for _, name := range []string{"Tester", locales.AddReviewAccount(), locales.Cancel()} {
		if err := tt.Click(name); err != nil {
			t.Fatalf("click %q failed: %v", name, err)
		}
		tt.Frame()
	}
	if err := tt.Click("Tester"); err != nil {
		t.Fatalf("reopen account menu failed: %v", err)
	}
	tt.Frame()
	if err := tt.Click(locales.RemoveReviewAccount()); err != nil {
		t.Fatalf("click remove account failed: %v", err)
	}
	tt.Frame()
	if err := tt.Click(locales.Cancel()); err != nil {
		t.Fatalf("cancel remove account failed: %v", err)
	}
	tt.Frame()
}

func exerciseHeaderAndStatus(t *testing.T, tt *ui.Tester) {
	t.Helper()
	if err := tt.Click("Sample catalog warning"); err != nil {
		t.Fatalf("click title notice failed: %v", err)
	}
	tt.Frame()
	tt.Key(0, ui.KeyEscape)
	tt.Frame()

	if err := tt.Click(locales.RecordingReady()); err != nil {
		t.Fatalf("click recorder badge failed: %v", err)
	}
	tt.Frame()
	tt.Key(0, ui.KeyEscape)
	tt.Frame()
}

func exerciseTimelineAndVideo(t *testing.T, tt *ui.Tester) {
	t.Helper()
	for _, name := range []string{"Solo", "Team", "Next event", "Previous event"} {
		_ = tt.Click(name)
		tt.Frame()
	}
	// Right-click video surface to open the context menu.
	tt.MoveTo(ui.Point{X: 600, Y: 220})
	tt.Frame()
	tt.RightClickAt(ui.Point{X: 600, Y: 220})
	tt.Frame()
	if _, ok := tt.Find(locales.OpenSeparatePlayer()); !ok {
		t.Fatalf("expected video context menu item %q to open", locales.OpenSeparatePlayer())
	}
	tt.Key(0, ui.KeyEscape)
	tt.Frame()

	// Hover timeline marker cluster (3m / 20m = 15%) and verify popover opens & closes.
	if r, ok := tt.Find(locales.GameTimeline()); ok {
		y := r.Y + r.H - 14
		markerX := r.X + timelineTrackPadX + (r.W-2*timelineTrackPadX)*0.15
		tt.MoveTo(ui.Point{X: markerX, Y: y})
		tt.Frame()
		if _, opened := tt.Find("Eliminated Enemy"); !opened {
			t.Fatalf("expected timeline marker popover to open on hover")
		}
		tt.ClickAt(ui.Point{X: markerX, Y: y})
		tt.Frame()
		if _, pinned := tt.Find("Knocked Enemy2"); !pinned {
			t.Fatalf("expected timeline marker popover to stay pinned after clicking cluster")
		}
		tt.Key(0, ui.KeyEscape)
		tt.Frame()
		tt.MoveTo(ui.Point{X: 0, Y: 0})
		tt.Advance(300 * time.Millisecond)
		tt.Frame()
	}
}

func exerciseMap3DControls(t *testing.T, tt *ui.Tester) {
	t.Helper()
	if err := tt.Click(map3dModeMapLabel); err != nil {
		t.Fatalf("click 3D Map failed: %v", err)
	}
	tt.Frame()
	for _, name := range []string{
		map3dFollowLabel, map3dHideRoofsLabel, map3dCreasesLabel, map3dSSAOlabel,
		map3dBasemapLabel, map3dZonesLabel, map3dFullTrailLabel, map3dLOSLabel,
		map3dResetCameraLabel, map3dFloorLabel, map3dFloorOptions[1],
	} {
		if err := tt.Click(name); err != nil {
			t.Fatalf("click 3D control %q failed: %v", name, err)
		}
		tt.Frame()
	}
	if err := tt.Click(map3dModeSplitLabel); err != nil {
		t.Fatalf("click Split failed: %v", err)
	}
	tt.Frame()
	if err := tt.Click(map3dModeVideoLabel); err != nil {
		t.Fatalf("click Video failed: %v", err)
	}
	tt.Frame()
}

func exerciseTableAndResize(t *testing.T, tt *ui.Tester) {
	t.Helper()
	_ = tt.Click(locales.StarThisGame())
	tt.Frame()
	checkSidebarColumnsVisible(t, tt)
	if splitter, ok := tt.Find(locales.ResizeMatchHistory()); ok {
		mid := ui.Point{X: splitter.X + splitter.W/2, Y: splitter.Y + splitter.H/2}
		tt.Drag(mid, ui.Point{X: mid.X + 80, Y: mid.Y})
		tt.Frame()
		tt.Drag(ui.Point{X: mid.X + 80, Y: mid.Y}, mid)
		tt.Frame()
		checkSidebarColumnsVisible(t, tt)
	}
	tt.Resize(1400, 760)
	tt.Frame()
	tt.Resize(1080, 540)
	tt.Frame()
	checkSidebarColumnsVisible(t, tt)
}

func checkSidebarColumnsVisible(t *testing.T, tt *ui.Tester) {
	t.Helper()
	history, ok := tt.Find(locales.MatchHistory())
	if !ok {
		t.Fatalf("match history sidebar not found")
	}
	star, ok := tt.Find(locales.StarThisGame())
	if !ok || star.X < history.X || star.X+star.W > history.X+history.W {
		t.Fatalf("star column out of sidebar bounds: star=%+v history=%+v", star, history)
	}
	played, ok := tt.Find(locales.PlayedColumn())
	if !ok || played.X < history.X || played.X+played.W > history.X+history.W {
		t.Fatalf("played column out of sidebar bounds: played=%+v history=%+v", played, history)
	}
}
