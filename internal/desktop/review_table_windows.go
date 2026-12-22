//go:build windows

package desktop

import (
	"cmp"
	"fmt"
	"slices"
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/LSHFGJ/KYBG/internal/pubgapi"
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
	Recordings   []recordinglibrary.Recording
	SelectedID   string
	Select       func(recordinglibrary.Recording)
	Busy         bool
	Width        float32
	AssetPackDir string
	Stats        map[string]pubgapi.MatchSummary
	Starred      map[string]bool
	ToggleStar   func(string)
}

func reviewMatchTable(c *ui.Context, state *reviewTableState, props reviewTableProps) ui.Element {
	rows := reviewTableRows(props, state.sort)
	columns := reviewVisibleColumns(props.Width)
	specs := reviewColumnSpecs(columns, props.Width)
	offsets := make([]float32, len(specs))
	for i := 1; i < len(specs); i++ {
		offsets[i] = offsets[i-1] + specs[i-1].Width
	}
	prepareReviewTable(c, state, reviewTableInput{props, rows, columns})
	table := &state.table
	theme := *c.Theme()
	theme.Spacing, theme.FontSize = sunbeam.SpaceUnit-sunbeam.SpaceHairline, sunbeam.TypeCaption.Size
	container := ui.Themed(c, &theme).Grow(1).Background(ui.Transparent)
	container.Children(func() {
		if len(rows) == 0 {
			ui.Text(c, locales.NoMatches()).TextColor(sunbeam.Colors(c).MutedForeground)
			return
		}
		ui.Table(c, table, specs, len(rows), func(row, col int) {
			item := rows[row]
			reviewMapCellBackground(c, reviewMapArtBgProps{
				packDir: props.AssetPackDir,
				mapName: reviewMapName(item.Map),
				offset:  offsets[col],
			})
			cell := reviewCell(c, item, reviewCellProps{
				column:     columns[col].ID,
				starred:    props.Starred[item.ID],
				toggleStar: props.ToggleStar,
			})
			if col == 0 {
				cell.MarginLeft(sunbeam.SpaceTileInset)
			}
			if col == len(columns)-1 {
				cell.MarginRight(sunbeam.SpaceTileInset)
			}
		}).Grow(1).Label(locales.MatchRecords()).Disabled(props.Busy)
		if !props.Busy && state.selected >= 0 && state.selected < len(rows) && props.Select != nil && rows[state.selected].ID != props.SelectedID {
			state.selectedID = rows[state.selected].ID
			props.Select(rows[state.selected].Recording)
		}
	})
	return container
}

type reviewCellProps struct {
	column     string
	starred    bool
	toggleStar func(string)
}

func reviewCell(c *ui.Context, item reviewTableRow, props reviewCellProps) ui.Element {
	if props.column == starColumnID {
		return reviewStarCell(c, props.starred, func() { props.toggleStar(item.ID) })
	}
	if props.column == "placement" && item.summary.Placement != nil {
		return reviewPlacementCell(c, item.summary)
	}
	style := sunbeam.TypeCaption
	cell := ui.Text(c, reviewColumnValue(c, item, props.column)).FontSize(style.Size).
		FontWeight(style.Weight).LineHeight(style.LineHeight).SingleLine().FontFeatures("tnum")
	switch props.column {
	case "map", "survival", "perspective", "team", "queue", "played":
		cell.TextColor(sunbeam.Colors(c).MutedForeground)
	}
	return cell
}

type reviewTableInput struct {
	props   reviewTableProps
	rows    []reviewTableRow
	columns []reviewColumn
}

func prepareReviewTable(c *ui.Context, state *reviewTableState, input reviewTableInput) {
	props, rows := input.props, input.rows
	table := &state.table
	table.Key = func(row int) any { return rows[row].ID }
	table.Label = func(row int) string {
		return locales.MatchTitle(reviewMapName(rows[row].Map), reviewTeam(rows[row].Mode, rows[row].summary.GameMode))
	}
	table.Selected, table.Sort = &state.selected, &state.sort
	table.RowHeight = 11 * sunbeam.SpaceUnit
	table.SelectionColor = sunbeam.Colors(c).FlatFace
	table.SelectionTextColor = sunbeam.Colors(c).Foreground
	table.HeaderCell = func(cell ui.Element, col int) {
		inset := c.Theme().Space(2.5) + sunbeam.SpaceTileInset
		if col == 0 {
			cell.PaddingLeft(inset)
		}
		if col == len(input.columns)-1 {
			cell.PaddingRight(inset)
		}
		column := input.columns[col]
		if column.ID == "starred" {
			label := ui.Box(c).Absolute().Size(0, 0).Label(column.name()).AccessHidden(true)
			cell.LabelledBy(label)
		} else {
			cell.Cursor(ui.CursorPointer)
			if column.Title != "" {
				sunbeam.Tooltip(cell.Description(column.name()), column.name())
			}
		}
	}
	if !state.initialized || state.selectedID != props.SelectedID {
		index := slices.IndexFunc(rows, func(row reviewTableRow) bool { return row.ID == props.SelectedID && props.SelectedID != "" })
		table.Choose(index)
		state.selectedID, state.initialized = props.SelectedID, true
	}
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

func reviewPlacementCell(c *ui.Context, summary pubgapi.MatchSummary) ui.Element {
	headline := sunbeam.TypeHeadlineMD
	total := ""
	label := fmt.Sprintf("#%d", *summary.Placement)
	if summary.Entrants != nil {
		total = locales.MatchPlacementTotal(*summary.Entrants)
		label = locales.MatchPlacement(*summary.Placement, *summary.Entrants)
	}
	if *summary.Placement < 0 || *summary.Placement > 999 || (summary.Entrants != nil && (*summary.Entrants < 0 || *summary.Entrants > 999)) {
		return ui.Text(c, label).FontSize(sunbeam.TypeCaption.Size).SingleLine().MaxWidth(reviewPlaceWidth).Shrink(1).TextColor(sunbeam.Colors(c).Primary).Label(label)
	}
	return ui.RichText(c, ui.Span{Text: locales.MatchPlacementMarker(), Weight: sunbeam.TypeLabelMD.Weight},
		ui.Span{Text: locales.MatchCount(*summary.Placement), Size: headline.Size, Weight: headline.Weight, LetterSpacing: headline.LetterSpacing * headline.Size},
		ui.Span{Text: total, Weight: sunbeam.TypeLabelMD.Weight}).FontSize(sunbeam.TypeCaption.Size).
		LineHeight(sunbeam.TypeCaption.LineHeight).SingleLine().FontFeatures("tnum").
		MaxWidth(reviewPlaceWidth).Shrink(1).TextColor(sunbeam.Colors(c).Primary).Label(label)
}
