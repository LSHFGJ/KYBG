//go:build windows

package desktop

import (
	"fmt"

	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/egoist/mygo/ui"
)

const reviewPageSize = 8

func (a *app) reviewView(c *ui.Context) {
	r := &a.review
	ui.Scroll(c).Fill().Padding(24).Gap(12).Children(func() {
		ui.Text(c, "Review Recordings").FontSize(26).Bold()
		if ui.Button(c, "Back to Recorder").Disabled(r.busy).Clicked() {
			r.open = false
			return
		}
		if r.message != "" {
			ui.Text(c, r.message).FontSize(14)
		}
		if r.service == nil {
			return
		}
		a.reviewRecordingList(c)
		if r.selected.ID == "" {
			return
		}
		ui.Text(c, "Selected: "+recordingLabel(r.selected)).Bold()
		if ui.Button(c, "Open Original for Reference").Disabled(r.busy).Clicked() {
			path := r.selected.Path
			go openPath(path)
		}
		a.reviewImportControls(c)
		if r.loaded {
			a.reviewTimeline(c)
		}
	})
}

func (a *app) reviewRecordingList(c *ui.Context) {
	r := &a.review
	ui.Text(c, "Choose a match recording").FontSize(18).Bold()
	if ui.Button(c, "Refresh Recordings").Disabled(r.busy).Clicked() {
		a.refreshReviewRecordings()
	}
	matches := matchRecordings(r.recordings)
	if len(matches) == 0 {
		ui.Text(c, "No owned match recordings found.")
		return
	}
	start, end := reviewPageBounds(r.recordingPage, len(matches))
	for _, recording := range matches[start:end] {
		if ui.Button(c.Key("recording-"+recording.ID), recordingLabel(recording)).Disabled(r.busy).Clicked() {
			a.selectReviewRecording(recording)
		}
	}
	reviewPager(c, &r.recordingPage, len(matches), r.busy, "recordings")
}

func (a *app) reviewImportControls(c *ui.Context) {
	r := &a.review
	ui.Text(c, "Import official telemetry").FontSize(18).Bold()
	ui.Text(c, "Choose a local telemetry file or a Steam match UUID. Enter the player name exactly as spelled in PUBG.")
	ui.TextInput(c.Key("telemetry-path"), &r.path).Placeholder("Local telemetry file path").Disabled(r.busy)
	ui.TextInput(c.Key("match-id"), &r.matchID).Placeholder("Steam match UUID").Disabled(r.busy)
	if r.selected.MatchID != "" {
		ui.Text(c, "A match UUID was detected. Confirm it belongs to this recording before fetching.")
		if ui.Button(c, "Use Detected Match UUID").Disabled(r.busy).Clicked() {
			r.useDetectedMatch()
		}
	} else {
		ui.Text(c, "No match UUID was detected for this recording. Enter one and confirm it belongs to this match, or import a local file.")
	}
	ui.TextInput(c.Key("player"), &r.player).Placeholder("Exact PUBG player name").Disabled(r.busy)
	if ui.Button(c, "Import Local File").Disabled(r.busy).Clicked() {
		a.importReview(true)
	}
	if ui.Button(c, "Fetch Steam Match").Disabled(r.busy).Clicked() {
		a.importReview(false)
	}
}

func (a *app) reviewTimeline(c *ui.Context) {
	r := &a.review
	aligned := reviewHasAlignment(r.data)
	ui.Text(c, fmt.Sprintf("Match %s · Player %s", r.data.MatchID, r.data.Player)).Bold()
	ui.Text(c, "Match start: 00:00:00.000. Timeline times are relative to match start.")
	ui.Text(c, reviewAlignmentStatus(r.data))
	if aligned && reviewEventSeekable(r.data.Events, "start") {
		if ui.Button(c, "Play from Match Start").Disabled(r.busy).Clicked() {
			a.playReview("start")
		}
	} else if !aligned {
		ui.Text(c, "Seeking is available after a valid alignment.")
	} else {
		ui.Text(c, "Match start is outside the seekable part of this recording.")
	}
	a.reviewCalibrationControls(c)
	ui.Text(c, "Timeline").FontSize(18).Bold()
	start, end := reviewPageBounds(r.eventPage, len(r.data.Events))
	for _, event := range r.data.Events[start:end] {
		a.reviewEventRow(c, event)
	}
	reviewPager(c, &r.eventPage, len(r.data.Events), r.busy, "events")
}

