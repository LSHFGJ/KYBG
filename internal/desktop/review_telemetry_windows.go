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

const (
	reviewPageSize        = 8
	reviewAlignmentHeight = 150 * sunbeam.SpaceUnit
)

// reviewAlignmentButton opens the alignment dialog from the title bar.
func (a *app) reviewAlignmentButton(c *ui.Context) {
	r := &a.review
	button := sunbeam.GhostButton(c, locales.ReviewAlignment()).Disabled(r.busy || !r.loaded)
	if button.Clicked() {
		r.alignmentOpen = true
	}
	button.Expanded(r.alignmentOpen)
}

// reviewAlignmentDialog shows how the imported match is aligned, the manual
// anchors and the jump targets that resolve against that alignment.
func (a *app) reviewAlignmentDialog(c *ui.Context) {
	r := &a.review
	_, height := c.Size()
	sunbeam.Dialog(c, &r.alignmentOpen, locales.ReviewAlignment(), func() {
		if !r.loaded {
			reviewMuted(c, locales.NoTelemetry())
			reviewAlignmentClose(c, &r.alignmentOpen)
			return
		}
		reviewMuted(c, reviewAlignmentStatus(r.data))
		if r.message != "" {
			reviewMuted(c, r.message)
		}
		a.reviewAutomaticAlignment(c)
		a.reviewMatchStartJump(c)
		ui.Scroll(c).FillWidth().Grow(1).MinHeight(0).Gap(reviewGap).Children(func() {
			a.reviewAlignmentManuals(c)
		})
		reviewAlignmentClose(c, &r.alignmentOpen)
	}).MaxHeight(min(reviewAlignmentHeight, height-2*reviewInset))
}

// reviewAlignmentManuals keeps manual calibration behind the accordion while
// the review is already aligned to the recording clock.
func (a *app) reviewAlignmentManuals(c *ui.Context) {
	if reviewAutomaticallyAligned(a.review.data) {
		sunbeam.Accordion(c, &a.review.calibrationOpen, locales.ManualAlignment(), func() {
			a.reviewCalibration(c)
		})
		return
	}
	a.reviewCalibration(c)
}

// reviewAutomaticAlignment returns a manually calibrated review to its saved
// recording clock, which only exists when import found a trustworthy origin.
func (a *app) reviewAutomaticAlignment(c *ui.Context) {
	r := &a.review
	if !r.data.AutomaticAvailable || len(r.data.Anchors) == 0 {
		return
	}
	if sunbeam.Button(c, locales.UseAutomaticAlignment()).Disabled(r.busy).Clicked() {
		a.useAutomaticReviewAlignment()
	}
}

func (a *app) useAutomaticReviewAlignment() {
	r := &a.review
	service, id := r.service, r.selected.ID
	a.reviewWork(func() (func(), error) {
		data, err := service.UseAutomaticAlignment(id)
		return func() {
			a.setReviewData(data)
			r.message = locales.SavedAlignment()
			r.alignmentOpen = false
		}, err
	})
}

func (a *app) reviewMatchStartJump(c *ui.Context) {
	r := &a.review
	if !reviewEventSeekable(r.data.Events, "start") {
		return
	}
	if sunbeam.Button(c, locales.PlayFromMatchStart()).Disabled(r.busy).Clicked() {
		r.alignmentOpen = false
		a.playReview("start")
	}
}

func (a *app) reviewCalibration(c *ui.Context) {
	r := &a.review
	reviewMuted(c, locales.CalibrateInstructions())
	for i := range r.anchorID {
		reviewMuted(c, locales.Anchor(i+1, reviewEventLabel(r.data.Events, r.anchorID[i])))
		sunbeam.TextInput(c.Key(fmt.Sprintf("anchor-position-%d", i)), &r.anchorPosition[i], locales.AnchorPosition()).
			Label(locales.AnchorInput(i + 1)).Disabled(r.busy)
	}
	if sunbeam.PrimaryButton(c, locales.Align()).Disabled(r.busy).Clicked() {
		a.alignReview()
	}
	start, end := reviewPageBounds(r.eventPage, len(r.data.Events))
	for _, event := range r.data.Events[start:end] {
		a.reviewEventRow(c, event)
	}
	reviewEventPager(c, &r.eventPage, len(r.data.Events), r.busy)
}

func reviewAlignmentClose(c *ui.Context, open *bool) {
	ui.Row(c).Shrink(0).Justify(ui.End).Children(func() {
		if sunbeam.Button(c, locales.Close()).Clicked() {
			*open = false
		}
	})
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
			button := sunbeam.Button(c.Key(fmt.Sprintf("anchor-%d-%s", i, event.ID)), locales.SetAnchor(i+1))
			if button.Disabled(r.busy).Clicked() {
				r.anchorID[i] = event.ID
			}
		}
		if event.Seekable && sunbeam.Button(c.Key("jump-"+event.ID), locales.JumpToEvent()).Disabled(r.busy).Clicked() {
			r.alignmentOpen = false
			a.playReview(event.ID)
		}
	})
}

func reviewEventPager(c *ui.Context, page *int, total int, busy bool) {
	if total <= reviewPageSize {
		return
	}
	ui.Row(c).AlignItems(ui.Center).Gap(reviewGap).Children(func() {
		if sunbeam.Button(c, locales.PreviousPage()).Disabled(busy || *page == 0).Clicked() {
			*page--
		}
		reviewMuted(c, locales.PageOf(*page+1, (total+reviewPageSize-1)/reviewPageSize))
		if sunbeam.Button(c, locales.NextPage()).Disabled(busy || (*page+1)*reviewPageSize >= total).Clicked() {
			*page++
		}
	})
}
