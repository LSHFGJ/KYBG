//go:build windows

package desktop

import (
	"cmp"
	"slices"
	"strings"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	locales "github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
	"github.com/egoist/mygo/ui"
)

type reviewTableState struct {
	table       ui.ListState
	sort        ui.SortOrder
	selected    int
	selectedID  string
	initialized bool
}

type reviewTableProps struct {
	Recordings []recordinglibrary.Recording
	SelectedID string
	Select     func(recordinglibrary.Recording)
	Busy       bool
}

func reviewMatchTable(c *ui.Context, state *reviewTableState, props reviewTableProps) ui.Element {
	rows := reviewTableRows(props.Recordings, state.sort)
	columns := []ui.TableColumn{
		{ID: "map", Title: locales.MapColumn(), Width: 24 * sunbeam.SpaceUnit, Align: ui.Start, Sortable: true},
		{ID: "mode", Title: locales.ModeColumn(), Width: 24 * sunbeam.SpaceUnit, Align: ui.Center, Sortable: true},
		{ID: "played", Title: locales.PlayedColumn(), Width: 20 * sunbeam.SpaceUnit, Align: ui.End, Sortable: true},
	}
	prepareReviewTable(c, state, reviewTableInput{props, rows})
	table := &state.table
	theme := *c.Theme()
	theme.Spacing, theme.FontSize = sunbeam.SpaceUnit-sunbeam.SpaceHairline, sunbeam.TypeCaption.Size
	container := ui.Themed(c, &theme).Grow(1).Background(ui.Transparent)
	container.Children(func() {
		if len(rows) == 0 {
			ui.Text(c, locales.NoMatches()).TextColor(sunbeam.Colors(c).MutedForeground)
			return
		}
		ui.Table(c, table, columns, len(rows), func(row, col int) {
			cell := ui.Text(c, reviewTableValue(c, rows[row], col)).FontSize(sunbeam.TypeCaption.Size).SingleLine().TextColor(sunbeam.Colors(c).MutedForeground)
			if col == 0 {
				cell.MarginLeft(sunbeam.SpaceTileInset)
			}
			if col == len(columns)-1 {
				cell.MarginRight(sunbeam.SpaceTileInset)
			}
		}).Grow(1).Label(locales.MatchRecords()).Disabled(props.Busy)
		if !props.Busy && state.selected >= 0 && state.selected < len(rows) && props.Select != nil && rows[state.selected].ID != props.SelectedID {
			state.selectedID = rows[state.selected].ID
			props.Select(rows[state.selected])
		}
	})
	return container
}

type reviewTableInput struct {
	props reviewTableProps
	rows  []recordinglibrary.Recording
}

func prepareReviewTable(c *ui.Context, state *reviewTableState, input reviewTableInput) {
	props, rows := input.props, input.rows
	table := &state.table
	table.Key = func(row int) any { return rows[row].ID }
	table.Label = func(row int) string { return reviewTableValue(c, rows[row], 0) }
	table.Selected, table.Sort = &state.selected, &state.sort
	table.RowHeight = 11 * sunbeam.SpaceUnit
	table.SelectionColor = sunbeam.Colors(c).FlatFace
	table.SelectionTextColor = sunbeam.Colors(c).Foreground
	table.HeaderCell = func(cell ui.Element, col int) {
		inset := c.Theme().Space(2.5) + sunbeam.SpaceTileInset
		if col == 0 {
			cell.PaddingLeft(inset)
		}
		if col == 2 {
			cell.PaddingRight(inset)
		}
	}
	if !state.initialized || state.selectedID != props.SelectedID {
		index := slices.IndexFunc(rows, func(row recordinglibrary.Recording) bool { return row.ID == props.SelectedID && props.SelectedID != "" })
		table.Choose(index)
		state.selectedID, state.initialized = props.SelectedID, true
	}
}

func reviewTableRows(recordings []recordinglibrary.Recording, order ui.SortOrder) []recordinglibrary.Recording {
	rows := slices.Clone(recordings)
	slices.SortStableFunc(rows, func(a, b recordinglibrary.Recording) int {
		var result int
		switch order.Column {
		case "map":
			result = cmp.Compare(strings.ToLower(a.Map), strings.ToLower(b.Map))
		case "mode":
			result = cmp.Compare(strings.ToLower(a.Mode), strings.ToLower(b.Mode))
		default:
			result = a.Start.Compare(b.Start)
			if order.Column == "" {
				result = -result
			}
		}
		if order.Descending {
			result = -result
		}
		if result == 0 {
			return cmp.Compare(a.ID, b.ID)
		}
		return result
	})
	return rows
}

func reviewTableValue(c *ui.Context, row recordinglibrary.Recording, col int) string {
	switch col {
	case 0:
		if strings.TrimSpace(row.Map) == "" {
			return locales.UnknownMap()
		}
		return row.Map
	case 1:
		if strings.TrimSpace(row.Mode) == "" {
			return locales.UnknownMode()
		}
		return row.Mode
	default:
		return reviewPlayedAgo(c, row.Start)
	}
}

func reviewPlayedAgo(c *ui.Context, start time.Time) string {
	if start.IsZero() {
		return locales.RelativeTimeUnknown()
	}
	elapsed := c.Now().Sub(start)
	const day = 24 * time.Hour
	switch {
	case elapsed < time.Minute:
		c.After(time.Minute - elapsed)
		return locales.PlayedJustNow()
	case elapsed < time.Hour:
		c.After(time.Minute - elapsed%time.Minute)
		return locales.PlayedMinutesAgo(int(elapsed / time.Minute))
	case elapsed < day:
		c.After(time.Hour - elapsed%time.Hour)
		return locales.PlayedHoursAgo(int(elapsed / time.Hour))
	default:
		c.After(day - elapsed%day)
		return locales.PlayedDaysAgo(int(elapsed / day))
	}
}
