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
	mygostyle "github.com/egoist/mygo/style"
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

func reviewTimelineReadout(pos, duration ui.Reader[time.Duration]) {
	caption := sunbeam.TypeCaption
	ui.RichText(func() {
		ui.Text(func() string { return reviewTimelineClock(pos.Get()) }).Style(mygostyle.FontWeight(sunbeam.TypeLabelMD.Weight))
		ui.Text(func() string { return " / " + reviewTimelineClock(duration.Get()) }).Style(mygostyle.TextColor(func() mygostyle.Color { return sunbeam.Colors().MutedForeground }))
	}).Style(mygostyle.SingleLine(true), mygostyle.FontFeatures("tnum"), mygostyle.FontSize(caption.Size), mygostyle.LineHeight(caption.LineHeight),
		mygostyle.TextColor(func() mygostyle.Color { return sunbeam.Colors().Foreground }), mygostyle.MarginLeft(sunbeam.SpaceUnit))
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

func zoneBadgeColors(p *sunbeam.Palette, index int) (bg, border, text mygostyle.Color) {
	if index <= 0 {
		return p.Secondary, p.Border, p.MutedForeground
	}
	tint, text := p.Info, p.Info
	if p.Background.R < 128 {
		tint = p.Info.Mix(p.Foreground, 0.22)
		text = p.Info.Mix(p.Foreground, 0.58)
	}
	return tint.Alpha(0.24), tint.Alpha(0.55), text
}

func reviewTimelineZoneBadge(pos ui.Reader[time.Duration], phases func() []timelineSpan) {
	active := func() (timelineSpan, bool) { return activeTimelinePhase(phases(), pos.Get()) }
	ui.Show(func() bool { _, ok := active(); return ok }, func() {
		ui.Row().Style(mygostyle.Height(5*sunbeam.SpaceUnit), mygostyle.PaddingX(2*sunbeam.SpaceUnit), mygostyle.Radius(2.5*sunbeam.SpaceUnit),
			mygostyle.Align(mygostyle.Center), mygostyle.Justify(mygostyle.Center), mygostyle.NoShrink(true),
			mygostyle.MarginLeft(sunbeam.SpaceUnit), mygostyle.BorderWidth(sunbeam.SpaceHairline),
			mygostyle.Dynamic(func() mygostyle.Attr {
				span, _ := active()
				bg, border, _ := zoneBadgeColors(sunbeam.Colors(), span.Index)
				return mygostyle.Of(mygostyle.Background(bg), mygostyle.BorderColor(border))
			})).Children(func() {
			ui.Text(func() string { span, _ := active(); return span.Label }).Style(
				mygostyle.SingleLine(true), mygostyle.FontFeatures("tnum"),
				mygostyle.FontSize(sunbeam.TypeCaption.Size-2), mygostyle.FontWeight(sunbeam.TypeLabelMD.Weight),
				mygostyle.TextColor(func() mygostyle.Color {
					span, _ := active()
					_, _, text := zoneBadgeColors(sunbeam.Colors(), span.Index)
					return text
				}))
		})
	})
}

func jumpToTimelineMarker(props reviewTimelineProps, marker timelineMarker) {
	if !props.Ready || props.Busy {
		return
	}
	if marker.JumpEventID != "" && props.Jump != nil {
		props.Jump(marker.JumpEventID)
	} else if props.Seek != nil {
		props.Seek(marker.Time)
	}
}

func laneClusterKey(laneIdx int, cluster timelineCluster) string {
	if len(cluster.Markers) == 0 {
		return ""
	}
	return fmt.Sprintf("%d:%s:%d", laneIdx, cluster.Markers[0].ID, len(cluster.Markers))
}

func computeTimelineLayout(totalWidth float32, laneCount int) timelineLayout {
	lanes, laneH := max(1, laneCount), timelineSoloLaneHeight
	if lanes > 1 {
		laneH = timelineTeamLaneHeight
	}
	return timelineLayout{
		trackLeft: timelineTrackPadX, trackWidth: max(1, totalWidth-2*timelineTrackPadX),
		rulerH: timelineRulerHeight, laneY: timelineRulerHeight, laneH: laneH,
		laneCount: lanes, totalH: timelineRulerHeight + float32(lanes)*laneH,
	}
}

type timelineLayout struct {
	trackLeft, trackWidth, rulerH, laneY, laneH, totalH float32
	laneCount                                           int
}

type timelineHoverHit struct{ lane, cluster int }

func findLaneClusterByKey(laneClusters [][]timelineCluster, key string) (timelineCluster, bool) {
	if key == "" {
		return timelineCluster{}, false
	}
	for laneIdx, clusters := range laneClusters {
		for _, cluster := range clusters {
			if laneClusterKey(laneIdx, cluster) == key {
				return cluster, true
			}
		}
	}
	return timelineCluster{}, false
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

func computePhaseColors(p *sunbeam.Palette, in phaseColorInput) (zoneFill, timeWash, label mygostyle.Color) {
	if in.phase <= 0 {
		return mygostyle.Transparent, mygostyle.Transparent, p.MutedForeground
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
