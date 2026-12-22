//go:build windows

package desktop

import (
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	s "github.com/egoist/mygo/style"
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

type reviewAccountTriggerKey struct {
	player string
	label  string
	linked bool
	avatar *ui.Bitmap
}

func (a *app) reviewIsBusy() bool {
	_ = a.sig.review.Get()
	return a.review.busy
}

func (a *app) reviewAccountTriggerState() reviewAccountTriggerKey {
	accounts := &a.reviewAccounts
	player, label := accounts.active, accounts.active
	if label == "" {
		label = locales.UnknownReviewAccount()
	}
	if accounts.showAll {
		player, label = "", locales.AllReviewRecordings()
	}
	return reviewAccountTriggerKey{
		player: player,
		label:  label,
		linked: accounts.matchesSteamOwner(player),
		avatar: accounts.avatar(player),
	}
}

func (a *app) reviewAccountSelector(widthVal *ui.Memo[float32]) {
	ui.Show(func() bool {
		_ = a.sig.catalog.Get()
		_ = a.sig.review.Get()
		return a.reviewAccounts.isEmpty()
	}, func() {
		a.renderEmptyAccountControl(widthVal)
	}, func() {
		ui.DynamicOn(func() reviewAccountTriggerKey {
			_ = a.sig.catalog.Get()
			_ = a.sig.review.Get()
			return a.reviewAccountTriggerState()
		}, func(key reviewAccountTriggerKey) {
			a.renderAccountMenuTrigger(widthVal, key)
		})
	})
}

func (a *app) renderAccountMenuTrigger(widthVal *ui.Memo[float32], key reviewAccountTriggerKey) {
	trigger := sunbeam.Menu(a.sig.accountMenu, key.label, a.reviewAccountOptions).Label(key.label).Style(
		s.Dynamic(func() s.Attr {
			p := sunbeam.Colors()
			return s.Of(s.Background(s.Transparent), s.Hover(s.Background(p.FlatFaceHover)), s.Pressed(s.Background(p.FlatFacePressed)))
		}),
		s.MaxWidth(func() s.Length { return s.Px(widthVal.Get()) }), s.Shrink(1), s.Justify(s.Start),
		s.PaddingStart(sunbeam.SpaceTileInset*2+reviewAccountTriggerAvatarSize), s.PaddingEnd(sunbeam.SpaceTileInset), s.Gap(sunbeam.SpaceUnit),
	)
	if key.linked {
		trigger.Description(locales.SteamLinked())
	}
	trigger.Children(func() {
		reviewAccountAvatar(reviewAccountAvatarProps{key.player, key.avatar, reviewAccountTriggerAvatarSize}).
			Style(s.Position(s.Absolute), s.InsetStart(sunbeam.SpaceTileInset), s.Top(sunbeam.SpaceUnit))
		if key.linked {
			reviewLinkedSteamIcon()
		}
	})
}

func (a *app) reviewAccountOptions(menu sunbeam.MenuBuilder) {
	c := ui.Current()
	ui.Dynamic(func() {
		_ = a.sig.catalog.Get()
		profiles := a.reviewAccounts.profiles()
		var bounds ui.Rect
		for _, player := range profiles {
			bounds = unionRects(bounds, a.reviewAccountOption(menu, player).Key(player).Bounds())
		}
		bounds = unionRects(bounds, a.reviewAddAccountMenuButton(menu, len(profiles) > 0).Bounds())
		if len(profiles) > 0 {
			menu.Separator()
			bounds = unionRects(bounds, a.reviewAllRecordingsOption(menu).Bounds())
		}
		a.review.accountMenuBounds = syncFloatingOverlayBounds(true, expandMenuBounds(bounds, reviewMenuMinWidth), func() { c.After(0, a.notifyOverlay) })
	})
}

func (a *app) reviewAllRecordingsOption(menu sunbeam.MenuBuilder) ui.Element {
	label := locales.AllReviewRecordings()
	return menu.Item(label).Role(ui.RoleMenuItemRadio).Label(label).
		Checked(func() bool {
			_ = a.sig.catalog.Get()
			return a.reviewAccounts.showAll
		}).Disabled(a.reviewIsBusy).OnClick(func() {
		a.reviewAccounts.showAll = true
		a.refreshReviewRecordings()
		a.notifyCatalog()
		a.notifyReview()
	})
}

func (a *app) reviewAccountOption(menu sunbeam.MenuBuilder, player string) ui.Element {
	accounts := &a.reviewAccounts
	removable, linked := accounts.canRemove(player), accounts.matchesSteamOwner(player)
	item := menu.Item(player).Group().Role(ui.RoleMenuItemRadio).Label(player).
		Checked(func() bool {
			_ = a.sig.catalog.Get()
			return !accounts.showAll && strings.EqualFold(player, accounts.active)
		}).Disabled(a.reviewIsBusy).Style(
		s.MarginEnd(reviewAccountMenuActionWidth),
		s.PaddingStart(reviewAccountMenuItemInset+reviewAccountMenuAvatarSize+sunbeam.SpaceTileInset),
	)
	if removable {
		item.Style(s.PaddingEnd(reviewAccountMenuAvatarSize + sunbeam.SpaceTileInset))
	}
	if linked {
		item.Description(locales.SteamLinked())
	}
	item.Children(func() {
		reviewAccountAvatar(reviewAccountAvatarProps{player, accounts.avatar(player), reviewAccountMenuAvatarSize}).
			Style(s.Position(s.Absolute), s.InsetStart(reviewAccountMenuItemInset), s.Top(sunbeam.SpaceUnit))
		if linked {
			reviewLinkedSteamIcon()
		}
		if removable {
			a.reviewRemoveAccountButton(player)
		}
	})
	return item.OnClick(func() {
		a.selectReviewAccount(player)
		a.notifyCatalog()
		a.notifyReview()
	})
}

func (a *app) reviewRemoveAccountButton(player string) {
	const iconSize = 4 * sunbeam.SpaceUnit
	label := locales.RemoveReviewAccount()
	button := sunbeam.GhostButton("").Label(label).Tooltip(label).Disabled(a.reviewIsBusy).Style(
		s.Position(s.Absolute), s.InsetEnd(sunbeam.SpaceUnit), s.Top(sunbeam.SpaceUnit),
		s.MinWidth(0), s.MinHeight(0), s.Width(reviewAccountMenuAvatarSize), s.Height(reviewAccountMenuAvatarSize),
		s.Padding(0), s.Radius(reviewAccountMenuAvatarSize/2), s.Opacity(0),
		s.GroupHover(s.Opacity(1)), s.GroupFocusWithin(s.Opacity(1)), s.Hover(s.Opacity(1)), s.Focused(s.Opacity(1)),
	)
	button.Children(func() {
		ui.Box().Style(s.Position(s.Absolute), s.InsetStart(0), s.InsetEnd(0), s.Top(0), s.Bottom(0), s.Align(s.Center), s.Justify(s.Center)).
			PassThrough(true).Children(func() {
			ui.Icon(reviewRemoveAccountIcon).Style(
				s.Width(iconSize), s.Height(iconSize),
				s.TextColor(func() s.Color { return sunbeam.Colors().Danger }),
			).PassThrough(true).AccessHidden(true)
		})
	})
	button.OnClick(func() {
		a.review.accountToRemove = player
		a.review.accountMenu = false
		a.review.removeAccountOpen = true
		a.notifyReview()
	})
}

func (a *app) renderEmptyAccountControl(widthVal *ui.Memo[float32]) {
	if a.review.accountMenu {
		a.review.accountMenu = false
		a.review.accountMenuBounds = ui.Rect{}
		ui.Current().After(0, func() { a.sig.accountMenu.Set(false) })
	}
	st := sunbeam.TypeLabelMD
	ui.Row().Style(
		s.MaxWidth(func() s.Length { return s.Px(widthVal.Get()) }), s.Shrink(1),
		s.Height(reviewSettingsSize), s.Align(s.Center), s.Gap(sunbeam.SpaceUnit), s.PaddingStart(sunbeam.SpaceTileInset),
	).Children(func() {
		reviewAccountAvatar(reviewAccountAvatarProps{size: reviewAccountTriggerAvatarSize}).Style(s.NoShrink(true))
		ui.Text(locales.UnknownReviewAccount()).Style(
			s.FontSize(st.Size), s.FontWeight(st.Weight), s.LineHeight(st.LineHeight),
			s.TextColor(func() s.Color { return sunbeam.Colors().Foreground }),
			s.SingleLine(true), s.MinWidth(0), s.PaddingStart(sunbeam.SpaceTileInset),
		)
		a.reviewInlineAddAccountButton()
	})
}

func (a *app) reviewInlineAddAccountButton() {
	const (
		targetSize = 6 * sunbeam.SpaceUnit
		faceSize   = 4.5 * sunbeam.SpaceUnit
		iconSize   = 3 * sunbeam.SpaceUnit
	)
	ui.ButtonBase().Style(
		s.Width(targetSize), s.Height(targetSize), s.NoShrink(true),
		s.Radius(targetSize/2), s.Align(s.Center), s.Justify(s.Center), s.Cursor(s.CursorPointer),
	).Label(locales.AddReviewAccount()).Disabled(a.reviewIsBusy).Children(func() {
		renderReviewAddAccountFace(faceSize, iconSize)
	}).OnClick(a.openAddReviewAccountDialog)
}

func (a *app) reviewAddAccountMenuButton(menu sunbeam.MenuBuilder, besideAccounts bool) ui.Element {
	const (
		faceSize = 6 * sunbeam.SpaceUnit
		iconSize = 18
	)
	label := locales.AddReviewAccount()
	button := menu.Item("").Label(label).Tooltip(label).Disabled(a.reviewIsBusy).Style(
		s.Width(reviewAccountMenuAddSize), s.Height(reviewAccountMenuAddSize),
		s.Padding(0), s.Cursor(s.CursorPointer), s.AlignSelf(s.End),
	)
	if besideAccounts {
		button.Style(s.Position(s.Absolute), s.Top(sunbeam.SpaceUnit), s.InsetEnd(sunbeam.SpaceUnit))
	}
	button.Children(func() {
		ui.Box().Style(s.Position(s.Absolute), s.Top(0), s.Bottom(0), s.InsetStart(0), s.InsetEnd(0), s.Align(s.Center), s.Justify(s.Center)).
			PassThrough(true).Children(func() { renderReviewAddAccountFace(faceSize, iconSize) })
	})
	return button.OnClick(a.openAddReviewAccountDialog)
}

func renderReviewAddAccountFace(faceSize, iconSize float32) {
	face := ui.Box().Style(s.Width(faceSize), s.Height(faceSize), s.Align(s.Center), s.Justify(s.Center), s.Radius(faceSize/2)).
		PassThrough(true).AccessHidden(true)
	sunbeam.PrimaryFace(face).Style(s.TextColor(func() s.Color { return sunbeam.Colors().PrimaryForeground })).Children(func() {
		ui.Icon(reviewAddAccountIcon).Style(s.Width(iconSize), s.Height(iconSize)).PassThrough(true).AccessHidden(true)
	})
}

func (a *app) openAddReviewAccountDialog() {
	r := &a.review
	r.accountDraft = ""
	r.accountError = ""
	r.accountMessage = ""
	r.accountMenu = false
	r.accountDialog = true
	a.notifyReview()
}

type reviewAccountAvatarProps struct {
	label  string
	bitmap *ui.Bitmap
	size   float32
}

func reviewAccountAvatar(avatar reviewAccountAvatarProps) ui.Element {
	var image ui.Element
	if avatar.bitmap == nil {
		image = sunbeam.Avatar(avatar.label)
		if avatar.label == "" {
			image.Children(func() {
				ui.Box().Style(s.Position(s.Absolute), s.InsetStart(0), s.InsetEnd(0), s.Top(0), s.Bottom(0), s.Align(s.Center), s.Justify(s.Center)).
					PassThrough(true).Children(func() {
					const iconSize = 4.5 * sunbeam.SpaceUnit
					ui.Icon(reviewUnknownAccountIcon).Style(s.Width(iconSize), s.Height(iconSize)).PassThrough(true).AccessHidden(true)
				})
			})
		}
	} else {
		image = ui.Image(avatar.bitmap).Fit(ui.Cover).Style(s.Overflow(s.Clip))
	}
	return image.Style(s.Width(avatar.size), s.Height(avatar.size), s.Radius(avatar.size/2)).PassThrough(true).AccessHidden(true)
}

func reviewLinkedSteamIcon() {
	const size = 3.5 * sunbeam.SpaceUnit
	ui.Icon(reviewSteamIcon).Style(s.Width(size), s.Height(size), s.NoShrink(true)).PassThrough(true).AccessHidden(true)
}
