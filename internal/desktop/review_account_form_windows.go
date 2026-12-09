//go:build windows

package desktop

import (
	"strings"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/desktop/locales"
	"github.com/egoist/mygo/ui"
)

func (a *app) reviewAccountForm(c *ui.Context) {
	r := &a.review
	field := ui.Field(c, locales.PlayerName(), func() {
		if sunbeam.TextInput(c.Key("pubg-name"), &r.accountDraft, "").Disabled(r.accountCheck != nil).Changed() {
			r.accountError = ""
			r.accountMessage = ""
		}
	})
	field.Description(r.accountMessage).Error(r.accountError)
	ui.Row(c).Gap(reviewGap).Justify(ui.End).Children(func() {
		if sunbeam.Button(c, locales.Cancel()).Clicked() {
			r.accountDialog = false
		}
		saveDisabled := r.busy || r.accountCheck != nil || strings.TrimSpace(r.accountDraft) == ""
		if sunbeam.PrimaryButton(c, locales.SaveReviewAccount()).Disabled(saveDisabled).Clicked() {
			a.saveReviewAccount()
		}
	})
}

func (a *app) reviewRemoveAccountDialog(c *ui.Context) {
	const iconSize = 4 * sunbeam.SpaceUnit
	r := &a.review
	if !r.removeAccountOpen {
		return
	}
	if !a.reviewAccounts.canRemove(r.accountToRemove) {
		r.removeAccountOpen = false
		return
	}
	title := locales.ConfirmRemoveReviewAccount(r.accountToRemove)
	sunbeam.Dialog(c, &r.removeAccountOpen, title, func() {
		ui.Row(c).Gap(reviewGap).Justify(ui.End).Children(func() {
			if sunbeam.GhostButton(c, locales.Cancel()).AutoFocus().Clicked() {
				r.removeAccountOpen = false
			}
			remove := sunbeam.Button(c, locales.ConfirmReviewAccountRemoval()).Disabled(r.busy)
			remove.Children(func() {
				ui.Icon(c, reviewRemoveAccountIcon).Size(iconSize, iconSize).TextColor(sunbeam.Colors(c).Danger).
					PassThrough().AccessHidden(true)
			})
			if remove.Clicked() {
				r.removeAccountOpen = false
				a.removeReviewAccount(r.accountToRemove)
			}
		})
	}).Role(ui.RoleAlertDialog)
}
