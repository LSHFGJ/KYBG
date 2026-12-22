//go:build windows

package desktop

import (
	"testing"

	"github.com/egoist/mygo/ui"
)

func TestHasMap3DOverlayOpenFloatingPopovers(t *testing.T) {
	viewport := ui.Rect{X: 460, Y: 96, W: 700, H: 360}
	tests := []struct {
		name   string
		review reviewState
		want   bool
	}{
		{"closed recorder popover", reviewState{recorderStatusBounds: ui.Rect{X: 400, Y: 200, W: 240, H: 100}}, false},
		{"recorder open empty bounds", reviewState{recorderStatusOpen: true}, false},
		{"recorder inside sidebar", reviewState{recorderStatusOpen: true, recorderStatusBounds: ui.Rect{X: 120, Y: 500, W: 280, H: 110}}, false},
		{"recorder touching edge", reviewState{recorderStatusOpen: true, recorderStatusBounds: ui.Rect{X: 180, Y: 200, W: 280, H: 110}}, false},
		{"recorder overlapping", reviewState{recorderStatusOpen: true, recorderStatusBounds: ui.Rect{X: 200, Y: 380, W: 320, H: 110}}, true},
		{"title notice in titlebar", reviewState{titleNoticeOpen: true, titleNoticeBounds: ui.Rect{X: 470, Y: 48, W: 280, H: 40}}, false},
		{"title notice overlapping", reviewState{titleNoticeOpen: true, titleNoticeBounds: ui.Rect{X: 470, Y: 56, W: 280, H: 60}}, true},
		{"import menu below viewport", reviewState{importMenu: true, importMenuBounds: ui.Rect{X: 340, Y: 540, W: 200, H: 80}}, false},
		{"import menu overlapping", reviewState{importMenu: true, importMenuBounds: ui.Rect{X: 340, Y: 400, W: 200, H: 80}}, true},
		{"account menu inside sidebar", reviewState{accountMenu: true, accountMenuBounds: ui.Rect{X: 4, Y: 470, W: 240, H: 150}}, false},
		{"account menu overlapping", reviewState{accountMenu: true, accountMenuBounds: ui.Rect{X: 260, Y: 420, W: 240, H: 150}}, true},
		{"timeline popover below viewport", reviewState{timeline: reviewTimelineState{popoverOpen: true, popoverBounds: ui.Rect{X: 520, Y: 460, W: 240, H: 100}}}, false},
		{"timeline popover overlapping", reviewState{timeline: reviewTimelineState{popoverOpen: true, popoverBounds: ui.Rect{X: 520, Y: 380, W: 240, H: 100}}}, true},
		{"preview context menu overlapping", reviewState{previewMenuOpen: true, previewMenuBounds: ui.Rect{X: 540, Y: 180, W: 176, H: 40}}, true},
		{"modal dialog open", reviewState{settingsOpen: true}, true},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			a := app{review: tc.review}
			if got := a.hasMap3DOverlayOpen(viewport); got != tc.want {
				t.Fatalf("hasMap3DOverlayOpen() = %v, want %v", got, tc.want)
			}
		})
	}
}

func TestExpandMenuBounds(t *testing.T) {
	if got := expandMenuBounds(ui.Rect{}, reviewMenuMinWidth); got != (ui.Rect{}) {
		t.Fatalf("empty bounds = %+v, want zero rect", got)
	}
	narrow := expandMenuBounds(ui.Rect{X: 144, Y: 580, W: 32, H: 32}, reviewMenuMinWidth)
	wantNarrow := ui.Rect{X: 4, Y: 576, W: 176, H: 40}
	if narrow != wantNarrow {
		t.Fatalf("narrow menu bounds = %+v, want %+v", narrow, wantNarrow)
	}
	wide := expandMenuBounds(ui.Rect{X: 344, Y: 544, W: 192, H: 66}, reviewMenuMinWidth)
	wantWide := ui.Rect{X: 340, Y: 540, W: 200, H: 74}
	if wide != wantWide {
		t.Fatalf("wide menu bounds = %+v, want %+v", wide, wantWide)
	}
}
