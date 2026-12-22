//go:build windows

package desktop

import (
	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

func timelineIcon(svg *ui.SVG) {
	ui.Icon(svg).Style(s.Width(timelineControlIconSize), s.Height(timelineControlIconSize)).PassThrough(true).AccessHidden(true)
}

func timelineRoundBtnStyle() s.Attr {
	return s.Of(s.Width(timelineControlButtonSize), s.Height(timelineControlButtonSize),
		s.Radius(timelineControlButtonSize/2), s.NoShrink(true), s.Align(s.Center), s.Justify(s.Center), s.Cursor(s.CursorPointer),
		s.Dynamic(func() s.Attr {
			p := sunbeam.Colors()
			return s.Of(s.TextColor(p.MutedForeground), s.Hover(s.Background(p.FlatFaceHover), s.TextColor(p.Foreground)),
				s.Pressed(s.Background(p.FlatFacePressed), s.TextColor(p.Foreground)), s.Disabled(s.Opacity(0.4), s.TextColor(p.MutedForeground)))
		}))
}

func reviewTimelinePlayButton(tl *timelineController) {
	disabled := func() bool { return !tl.canEditSig.Get() || tl.curProps.TogglePlay == nil }
	label := func() string {
		if tl.playingSig.Get() {
			return locales.Pause()
		}
		return locales.Play()
	}
	ui.ButtonBase().Style(timelineRoundBtnStyle()).Label(label).Disabled(disabled).OnClick(func() {
		if !disabled() && tl.curProps.TogglePlay != nil {
			tl.curProps.TogglePlay(tl.c.Now())
		}
	}).Children(func() {
		ui.Show(tl.playingSig, func() { timelineIcon(timelinePauseIcon) }, func() { timelineIcon(timelinePlayIcon) })
	})
}

func reviewTimelineIconButton(b timelineIconBtn) {
	btn := ui.ButtonBase().Style(timelineRoundBtnStyle()).Label(b.label).Disabled(b.disabled).OnClick(func() {
		if !b.disabled() {
			b.onClick()
		}
	})
	sunbeam.Tooltip(btn, b.label).Children(func() { timelineIcon(b.icon) })
}

func reviewTimelineScopeToggle(tl *timelineController) {
	ui.Row().Style(s.Height(timelineControlButtonSize), s.Padding(2), s.Gap(2), s.Radius(timelineControlButtonSize/2), s.NoShrink(true),
		s.Background(func() s.Color { return sunbeam.Colors().FlatFace })).Role(ui.RoleGroup).Label("Timeline scope").Children(func() {
		timelineScopeSegment(tl, "Solo", false)
		timelineScopeSegment(tl, "Team", true)
	})
}

func timelineScopeSegment(tl *timelineController, label string, team bool) {
	const segH = timelineControlButtonSize - 4
	disabled := func() bool { return team && !tl.teamAvailSig.Get() }
	btn := ui.ButtonBase().Label(label).Disabled(disabled).Style(
		s.Height(segH), s.Radius(segH/2), s.PaddingX(sunbeam.SpaceTileInset), s.Align(s.Center), s.Justify(s.Center), s.Cursor(s.CursorPointer),
		s.Dynamic(func() s.Attr {
			p := sunbeam.Colors()
			if tl.teamModeSig.Get() == team && !disabled() {
				return s.Of(s.Background(p.FlatThumb), s.TextColor(p.Foreground))
			}
			return s.Of(s.TextColor(p.MutedForeground), s.Hover(s.Background(p.FlatFaceHover), s.TextColor(p.Foreground)), s.Disabled(s.Opacity(0.4), s.TextColor(p.MutedForeground)))
		}),
	).OnClick(func() { tl.setTeamMode(team) })
	if team {
		sunbeam.Tooltip(btn, "Team timeline requires squad telemetry")
	}
	btn.Children(func() {
		ui.Text(label).Style(s.SingleLine(true), s.FontSize(sunbeam.TypeCaption.Size), s.FontWeight(sunbeam.TypeLabelMD.Weight)).PassThrough(true)
	})
}

func renderTimelineClusterList(tl *timelineController, cluster timelineCluster) {
	shown := min(len(cluster.Markers), timelinePopoverMaxItems)
	for i := range shown {
		renderTimelinePopoverRow(tl, cluster.Markers[i])
	}
	if extra := len(cluster.Markers) - shown; extra > 0 {
		ui.Textf("+%d more events", extra).Style(s.FontSize(sunbeam.TypeCaption.Size),
			s.TextColor(func() s.Color { return sunbeam.Colors().MutedForeground }), s.Padding(0, 0, 0, sunbeam.SpaceTileInset))
	}
}

func renderTimelinePopoverRow(tl *timelineController, marker timelineMarker) {
	text := marker.Label
	if marker.Detail != "" {
		text = marker.Detail + " · " + marker.Label
	}
	ui.ButtonBase().Key(marker.ID).Label(text).Style(
		s.Width(s.Fill), s.Padding(sunbeam.SpaceUnit, sunbeam.SpaceTileInset), s.Radius(sunbeam.RadiusLG),
		s.Direction(s.Horizontal), s.Align(s.Center), s.Gap(sunbeam.SpaceTileInset), s.Cursor(s.CursorPointer),
		s.Dynamic(func() s.Attr { return s.Hover(s.Background(sunbeam.Colors().FlatFaceHover)) }),
	).OnClick(func() { jumpToTimelineMarker(tl.curProps, marker); tl.dismissPopover() }).Children(func() {
		ui.Box().Style(s.Width(8), s.Height(8), s.Radius(4), s.NoShrink(true),
			s.Background(func() s.Color { return timelineMarkerColor(sunbeam.Colors(), marker.Kind) }))
		ui.Text(reviewTimelineClock(marker.Time)).Style(s.SingleLine(true), s.NoShrink(true), s.FontFeatures("tnum"),
			s.FontSize(sunbeam.TypeCaption.Size), s.TextColor(func() s.Color { return sunbeam.Colors().MutedForeground }))
		ui.Text(text).Style(s.SingleLine(true), s.Grow(1), s.MinWidth(0),
			s.FontSize(sunbeam.TypeBodySM.Size), s.TextColor(func() s.Color { return sunbeam.Colors().Foreground }))
	})
}
