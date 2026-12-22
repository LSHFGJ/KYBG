//go:build windows

package desktop

import (
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

var reviewUnknownAccountIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/></svg>`))

var reviewRemoveAccountIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6m5 4v6m4-6v6"/></svg>`))

// Matches the Lucide plus glyph used by Sunbeam's controls.
var reviewAddAccountIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round"><path d="M5 12h14M12 5v14"/></svg>`))

// Steam linkage is indicated by the Steam crank and connecting rod.
var reviewSteamIcon = ui.MustParseSVG([]byte(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10.5"/><circle cx="15.8" cy="8.7" r="4"/><circle cx="15.8" cy="8.7" r="1.9"/><circle cx="8.8" cy="16" r="2.9"/><path d="m2 12.7 7.4 3.2m.4-2.7 2.2-4.9m-1 9.7 6-5.4"/></svg>`))

// Leave one SpaceUnit above and below the avatar in both Sunbeam controls.
const (
	reviewAccountTriggerAvatarSize = 8 * sunbeam.SpaceUnit
	reviewAccountMenuAvatarSize    = 6 * sunbeam.SpaceUnit
	reviewAccountMenuItemInset     = 2.5 * sunbeam.SpaceUnit
	reviewAccountMenuAddSize       = 8 * sunbeam.SpaceUnit
	reviewAccountMenuActionWidth   = reviewAccountMenuAddSize + sunbeam.SpaceUnit
)

func (a *app) reviewAccountSelector(c *ui.Context, width float32) {
	accounts := &a.reviewAccounts
	if accounts.isEmpty() {
		a.renderEmptyAccountControl(c, width)
		return
	}
	player := accounts.active
	label := player
	if label == "" {
		label = locales.UnknownReviewAccount()
	}
	if accounts.showAll {
		player = ""
		label = locales.AllReviewRecordings()
	}
	trigger := sunbeam.Menu(c, &a.review.accountMenu, label, func(menu sunbeam.MenuBuilder) {
		a.reviewAccountOptions(c, menu)
	}).MaxWidth(width).Shrink(1).Justify(ui.Start).PaddingEnd(sunbeam.SpaceTileInset).Label(label)
	if !a.review.accountMenu {
		a.review.accountMenuBounds = ui.Rect{}
	}
	if !trigger.Pressed() && !trigger.Hovered() {
		trigger.Background(ui.Transparent)
	}
	linked := accounts.matchesSteamOwner(player)
	if linked {
		trigger.Description(locales.SteamLinked())
	}
	trigger.PaddingStart(sunbeam.SpaceTileInset*2 + reviewAccountTriggerAvatarSize).Gap(sunbeam.SpaceUnit).Children(func() {
		reviewAccountAvatar(c, reviewAccountAvatarProps{player, accounts.avatar(player), reviewAccountTriggerAvatarSize}).
			Absolute().Start(sunbeam.SpaceTileInset).Top(sunbeam.SpaceUnit)
		if linked {
			reviewLinkedSteamIcon(c)
		}
	})
}

func (a *app) reviewAccountOptions(c *ui.Context, menu sunbeam.MenuBuilder) {
	profiles := a.reviewAccounts.profiles()
	var bounds ui.Rect
	for _, player := range profiles {
		bounds = unionRects(bounds, a.reviewAccountOption(c.Key(player), menu, player).Bounds())
	}
	bounds = unionRects(bounds, a.reviewAddAccountMenuButton(c, menu, len(profiles) > 0).Bounds())
	if len(profiles) > 0 {
		menu.Separator()
		bounds = unionRects(bounds, a.reviewAllRecordingsOption(menu).Bounds())
	}
	a.review.accountMenuBounds = syncFloatingOverlayBounds(c, a.review.accountMenu, expandMenuBounds(bounds, reviewMenuMinWidth))
}

func (a *app) reviewAllRecordingsOption(menu sunbeam.MenuBuilder) ui.Element {
	label := locales.AllReviewRecordings()
	item := menu.Item(label).Role(ui.RoleMenuItemRadio).Label(label).
		Checked(a.reviewAccounts.showAll).Disabled(a.review.busy)
	if item.Clicked() {
		a.reviewAccounts.showAll = true
		a.refreshReviewRecordings()
	}
	return item
}

func (a *app) reviewAccountOption(c *ui.Context, menu sunbeam.MenuBuilder, player string) ui.Element {
	accounts := &a.reviewAccounts
	item := menu.Item(player).MarginEnd(reviewAccountMenuActionWidth).
		PaddingStart(reviewAccountMenuItemInset + reviewAccountMenuAvatarSize + sunbeam.SpaceTileInset).
		Role(ui.RoleMenuItemRadio).Label(player).Checked(!accounts.showAll && strings.EqualFold(player, accounts.active)).Disabled(a.review.busy)
	removable := accounts.canRemove(player)
	if removable {
		item.PaddingEnd(reviewAccountMenuAvatarSize + sunbeam.SpaceTileInset)
	}
	linked := accounts.matchesSteamOwner(player)
	if linked {
		item.Description(locales.SteamLinked())
	}
	item.Children(func() {
		reviewAccountAvatar(c, reviewAccountAvatarProps{player, accounts.avatar(player), reviewAccountMenuAvatarSize}).
			Absolute().Start(reviewAccountMenuItemInset).Top(sunbeam.SpaceUnit)
		if linked {
			reviewLinkedSteamIcon(c)
		}
		if removable {
			a.reviewRemoveAccountButton(c, item, player)
		}
	})
	if item.Clicked() {
		a.selectReviewAccount(player)
	}
	return item
}

func (a *app) reviewRemoveAccountButton(c *ui.Context, item ui.Element, player string) {
	const iconSize = 4 * sunbeam.SpaceUnit
	label := locales.RemoveReviewAccount()
	button := sunbeam.GhostButton(c, "").Absolute().End(sunbeam.SpaceUnit).Top(sunbeam.SpaceUnit).
		MinWidth(0).MinHeight(0).Size(reviewAccountMenuAvatarSize, reviewAccountMenuAvatarSize).Padding(0).
		Radius(reviewAccountMenuAvatarSize / 2).Label(label).Disabled(a.review.busy)
	visible := item.Hovered() || item.Highlighted() || button.Hovered() || button.Focused()
	if visible {
		sunbeam.Tooltip(button, label)
	} else {
		button.Opacity(0).AccessHidden(true)
	}
	button.Children(func() {
		ui.Box(c).Absolute().Start(0).End(0).Top(0).Bottom(0).Center().PassThrough().Children(func() {
			ui.Icon(c, reviewRemoveAccountIcon).Size(iconSize, iconSize).TextColor(sunbeam.Colors(c).Danger).
				PassThrough().AccessHidden(true)
		})
	})
	if button.Clicked() {
		a.review.accountToRemove = player
		a.review.accountMenu = false
		a.review.removeAccountOpen = true
	}
}

func (a *app) renderEmptyAccountControl(c *ui.Context, width float32) {
	a.review.accountMenu = false
	a.review.accountMenuBounds = ui.Rect{}
	label := locales.UnknownReviewAccount()
	style := sunbeam.TypeLabelMD
	ui.Row(c).MaxWidth(width).Shrink(1).Height(reviewSettingsSize).
		AlignItems(ui.Center).Gap(sunbeam.SpaceUnit).PaddingStart(sunbeam.SpaceTileInset).Children(func() {
		reviewAccountAvatar(c, reviewAccountAvatarProps{size: reviewAccountTriggerAvatarSize}).Shrink(0)
		ui.Text(c, label).FontSize(style.Size).FontWeight(style.Weight).
			LineHeight(style.LineHeight).TextColor(sunbeam.Colors(c).Foreground).
			SingleLine().MinWidth(0).PaddingStart(sunbeam.SpaceTileInset)
		a.reviewInlineAddAccountButton(c)
	})
}

func (a *app) reviewInlineAddAccountButton(c *ui.Context) {
	const (
		targetSize = 6 * sunbeam.SpaceUnit
		faceSize   = 4.5 * sunbeam.SpaceUnit
		iconSize   = 3 * sunbeam.SpaceUnit
	)
	label := locales.AddReviewAccount()
	button := ui.ButtonBase(c).Size(targetSize, targetSize).
		Shrink(0).Radius(targetSize / 2).Center().
		Cursor(ui.CursorPointer).Label(label).Disabled(a.review.busy)
	button.Children(func() {
		renderReviewAddAccountFace(c, faceSize, iconSize)
	})
	if button.Clicked() {
		a.openAddReviewAccountDialog()
	}
}

func (a *app) reviewAddAccountMenuButton(c *ui.Context, menu sunbeam.MenuBuilder, besideAccounts bool) ui.Element {
	const (
		faceSize = 6 * sunbeam.SpaceUnit
		iconSize = 18
	)
	label := locales.AddReviewAccount()
	button := menu.Item("").Size(reviewAccountMenuAddSize, reviewAccountMenuAddSize).
		Padding(0).Label(label).Tooltip(label).Cursor(ui.CursorPointer).AlignSelf(ui.End).Disabled(a.review.busy)
	if besideAccounts {
		button.Absolute().Top(sunbeam.SpaceUnit).End(sunbeam.SpaceUnit)
	}
	button.Children(func() {
		ui.Box(c).Absolute().Top(0).Bottom(0).Start(0).End(0).Center().PassThrough().Children(func() {
			renderReviewAddAccountFace(c, faceSize, iconSize)
		})
	})
	if button.Clicked() {
		a.openAddReviewAccountDialog()
	}
	return button
}

func renderReviewAddAccountFace(c *ui.Context, faceSize, iconSize float32) {
	face := ui.Box(c).Size(faceSize, faceSize).Center().Radius(faceSize / 2).PassThrough().AccessHidden(true)
	sunbeam.PrimaryFace(c, face).TextColor(sunbeam.Colors(c).PrimaryForeground).Children(func() {
		ui.Icon(c, reviewAddAccountIcon).Size(iconSize, iconSize).PassThrough().AccessHidden(true)
	})
}

func (a *app) openAddReviewAccountDialog() {
	r := &a.review
	r.accountDraft = ""
	r.accountError = ""
	r.accountMessage = ""
	r.accountMenu = false
	r.accountDialog = true
}

type reviewAccountAvatarProps struct {
	label  string
	bitmap *ui.Bitmap
	size   float32
}

func reviewAccountAvatar(c *ui.Context, avatar reviewAccountAvatarProps) ui.Element {
	var image ui.Element
	if avatar.bitmap == nil {
		image = sunbeam.Avatar(c, avatar.label)
		if avatar.label == "" {
			image.Children(func() {
				ui.Box(c).Absolute().Start(0).End(0).Top(0).Bottom(0).Center().PassThrough().Children(func() {
					const iconSize = 4.5 * sunbeam.SpaceUnit
					ui.Icon(c, reviewUnknownAccountIcon).Size(iconSize, iconSize).PassThrough().AccessHidden(true)
				})
			})
		}
	} else {
		image = ui.Image(c, avatar.bitmap).Fit(ui.Cover).Clip()
	}
	return image.Size(avatar.size, avatar.size).Radius(avatar.size / 2).PassThrough().AccessHidden(true)
}

func reviewLinkedSteamIcon(c *ui.Context) {
	const size = 3.5 * sunbeam.SpaceUnit
	ui.Icon(c, reviewSteamIcon).Size(size, size).Shrink(0).PassThrough().
		AccessHidden(true)
}
