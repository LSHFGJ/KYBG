//go:build windows

package desktop

import (
	"fmt"
	"slices"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/egoist/mygo/ui"
)

const reviewPageSize = 8

func (a *app) reviewTelemetry(c *ui.Context) {
	r := &a.review
	_, height := c.Size()
	ui.Scroll(c).MaxHeight(max(0, height-28*sunbeam.SpaceUnit)).Gap(reviewGap).Children(func() {
		if r.message != "" {
			reviewMuted(c, r.message)
		}
		if !r.loaded && r.message == "" {
			reviewMuted(c, locales.NoTelemetry())
		}
		a.reviewImportControls(c)
		if r.loaded {
			sunbeam.Divider(c)
			a.reviewAlignmentControls(c)
		}
	})
}

func (a *app) reviewImportControls(c *ui.Context) {
	r := &a.review
	reviewMuted(c, locales.TelemetryInstructions())
	sunbeam.TextInput(c.Key("telemetry-path"), &r.path, locales.TelemetryPath()).Label(locales.TelemetryPath()).Disabled(r.busy)
	sunbeam.TextInput(c.Key("match-id"), &r.matchID, locales.MatchID()).Label(locales.MatchID()).Disabled(r.busy)
	if r.selected.MatchID != "" && sunbeam.GhostButton(c, locales.UseDetectedMatch()).Disabled(r.busy).Clicked() {
		r.useDetectedMatch()
	}
	sunbeam.TextInput(c.Key("player"), &r.player, locales.PlayerName()).Label(locales.PlayerName()).Disabled(r.busy)
	ui.Row(c).Gap(reviewGap).Children(func() {
		if sunbeam.Button(c, locales.ImportLocalFile()).Disabled(r.busy).Clicked() {
			a.importReview(true)
		}
		if sunbeam.Button(c, locales.FetchSteamMatch()).Disabled(r.busy).Clicked() {
			a.importReview(false)
		}
	})
}

func (a *app) reviewAlignmentControls(c *ui.Context) {
	r := &a.review
	reviewMuted(c, reviewAlignmentStatus(r.data))
	if reviewEventSeekable(r.data.Events, "start") &&
		sunbeam.GhostButton(c, locales.PlayFromMatchStart()).Disabled(r.busy).Clicked() {
		r.telemetryOpen = false
		a.playReview("start")
	}
	if reviewAutomaticallyAligned(r.data) {
		sunbeam.Accordion(c, &r.calibrationOpen, locales.ManualAlignment(), func() {
			a.reviewCalibration(c)
		})
		return
	}
	a.reviewCalibration(c)
}

func (a *app) reviewCalibration(c *ui.Context) {
	r := &a.review
	reviewMuted(c, locales.CalibrateInstructions())
	for i := range r.anchorID {
		reviewMuted(c, locales.Anchor(i+1, reviewEventLabel(r.data.Events, r.anchorID[i])))
		sunbeam.TextInput(c.Key(fmt.Sprintf("anchor-position-%d", i)), &r.anchorPosition[i], locales.AnchorPosition()).
			Label(locales.AnchorInput(i + 1)).Disabled(r.busy)
	}
	if sunbeam.Button(c, locales.Align()).Disabled(r.busy).Clicked() {
		a.alignReview()
	}
	start, end := reviewPageBounds(r.eventPage, len(r.data.Events))
	for _, event := range r.data.Events[start:end] {
		a.reviewEventRow(c, event)
	}
	reviewEventPager(c, &r.eventPage, len(r.data.Events), r.busy)
}

func reviewAutomaticallyAligned(data matchreview.Review) bool {
	return data.Automatic && slices.ContainsFunc(data.Events, func(event matchreview.Event) bool { return event.Seekable })
}

func reviewAlignmentStatus(data matchreview.Review) string {
	switch {
	case reviewAutomaticallyAligned(data):
		return locales.AlignmentAutomatic()
	case reviewAligned(data):
		return locales.AlignmentManual()
	default:
		return locales.AlignmentRequired()
	}
}

func (a *app) reviewEventRow(c *ui.Context, event matchreview.Event) {
	r := &a.review
	label := locales.TimelineEvent(formatReviewTime(event.GameTime), event.Label)
	reviewMuted(c.Key("event-label-"+event.ID), label)
	ui.Row(c.Key("event-controls-" + event.ID)).Gap(reviewGap).Children(func() {
		for i := range r.anchorID {
			button := sunbeam.GhostButton(c.Key(fmt.Sprintf("anchor-%d-%s", i, event.ID)), locales.SetAnchor(i+1))
			if button.Disabled(r.busy).Clicked() {
				r.anchorID[i] = event.ID
			}
		}
		if event.Seekable && sunbeam.GhostButton(c.Key("jump-"+event.ID), locales.JumpToEvent()).Disabled(r.busy).Clicked() {
			r.telemetryOpen = false
			a.playReview(event.ID)
		}
	})
}

func reviewEventPager(c *ui.Context, page *int, total int, busy bool) {
	if total <= reviewPageSize {
		return
	}
	ui.Row(c).AlignItems(ui.Center).Gap(reviewGap).Children(func() {
		if sunbeam.GhostButton(c, locales.PreviousPage()).Disabled(busy || *page == 0).Clicked() {
			*page--
		}
		reviewMuted(c, locales.PageOf(*page+1, (total+reviewPageSize-1)/reviewPageSize))
		if sunbeam.GhostButton(c, locales.NextPage()).Disabled(busy || (*page+1)*reviewPageSize >= total).Clicked() {
			*page++
		}
	})
}
