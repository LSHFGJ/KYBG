//go:build windows

package desktop

import (
	"cmp"
	"fmt"
	"math"
	"slices"
	"strings"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
	"github.com/egoist/mygo/ui"
)

const maxTeamTimelineLanes = 4

type timelineLane struct {
	ID       string
	Label    string
	Primary  bool
	AliveEnd time.Duration
	Markers  []timelineMarker
}

func extractTeamTimelineLanes(replay *pubgtelemetry.Replay, playerID string, duration time.Duration) []timelineLane {
	if replay == nil || duration <= 0 || playerID == "" {
		return nil
	}
	teamID := replay.Teams[playerID]
	if teamID <= 0 {
		return nil
	}
	members := collectSquadMembers(replay, playerID, teamID)
	if len(members) <= 1 {
		return nil
	}
	lanes := make([]timelineLane, 0, len(members))
	for _, member := range members {
		markers, aliveEnd := extractSquadMemberTimeline(replay, member, duration)
		lanes = append(lanes, timelineLane{
			ID:       member.ID,
			Label:    timelineActorName(member),
			Primary:  member.ID == playerID,
			AliveEnd: aliveEnd,
			Markers:  markers,
		})
	}
	return lanes
}

func collectSquadMembers(replay *pubgtelemetry.Replay, playerID string, teamID int) []pubgtelemetry.Player {
	var members []pubgtelemetry.Player
	for id, tid := range replay.Teams {
		if tid != teamID {
			continue
		}
		player, ok := replay.Players[id]
		if !ok {
			player = pubgtelemetry.Player{ID: id}
		}
		members = append(members, player)
	}
	slices.SortFunc(members, func(a, b pubgtelemetry.Player) int {
		if a.ID == playerID && b.ID != playerID {
			return -1
		}
		if b.ID == playerID && a.ID != playerID {
			return 1
		}
		if c := cmp.Compare(strings.ToLower(timelineActorName(a)), strings.ToLower(timelineActorName(b))); c != 0 {
			return c
		}
		return cmp.Compare(a.ID, b.ID)
	})
	if len(members) > maxTeamTimelineLanes {
		members = members[:maxTeamTimelineLanes]
	}
	return members
}

func extractSquadMemberTimeline(replay *pubgtelemetry.Replay, member pubgtelemetry.Player, duration time.Duration) ([]timelineMarker, time.Duration) {
	aliveEnd := duration
	actorName := timelineActorName(member)
	var markers []timelineMarker
	for idx, e := range replay.Match.Events {
		at := clampMatchTime(e.At.Sub(replay.Match.Start), duration)
		if e.Kind == pubgtelemetry.Kill && e.Victim.ID == member.ID {
			aliveEnd = at
		}
		m, ok := classifyPlayerReplayEvent(e, member.ID)
		if !ok {
			continue
		}
		m.ID = fmt.Sprintf("team-%s-%s-%d", member.ID, e.Kind, idx)
		m.Time = at
		m.Detail = actorName
		markers = append(markers, m)
	}
	slices.SortStableFunc(markers, func(a, b timelineMarker) int { return cmp.Compare(a.Time, b.Time) })
	return markers, aliveEnd
}

func mergeLaneMarkers(lanes []timelineLane) []timelineMarker {
	total := 0
	for _, lane := range lanes {
		total += len(lane.Markers)
	}
	merged := make([]timelineMarker, 0, total)
	for _, lane := range lanes {
		merged = append(merged, lane.Markers...)
	}
	slices.SortStableFunc(merged, func(a, b timelineMarker) int { return cmp.Compare(a.Time, b.Time) })
	return merged
}

func activeTimelineMarkers(teamMode bool, props reviewTimelineProps) []timelineMarker {
	if teamMode && len(props.TeamLanes) > 1 {
		return mergeLaneMarkers(props.TeamLanes)
	}
	return props.Markers
}

func activeTimelineLanes(teamMode bool, props reviewTimelineProps) []timelineLane {
	if teamMode && len(props.TeamLanes) > 1 {
		return props.TeamLanes
	}
	return []timelineLane{{ID: "solo", Primary: true, AliveEnd: props.Duration, Markers: props.Markers}}
}

