//go:build windows

package desktop

import (
	"cmp"
	"fmt"
	"slices"
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	locales "github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

type reviewColumn struct {
	ui.TableColumn
	name func() string
}

const (
	reviewPlaceWidth    = 23 * sunbeam.SpaceUnit
	reviewTableBarWidth = 14 // MyGo 1.0 default ScrollbarStyle.TrackWidth reserved by ui.Table.
)

var reviewColumns = []reviewColumn{
	{ui.TableColumn{ID: "starred", Width: 10 * sunbeam.SpaceUnit, Align: style.Center}, locales.StarredColumn},
	{ui.TableColumn{ID: "placement", Width: reviewPlaceWidth, Align: style.Start}, locales.PlacementColumn},
	{ui.TableColumn{ID: "map", Width: 17 * sunbeam.SpaceUnit, Align: style.Center}, locales.MapColumn},
	{ui.TableColumn{ID: "kills", Width: 13 * sunbeam.SpaceUnit, Align: style.Center}, locales.KillsColumn},
	{ui.TableColumn{ID: "knockdowns", Title: locales.KnocksHeader(), Width: 17 * sunbeam.SpaceUnit, Align: style.Center}, locales.KnockdownsColumn},
	{ui.TableColumn{ID: "assists", Width: 16 * sunbeam.SpaceUnit, Align: style.Center}, locales.AssistsColumn},
	{ui.TableColumn{ID: "damage", Title: locales.DamageHeader(), Width: 14 * sunbeam.SpaceUnit, Align: style.Center}, locales.DamageColumn},
	{ui.TableColumn{ID: "survival", Width: 14 * sunbeam.SpaceUnit, Align: style.Center}, locales.SurvivalColumn},
	{ui.TableColumn{ID: "perspective", Width: 14 * sunbeam.SpaceUnit, Align: style.Center}, locales.PerspectiveColumn},
	{ui.TableColumn{ID: "team", Width: 16 * sunbeam.SpaceUnit, Align: style.Center}, locales.TeamSize},
	{ui.TableColumn{ID: "queue", Width: 16 * sunbeam.SpaceUnit, Align: style.Center}, locales.Queue},
	{ui.TableColumn{ID: "played", Width: 18 * sunbeam.SpaceUnit, Align: style.End}, locales.PlayedColumn},
}
var reviewHidePriority = []string{"map", "survival", "perspective", "queue", "assists", "knockdowns"}

func reviewColumnsWidth(columns []reviewColumn) float32 {
	w := 2*sunbeam.SpaceTileInset + reviewTableBarWidth
	for _, col := range columns {
		w += col.Width
	}
	return w
}
func reviewHistoryWidthRange(windowWidth float32) (float32, float32) {
	minimum := 2*sunbeam.SpaceTileInset + reviewTableBarWidth
	for _, col := range reviewColumns {
		if !slices.Contains(reviewHidePriority, col.ID) {
			minimum += col.Width
		}
	}
	return minimum, max(minimum, min(reviewColumnsWidth(reviewColumns), windowWidth-102*sunbeam.SpaceUnit))
}
func reviewVisibleColumns(width float32) []reviewColumn {
	columns := slices.Clone(reviewColumns)
	for _, id := range reviewHidePriority {
		if reviewColumnsWidth(columns) <= width {
			break
		}
		i := slices.IndexFunc(columns, func(c reviewColumn) bool { return c.ID == id })
		if i >= 0 {
			columns = slices.Delete(columns, i, i+1)
		}
	}
	return columns
}
func reviewColumnSpecs(columns []reviewColumn, width float32) []ui.TableColumn {
	specs := make([]ui.TableColumn, len(columns))
	for i, col := range columns {
		specs[i] = col.TableColumn
		if specs[i].Title == "" && col.ID != "starred" {
			specs[i].Title = col.name()
		}
		specs[i].Sortable = col.ID != "starred"
		specs[i].Fixed = true
	}
	specs[0].Width += sunbeam.SpaceTileInset
	specs[len(specs)-1].Width += sunbeam.SpaceTileInset + max(0, width-reviewColumnsWidth(columns))
	return specs
}

type reviewTableRow struct {
	recordinglibrary.Recording
	summary pubgapi.MatchSummary
}

type reviewColumnData struct {
	text    func(reviewTableRow) string
	compare func(reviewTableRow, reviewTableRow) int
}

func reviewNumberColumn(get func(pubgapi.MatchSummary) *int) reviewColumnData {
	return reviewColumnData{
		text: func(row reviewTableRow) string {
			v := get(row.summary)
			if v == nil {
				return locales.RelativeTimeUnknown()
			}
			return fmt.Sprint(*v)
		},
		compare: func(a, b reviewTableRow) int {
			return reviewCompareOptional(get(a.summary), get(b.summary))
		},
	}
}
func reviewFloatColumn(get func(pubgapi.MatchSummary) *float64, format func(float64) string) reviewColumnData {
	return reviewColumnData{
		text: func(row reviewTableRow) string {
			v := get(row.summary)
			if v == nil {
				return locales.RelativeTimeUnknown()
			}
			return format(*v)
		},
		compare: func(a, b reviewTableRow) int {
			return reviewCompareOptional(get(a.summary), get(b.summary))
		},
	}
}
func reviewCompareOptional[T cmp.Ordered](a, b *T) int {
	if a == nil {
		if b == nil {
			return 0
		}
		return 1
	}
	if b == nil {
		return -1
	}
	return cmp.Compare(*a, *b)
}
func reviewTextColumn(get func(reviewTableRow) string) reviewColumnData {
	return reviewColumnData{
		text: func(row reviewTableRow) string { return get(row) },
		compare: func(a, b reviewTableRow) int {
			return cmp.Compare(get(a), get(b))
		},
	}
}

var reviewData = map[string]reviewColumnData{
	"placement":  reviewNumberColumn(func(s pubgapi.MatchSummary) *int { return s.Placement }),
	"kills":      reviewNumberColumn(func(s pubgapi.MatchSummary) *int { return s.Kills }),
	"knockdowns": reviewNumberColumn(func(s pubgapi.MatchSummary) *int { return s.Knockdowns }),
	"assists":    reviewNumberColumn(func(s pubgapi.MatchSummary) *int { return s.Assists }),
	"damage":     reviewFloatColumn(func(s pubgapi.MatchSummary) *float64 { return s.Damage }, func(v float64) string { return fmt.Sprintf("%.0f", v) }),
	"survival":   reviewFloatColumn(func(s pubgapi.MatchSummary) *float64 { return s.SurvivalSeconds }, func(v float64) string { seconds := int(v); return fmt.Sprintf("%d:%02d", seconds/60, seconds%60) }),
	"map":        reviewMapColumn(),
	"perspective": reviewTextColumn(func(row reviewTableRow) string {
		return reviewPerspective(row.Mode, row.summary.GameMode)
	}),
	"team": reviewTextColumn(func(row reviewTableRow) string {
		return reviewTeam(row.Mode, row.summary.GameMode)
	}),
	"queue": reviewTextColumn(func(row reviewTableRow) string { return reviewQueue(row.summary.MatchType) }),
}

func reviewMapColumn() reviewColumnData {
	return reviewColumnData{
		text: func(r reviewTableRow) string {
			if r.Map == "" {
				return locales.RelativeTimeUnknown()
			}
			return reviewMapName(r.Map)
		},
		compare: func(a, b reviewTableRow) int {
			return cmp.Compare(strings.ToLower(reviewMapName(a.Map)), strings.ToLower(reviewMapName(b.Map)))
		},
	}
}
func reviewColumnValue(row reviewTableRow, id string) string {
	s := row.summary
	if id == "placement" && s.Placement != nil {
		if s.Entrants == nil {
			return fmt.Sprintf("#%d", *s.Placement)
		}
		return locales.MatchPlacement(*s.Placement, *s.Entrants)
	}
	if id == "played" {
		return reviewPlayedAgo(reviewPlayedAt(row.Recording, s))
	}
	if data, ok := reviewData[id]; ok {
		return data.text(row)
	}
	return locales.RelativeTimeUnknown()
}
func reviewCompare(a, b reviewTableRow, id string) int {
	if data, ok := reviewData[id]; ok {
		return data.compare(a, b)
	}
	return reviewPlayedAt(a.Recording, a.summary).Compare(reviewPlayedAt(b.Recording, b.summary))
}
