//go:build windows

package desktop

import (
	"errors"
	"fmt"
	"regexp"
	"strings"
	"time"

	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/matchreview"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

var reviewSecondsPattern = regexp.MustCompile(`^[0-9]+(?:\.[0-9]{1,3})?$`)
var reviewClockPattern = regexp.MustCompile(`^[0-9]+:[0-5][0-9]:[0-5][0-9](?:\.[0-9]{1,3})?$`)

func parseReviewTime(value string) (time.Duration, error) {
	value = strings.TrimSpace(value)
	var duration time.Duration
	var err error
	switch {
	case reviewSecondsPattern.MatchString(value):
		duration, err = time.ParseDuration(value + "s")
	case reviewClockPattern.MatchString(value):
		parts := strings.Split(value, ":")
		duration, err = time.ParseDuration(parts[0] + "h" + parts[1] + "m" + parts[2] + "s")
	default:
		return 0, errors.New("enter a nonnegative video position as hh:mm:ss.mmm or seconds")
	}
	if err != nil || duration < 0 {
		return 0, errors.New("video position is out of range")
	}
	return duration, nil
}

func formatReviewTime(value time.Duration) string {
	ms := value.Milliseconds()
	sign := ""
	if ms < 0 {
		sign, ms = "-", -ms
	}
	return fmt.Sprintf("%s%02d:%02d:%02d.%03d", sign, ms/3600000, ms/60000%60, ms/1000%60, ms%1000)
}

func validateReviewSource(source matchreview.ImportSource) error {
	if strings.TrimSpace(source.Player) == "" {
		return errors.New("enter the player name exactly as spelled in PUBG")
	}
	if (strings.TrimSpace(source.Path) == "") == (strings.TrimSpace(source.MatchID) == "") {
		return errors.New("enter either a local telemetry file path or a Steam match UUID")
	}
	return nil
}

func reviewAnchors(ids [2]string, positions [2]string) ([2]matchreview.Anchor, error) {
	var anchors [2]matchreview.Anchor
	if ids[0] == "" || ids[1] == "" || ids[0] == ids[1] {
		return anchors, errors.New("select two different timeline events")
	}
	for i := range anchors {
		position, err := parseReviewTime(positions[i])
		if err != nil {
			return anchors, fmt.Errorf("anchor %d: %w", i+1, err)
		}
		anchors[i] = matchreview.Anchor{EventID: ids[i], Position: position}
	}
	return anchors, nil
}

func reviewAligned(data matchreview.Review) bool {
	if len(data.Anchors) != 2 || data.Anchors[0].EventID == data.Anchors[1].EventID {
		return false
	}
	for _, event := range data.Events {
		if event.Seekable {
			return true
		}
	}
	return false
}

func reviewEventSeekable(events []matchreview.Event, id string) bool {
	for _, event := range events {
		if event.ID == id {
			return event.Seekable
		}
	}
	return false
}

func reviewEventLabel(events []matchreview.Event, id string) string {
	for _, event := range events {
		if event.ID == id {
			return formatReviewTime(event.GameTime) + "  " + event.Label
		}
	}
	return locales.NotSelected()
}

func matchRecordings(recordings []recordinglibrary.Recording) []recordinglibrary.Recording {
	matches := make([]recordinglibrary.Recording, 0, len(recordings))
	for _, recording := range recordings {
		if recording.Match {
			matches = append(matches, recording)
		}
	}
	return matches
}

func recordingLabel(recording recordinglibrary.Recording) string {
	return fmt.Sprintf("%s · %s · %s · %s", recording.Start.Local().Format("2006-01-02 15:04:05"), recording.Map, recording.Mode, recording.ID)
}

func reviewPageBounds(page, total int) (int, int) {
	start := page * reviewPageSize
	if start > total {
		start = total
	}
	end := start + reviewPageSize
	if end > total {
		end = total
	}
	return start, end
}