func reviewTimelineReadout(c *ui.Context, position, duration time.Duration) {
	palette := sunbeam.Colors(c)
	style := sunbeam.TypeCaption
	ui.RichText(c,
		ui.Span{Text: reviewTimelineClock(position), Weight: sunbeam.TypeLabelMD.Weight},
		ui.Span{Text: " / " + reviewTimelineClock(duration), Color: palette.MutedForeground},
	).SingleLine().FontFeatures("tnum").FontSize(style.Size).
		LineHeight(style.LineHeight).TextColor(palette.Foreground).MarginLeft(sunbeam.SpaceUnit)
}

func reviewTimelineClock(value time.Duration) string {
	seconds := int64(value / time.Second)
	if seconds >= 3600 {
		return fmt.Sprintf("%02d:%02d:%02d", seconds/3600, seconds/60%60, seconds%60)
	}
	return fmt.Sprintf("%02d:%02d", seconds/60, seconds%60)
}

func activeTimelinePhase(phases []timelineSpan, pos time.Duration) (timelineSpan, bool) {
	for i, span := range phases {
		if pos >= span.Start && (pos < span.End || (i == len(phases)-1 && pos <= span.End)) {
			return span, true
		}
	}
	return timelineSpan{}, false
}

func reviewTimelineZoneBadge(c *ui.Context, span timelineSpan) {
	p := sunbeam.Colors(c)
	bg, border, text := p.Secondary, p.Border, p.MutedForeground
	if span.Index > 0 {
		tint := p.Info
		text = p.Info
		if p.Background.R < 128 {
			tint = p.Info.Mix(p.Foreground, 0.22)
			text = p.Info.Mix(p.Foreground, 0.58)
		}
		bg, border = tint.Alpha(0.24), tint.Alpha(0.55)
	}
	ui.Row(c).Height(5*sunbeam.SpaceUnit).PaddingX(2*sunbeam.SpaceUnit).
		Radius(2.5*sunbeam.SpaceUnit).Center().Shrink(0).MarginLeft(sunbeam.SpaceUnit).
		Background(bg).Border(sunbeam.SpaceHairline, border).Children(func() {
		ui.Text(c, span.Label).SingleLine().FontFeatures("tnum").
			FontSize(sunbeam.TypeCaption.Size - 2).FontWeight(sunbeam.TypeLabelMD.Weight).
			TextColor(text)
	})
}

type phaseColorInput struct {
	phase      int
	coloredIdx int
	totalZones int
}

func countColoredZones(phases []timelineSpan) int {
	n := 0
	for _, s := range phases {
		if s.Index > 0 {
			n++
		}
	}
	return n
}

func zoneLabelCandidates(phase int) [3]string {
	return [3]string{
		fmt.Sprintf("ZONE %d", phase),
		fmt.Sprintf("Z%d", phase),
		fmt.Sprintf("%d", phase),
	}
}

func computePhaseColors(p *sunbeam.Palette, in phaseColorInput) (zoneFill, timeWash, label ui.Color) {
	if in.phase <= 0 {
		return ui.Transparent, ui.Transparent, p.MutedForeground
	}
	t := float32(0.35)
	if in.totalZones > 1 {
		ratio := float64(min(max(in.coloredIdx, 0), in.totalZones-1)) / float64(in.totalZones-1)
		t = float32(math.Pow(ratio, 1.15))
	}
	if p.Background.R < 128 {
		zoneFill = p.Info.Alpha(0.16 + 0.82*t)
		timeWash = p.Info.Alpha(0.04 + 0.20*t)
		label = p.Info.Mix(p.Foreground, 0.78)
		if t >= 0.55 {
			label = p.Foreground
		}
		return zoneFill, timeWash, label
	}
	zoneFill = p.Info.Alpha(0.10 + 0.66*t)
	timeWash = p.Info.Alpha(0.03 + 0.14*t)
	label = p.Foreground
	if t >= 0.65 {
		label = p.Background
	}
	return zoneFill, timeWash, label
}
