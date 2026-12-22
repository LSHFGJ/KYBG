//go:build windows

package desktop

import (
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

func (a *app) reviewAccountForm() {
	r := &a.review
	draft := ui.NewSignal(r.accountDraft)
	ui.Watch(func() string {
		_ = a.sig.review.Get()
		return r.accountDraft
	}, func(val, _ string) {
		syncStringSignal(draft, val)
	})
	field := ui.Field(locales.PlayerName(), func() {
		sunbeam.TextInput(draft, "").OnChange(func() {
			r.accountDraft = draft.Peek()
			r.accountError = ""
			r.accountMessage = ""
			a.notifyReview()
		}).Disabled(func() bool {
			_ = a.sig.review.Get()
			return r.accountCheck != nil
		}).Key("pubg-name")
	})
	field.Description(func() string {
		_ = a.sig.review.Get()
		return r.accountMessage
	}).Error(func() string {
		_ = a.sig.review.Get()
		return r.accountError
	})
	ui.Row().Style(s.Gap(reviewGap), s.Justify(s.End)).Children(func() {
		sunbeam.Button(locales.Cancel()).OnClick(func() {
			r.accountDialog = false
			a.notifyReview()
		})
		sunbeam.PrimaryButton(locales.SaveReviewAccount()).Disabled(func() bool {
			_ = a.sig.review.Get()
			return r.busy || r.accountCheck != nil || strings.TrimSpace(r.accountDraft) == ""
		}).OnClick(a.saveReviewAccount)
	})
}

func (a *app) reviewRemoveAccountDialog() {
	r := &a.review
	ui.Watch(func() bool {
		_ = a.sig.review.Get()
		_ = a.sig.catalog.Get()
		return a.sig.removeAccountOpen.Get() && !a.reviewAccounts.canRemove(r.accountToRemove)
	}, func(invalid, _ bool) {
		if invalid {
			r.removeAccountOpen = false
			a.sig.removeAccountOpen.Set(false)
		}
	})
	ui.DynamicOn(func() string {
		_ = a.sig.review.Get()
		return r.accountToRemove
	}, func(player string) {
		if player == "" {
			return
		}
		a.renderRemoveAccountDialog(player)
	})
}

func (a *app) renderRemoveAccountDialog(player string) {
	const iconSize = 4 * sunbeam.SpaceUnit
	r := &a.review
	title := locales.ConfirmRemoveReviewAccount(player)
	sunbeam.Dialog(a.sig.removeAccountOpen, title, func() {
		ui.Row().Style(s.Gap(reviewGap), s.Justify(s.End)).Children(func() {
			sunbeam.GhostButton(locales.Cancel()).AutoFocus().OnClick(func() {
				r.removeAccountOpen = false
				a.notifyReview()
			})
			remove := sunbeam.Button(locales.ConfirmReviewAccountRemoval()).Disabled(func() bool {
				_ = a.sig.review.Get()
				return r.busy
			})
			remove.Children(func() {
				ui.Icon(reviewRemoveAccountIcon).Style(
					s.Width(iconSize),
					s.Height(iconSize),
					s.TextColor(func() s.Color { return sunbeam.Colors().Danger }),
				).PassThrough(true).AccessHidden(true)
			})
			remove.OnClick(func() {
				r.removeAccountOpen = false
				a.removeReviewAccount(player)
				a.notifyCatalog()
				a.notifyReview()
			})
		})
	})
}