type overrideDisclosureState struct {
	open  bool
	draft bool
}

func (a *app) reviewCalibrationControls(c *ui.Context) {
	r := &a.review
	if !r.data.Automatic {
		a.reviewCalibrationForm(c, "Calibrate Alignment", "Open the original and find the same visible event in the video. Select two different events below and enter their video positions.")
		return
	}
	section := ui.Column(c.Key("manual-override-" + r.selected.ID)).Gap(8)
	state := ui.Local(section, "disclosure", func() overrideDisclosureState {
		return overrideDisclosureState{}
	})
	hasDraft := reviewAnchorDraftStarted(r)
	if hasDraft && !state.draft {
		state.open = true
	}
	state.draft = hasDraft
	section.Children(func() {
		ui.Collapsible(c, "Manual alignment override (optional)", &state.open, func() {
			a.reviewCalibrationForm(c, "Override Alignment", "Select two different events below and enter their video positions to override automatic alignment.")
		})
	})
}

func (a *app) reviewCalibrationForm(c *ui.Context, buttonLabel, instructions string) {
	r := &a.review
	ui.Text(c, instructions)
	for i := range r.anchorID {
		ui.Text(c, fmt.Sprintf("Anchor %d: %s", i+1, reviewEventLabel(r.data.Events, r.anchorID[i])))
		ui.TextInput(c.Key(fmt.Sprintf("anchor-position-%d", i)), &r.anchorPosition[i]).Placeholder("hh:mm:ss.mmm or seconds").Disabled(r.busy)
	}
	if ui.Button(c, buttonLabel).Disabled(r.busy).Clicked() {
		a.alignReview()
	}
}

func reviewAnchorDraftStarted(r *reviewState) bool {
	return r.anchorID[0] != "" || r.anchorID[1] != "" || r.anchorPosition[0] != "" || r.anchorPosition[1] != ""
}

func reviewHasAlignment(data matchreview.Review) bool {
	if reviewAligned(data) {
		return true
	}
	if !data.Automatic {
		return false
	}
	for _, event := range data.Events {
		if event.Seekable {
			return true
		}
	}
	return false
}

func reviewAlignmentStatus(data matchreview.Review) string {
	switch {
	case data.Automatic && reviewHasAlignment(data):
		return "Alignment: Automatic from recording clock (manual override optional)."
	case reviewAligned(data):
		return "Alignment: Manual (two-anchor calibration)."
	default:
		return "Alignment: Manual calibration required."
	}
}

func (a *app) reviewEventRow(c *ui.Context, event matchreview.Event) {
	r := &a.review
	ui.Text(c.Key("event-label-"+event.ID), formatReviewTime(event.GameTime)+"  "+event.Label)
	ui.Row(c.Key("event-controls-" + event.ID)).Gap(8).Children(func() {
		if ui.Button(c.Key("anchor-1-"+event.ID), "Set Anchor 1").Disabled(r.busy).Clicked() {
			r.anchorID[0] = event.ID
		}
		if ui.Button(c.Key("anchor-2-"+event.ID), "Set Anchor 2").Disabled(r.busy).Clicked() {
			r.anchorID[1] = event.ID
		}
		if reviewHasAlignment(r.data) && event.Seekable {
			if ui.Button(c.Key("play-"+event.ID), "Play Event at "+formatReviewTime(event.VideoTime)).Disabled(r.busy).Clicked() {
				a.playReview(event.ID)
			}
		}
	})
}

func reviewPager(c *ui.Context, page *int, total int, busy bool, key string) {
	if total <= reviewPageSize {
		return
	}
	ui.Row(c.Key("pager-" + key)).Gap(8).Children(func() {
		if ui.Button(c.Key("prev-"+key), "Previous").Disabled(busy || *page == 0).Clicked() {
			*page--
		}
		ui.Text(c, fmt.Sprintf("Page %d of %d", *page+1, (total+reviewPageSize-1)/reviewPageSize))
		if ui.Button(c.Key("next-"+key), "Next").Disabled(busy || (*page+1)*reviewPageSize >= total).Clicked() {
			*page++
		}
	})
}
