//go:build windows

package desktop

import (
	"cmp"
	"fmt"
	"slices"
	"strings"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

type reviewTableState struct {
	sort        *ui.Signal[ui.SortOrder]
	selected    *ui.Signal[string]
	selectedID  string
	initialized bool
}

func (st *reviewTableState) ensureSignals() {
	if st.sort == nil {
		st.sort = ui.NewSignal(ui.SortOrder{})
	}
	if st.selected == nil {
		st.selected = ui.NewSignal("")
	}
}

type reviewTableProps struct {
	Recordings []recordinglibrary.Recording
	Stats      map[string]pubgapi.MatchSummary
}

func (a *app) reviewMatchTableView(widthVal *ui.Memo[float32]) {
	c := ui.Current()
	state := &a.review.table
	state.ensureSignals()
	tick := reviewMinuteTick()
	base := *ui.Untrack(c.Theme)
	base.Spacing, base.FontSize = sunbeam.SpaceUnit-sunbeam.SpaceHairline, sunbeam.TypeCaption.Size
	themeSig := ui.NewSignal(&base)
	a.syncReviewTableSelection(state)
	hasRows := ui.NewMemo(func() bool { _ = a.sig.catalog.Get(); return len(a.review.recordings) > 0 })
	colKey := ui.NewMemo(func() string { return reviewVisibleColumnKey(widthVal.Get()) })
	ui.Themed(themeSig).Style(s.Grow(1), s.MinHeight(0), s.Overflow(s.Clip), s.Background(s.Transparent)).Children(func() {
		ui.DynamicOn(func() string {
			if !hasRows.Get() {
				return ""
			}
			return colKey.Get()
		}, func(key string) {
			if key == "" {
				ui.Text(locales.NoMatches()).Style(s.TextColor(func() s.Color { return sunbeam.Colors().MutedForeground }))
				return
			}
			a.buildReviewTable(widthVal, tick)
		})
	})
}

func (a *app) syncReviewTableSelection(state *reviewTableState) {
	ui.Watch(func() string {
		_ = a.sig.review.Get()
		return a.review.selected.ID
	}, func(id, _ string) {
		if !state.initialized || state.selectedID != id {
			state.selectedID, state.initialized = id, true
			if state.selected.Peek() != id {
				state.selected.Set(id)
			}
		}
	})
	ui.Watch(state.selected.Get, func(id, _ string) {
		if a.review.busy || id == "" || id == a.review.selected.ID {
			return
		}
		if idx := slices.IndexFunc(a.review.recordings, func(rec recordinglibrary.Recording) bool { return rec.ID == id }); idx >= 0 {
			state.selectedID = id
			a.selectReviewRecording(a.review.recordings[idx])
		}
	})
}

func (a *app) buildReviewTable(widthVal *ui.Memo[float32], tick *ui.Signal[uint64]) {
	state := &a.review.table
	columns := reviewVisibleColumns(widthVal.Peek())
	specs, offsets := reviewTableSpecs(columns, widthVal.Peek())
	items := func() []reviewTableRow {
		_ = a.sig.catalog.Get()
		return reviewTableRows(reviewTableProps{Recordings: a.review.recordings, Stats: a.review.summaries}, state.sort.Get())
	}
	tb := ui.Table(items, func(row reviewTableRow) string { return row.ID }, specs, a.reviewTableCell(columns, offsets, tick))
	tb.Sort(state.sort).Select(state.selected).RowHeight(11*sunbeam.SpaceUnit).
		RowLabel(reviewTableRowLabel).HeaderCell(reviewTableHeaderCell(columns)).
		ScrollbarAxes(false, true).Style(s.Grow(1)).Label(locales.MatchRecords())
	p := ui.Untrack(sunbeam.Colors)
	tb.Rows.SelectionColor(p.FlatFace).SelectionTextColor(p.Foreground)
	tb.Disabled(func() bool { _ = a.sig.review.Get(); return a.review.busy })
}

func reviewVisibleColumnKey(width float32) string {
	columns := reviewVisibleColumns(width)
	ids := make([]string, len(columns))
	for i, col := range columns {
		ids[i] = col.ID
	}
	return strings.Join(ids, ",")
}

func reviewTableSpecs(columns []reviewColumn, width float32) ([]ui.TableColumn, []float32) {
	specs, offsets := reviewColumnSpecs(columns, width), make([]float32, len(columns))
	for i := 1; i < len(specs); i++ {
		offsets[i] = offsets[i-1] + specs[i-1].Width
	}
	last := len(specs) - 1
	specs[last].MinWidth, specs[last].Width = max(60, columns[last].Width+sunbeam.SpaceTileInset), 0
	return specs, offsets
}

func reviewTableRowLabel(row reviewTableRow) string {
	return locales.MatchTitle(reviewMapName(row.Map), reviewTeam(row.Mode, row.summary.GameMode))
}

func reviewTableHeaderCell(columns []reviewColumn) func(ui.Element, int) {
	return func(cell ui.Element, col int) {
		inset := ui.Untrack(ui.Current().Theme).Space(2.5) + sunbeam.SpaceTileInset
		if col == 0 {
			cell.Style(s.PaddingLeft(inset))
		}
		if col == len(columns)-1 {
			cell.Style(s.PaddingRight(inset))
		}
		column := columns[col]
		if column.ID == starColumnID {
			label := ui.Box().Style(s.Position(s.Absolute), s.Width(0), s.Height(0)).Label(column.name()).AccessHidden(true)
			cell.LabelledBy(label)
			return
		}
		cell.Style(s.Cursor(s.CursorPointer))
		if column.Title != "" {
			sunbeam.Tooltip(cell.Description(column.name()), column.name())
		}
	}
}

func (a *app) reviewTableCell(columns []reviewColumn, offsets []float32, tick *ui.Signal[uint64]) func(reviewTableRow, int) {
	return func(item reviewTableRow, col int) {
		reviewMapCellBackground(reviewMapArtBgProps{packDir: a.map3dCfg.PackDir, mapName: reviewMapName(item.Map), offset: offsets[col]})
		cell := a.reviewLiveCell(item, columns[col].ID, tick)
		if col == 0 {
			cell.Style(s.MarginLeft(sunbeam.SpaceTileInset))
		}
		if col == len(columns)-1 {
			cell.Style(s.MarginRight(sunbeam.SpaceTileInset))
		}
	}
}

func (a *app) reviewLiveCell(item reviewTableRow, colID string, tick *ui.Signal[uint64]) ui.Element {
	if colID == starColumnID {
		return reviewStarCell(func() bool { _ = a.sig.catalog.Get(); return a.starredRecordings[item.ID] }, func() { a.toggleReviewStar(item.ID) })
	}
	if colID == "placement" {
		wrap := ui.Box().Style(s.MinWidth(0), s.Shrink(1)).Children(func() {
			ui.Dynamic(func() {
				_ = a.sig.catalog.Get()
				row := reviewTableRow{Recording: item.Recording, summary: a.review.summaries[item.ID]}
				if row.summary.Placement != nil {
					reviewPlacementCell(row.summary)
					return
				}
				reviewCellText(func() string { return reviewColumnValue(row, colID) }, colID)
			})
		})
		return wrap
	}
	return reviewCellText(func() string {
		_ = a.sig.catalog.Get()
		if colID == "played" {
			_ = tick.Get()
		}
		return reviewColumnValue(reviewTableRow{Recording: item.Recording, summary: a.review.summaries[item.ID]}, colID)
	}, colID)
}

func reviewCellText(text func() string, colID string) ui.Element {
	st := sunbeam.TypeCaption
	cell := ui.Text(text).Style(
		s.FontSize(st.Size), s.FontWeight(st.Weight), s.LineHeight(st.LineHeight),
		s.SingleLine(true), s.FontFeatures("tnum"),
	)
	switch colID {
	case "map", "survival", "perspective", "team", "queue", "played":
		cell.Style(s.TextColor(func() s.Color { return sunbeam.Colors().MutedForeground }))
	}
	return cell
}

func reviewTableRows(props reviewTableProps, order ui.SortOrder) []reviewTableRow {
	rows := make([]reviewTableRow, 0, len(props.Recordings))
	for _, recording := range props.Recordings {
		rows = append(rows, reviewTableRow{Recording: recording, summary: props.Stats[recording.ID]})
	}
	slices.SortStableFunc(rows, func(a, b reviewTableRow) int {
		result := reviewCompare(a, b, order.Column)
		if order.Column == "" || order.Descending {
			result = -result
		}
		if result == 0 {
			return cmp.Compare(a.ID, b.ID)
		}
		return result
	})
	return rows
}

func reviewMinuteTick() *ui.Signal[uint64] {
	c, tick, stopped := ui.Current(), ui.NewSignal(uint64(0)), false
	var cancel func()
	var schedule func()
	schedule = func() {
		if stopped {
			return
		}
		cancel = c.After(time.Minute, func() {
			if stopped {
				return
			}
			tick.Set(tick.Peek() + 1)
			schedule()
		})
	}
	schedule()
	ui.OnCleanup(func() {
		stopped = true
		if cancel != nil {
			cancel()
		}
	})
	return tick
}

func reviewPlayedAgo(start time.Time) string {
	return reviewPlayedAgoAt(ui.Current().Now(), start)
}

func reviewPlayedAgoAt(now, start time.Time) string {
	if start.IsZero() {
		return locales.RelativeTimeUnknown()
	}
	elapsed := now.Sub(start)
	const day = 24 * time.Hour
	switch {
	case elapsed < time.Minute:
		return locales.PlayedJustNow()
	case elapsed < time.Hour:
		return locales.PlayedMinutesAgo(int(elapsed / time.Minute))
	case elapsed < day:
		return locales.PlayedHoursAgo(int(elapsed / time.Hour))
	default:
		return locales.PlayedDaysAgo(int(elapsed / day))
	}
}

func reviewPlacementOutOfRange(summary pubgapi.MatchSummary) bool {
	if *summary.Placement < 0 || *summary.Placement > 999 {
		return true
	}
	return summary.Entrants != nil && (*summary.Entrants < 0 || *summary.Entrants > 999)
}

func reviewPlacementCell(summary pubgapi.MatchSummary) ui.Element {
	headline := sunbeam.TypeHeadlineMD
	total, label := "", fmt.Sprintf("#%d", *summary.Placement)
	if summary.Entrants != nil {
		total = locales.MatchPlacementTotal(*summary.Entrants)
		label = locales.MatchPlacement(*summary.Placement, *summary.Entrants)
	}
	primary := func() s.Color { return sunbeam.Colors().Primary }
	if reviewPlacementOutOfRange(summary) {
		return ui.Text(label).Style(s.FontSize(sunbeam.TypeCaption.Size), s.SingleLine(true), s.MaxWidth(reviewPlaceWidth), s.Shrink(1), s.TextColor(primary)).Label(label)
	}
	return ui.RichText(func() {
		ui.Text(locales.MatchPlacementMarker()).Style(s.FontWeight(sunbeam.TypeLabelMD.Weight))
		ui.Text(locales.MatchCount(*summary.Placement)).Style(s.FontSize(headline.Size), s.FontWeight(headline.Weight), s.LetterSpacing(headline.LetterSpacing*headline.Size))
		ui.Text(total).Style(s.FontWeight(sunbeam.TypeLabelMD.Weight))
	}).Style(
		s.FontSize(sunbeam.TypeCaption.Size), s.LineHeight(sunbeam.TypeCaption.LineHeight),
		s.SingleLine(true), s.FontFeatures("tnum"), s.MaxWidth(reviewPlaceWidth), s.Shrink(1), s.TextColor(primary),
	).Label(label)
}
