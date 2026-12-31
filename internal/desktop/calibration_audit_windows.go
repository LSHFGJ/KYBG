//go:build windows

package desktop

import (
	"fmt"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/calibration"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

func (l *calibrationLab) renderAuditTab() {
	c := ui.Current()
	ui.ScrollView().Style(s.Grow(1), s.MinHeight(0), s.Width(s.Fill), s.Padding(reviewInset), s.Gap(reviewGap*2)).Children(func() {
		l.renderAuditTopRow(c)
		ui.Row().Style(s.Width(s.Fill), s.Gap(reviewGap*2), s.Align(s.Start)).Children(func() {
			ui.Column().Style(s.Grow(1), s.MinWidth(0), s.Gap(reviewGap*2)).Children(func() {
				l.renderInputsCard()
				l.renderAuditFindingsCard()
			})
			ui.Column().Style(s.Grow(1.35), s.MinWidth(0)).Children(func() {
				l.renderScopeTableCard()
			})
		})
	})
}

func (l *calibrationLab) renderAuditTopRow(c *ui.Context) {
	ui.Row().Style(s.Width(s.Fill), s.Align(s.Center), s.Wrap(true), s.Gap(reviewGap)).Children(func() {
		ui.Dynamic(func() {
			_ = l.sigRev.Get()
			if l.sigBlocked.Get() {
				sunbeam.Badge("BLOCKED: TslGame.exe running")
			} else {
				sunbeam.Badge("Offline Safe")
			}
			sunbeam.Badge("Spec: " + l.spec.Source)
			if l.iniLoaded {
				sunbeam.Badge("INI Loaded")
			} else {
				sunbeam.Badge("INI Not Found")
			}
		})
		ui.Spacer().Style(s.Grow(1))
		sunbeam.Button("Rescan INI & OS").OnClick(func() {
			l.rescanSystemAndINI()
			l.sigStatus.Set("Rescanned Windows mouse settings and PUBG INI")
		})
		sunbeam.PrimaryButton("Copy Profile").OnClick(func() {
			if txt := l.formatClipboardSummary(); txt != "" {
				c.WriteClipboard(txt)
				l.sigStatus.Set("Copied PUBG slider + LastConverted table to clipboard")
			}
		})
	})
}

func (l *calibrationLab) renderInputsCard() {
	sunbeam.Card(func() {
		ui.Column().Style(s.Width(s.Fill), s.Gap(reviewGap)).Children(func() {
			calSectionTitle("Calibration Parameters")
			ui.Row().Style(s.Width(s.Fill), s.Wrap(true), s.Gap(reviewGap*2)).Children(func() {
				calNumberField("Nominal DPI", l.sigNomDPI, 200, 16000, 100, l.onParamChanged)
				calNumberField("Measured DPI", l.sigMeasDPI, 200, 16000, 10, l.onParamChanged)
				calNumberField("FPP FOV", l.sigFOV, calibration.MinFOVDeg, calibration.MaxFOVDeg, 1, l.onParamChanged)
				calNumberField("Base cm/360", l.sigBaseCm, 12, 80, 0.5, l.onParamChanged)
				calNumberField("Vertical Mult", l.sigVertMult, calibration.MinVerticalMultiplier, calibration.MaxVerticalMultiplier, 0.05, l.onParamChanged)
			})
			ui.Field("Scope Scaling Curve", func() {
				sunbeam.Segmented(l.sigStrategy, calStrategyLabels...).Label("Scope scaling curve")
			})
			ui.Field("Role Preference (Comfort Bracket Bias)", func() {
				sunbeam.Segmented(l.sigRole, calRoleLabels...).Label("Role preference")
			})
			ui.Watch(l.sigStrategy.Get, func(_, _ int) { l.onParamChanged() })
			ui.Watch(l.sigRole.Get, func(_, _ int) { l.bump() })
		})
	}).Style(s.Width(s.Fill))
}

func (l *calibrationLab) onParamChanged() {
	l.syncRangeParams()
	l.bump()
}

func calNumberField(label string, sig *ui.Signal[float64], lo, hi, step float64, onChange func()) {
	ui.Field(label, func() {
		sunbeam.NumberInput(sig, lo, hi, step, "Decrease "+label, "Increase "+label).
			Style(s.Width(34 * sunbeam.SpaceUnit))
	})
	ui.Watch(sig.Get, func(_, _ float64) { onChange() })
}

func (l *calibrationLab) renderAuditFindingsCard() {
	sunbeam.Card(func() {
		ui.Column().Style(s.Width(s.Fill), s.Gap(reviewGap)).Children(func() {
			calSectionTitle("System & PUBG Config Audit (Read-Only)")
			ui.Dynamic(func() {
				_ = l.sigRev.Get()
				if l.iniErr != "" {
					reviewMuted("INI error: " + l.iniErr)
				}
				for _, f := range l.auditFindings() {
					renderAuditFindingRow(f)
				}
			})
		})
	}).Style(s.Width(s.Fill))
}

func renderAuditFindingRow(f calibration.AuditFinding) {
	ui.Row().Style(s.Width(s.Fill), s.Align(s.Start), s.Gap(reviewGap), s.Padding(sunbeam.SpaceUnit, 0, sunbeam.SpaceUnit, 0)).Children(func() {
		sunbeam.Badge(auditSeverityTag(f.Severity)).Style(s.NoShrink(true))
		ui.Column().Style(s.Grow(1), s.MinWidth(0), s.Gap(2)).Children(func() {
			ui.Row().Style(s.Width(s.Fill), s.Align(s.Center), s.Gap(reviewGap)).Children(func() {
				calLabelText(f.Title)
				reviewMuted(fmt.Sprintf("%s -> %s", f.Current, f.Target)).Style(s.FontFeatures("tnum"))
			})
			reviewMuted(f.Detail)
		})
	})
}

func auditSeverityTag(sev calibration.AuditSeverity) string {
	switch sev {
	case calibration.AuditError:
		return "FIX"
	case calibration.AuditWarning:
		return "WARN"
	default:
		return "OK"
	}
}

func (l *calibrationLab) renderScopeTableCard() {
	sunbeam.Card(func() {
		ui.Column().Style(s.Width(s.Fill), s.Gap(reviewGap)).Children(func() {
			calSectionTitle("PUBG Scope Sensitivity & LastConverted Table")
			ui.Dynamic(func() {
				_ = l.sigRev.Get()
				prof, err := l.currentProfile()
				if err != nil {
					reviewMuted("Adjust inputs to valid positive ranges.")
					return
				}
				reviewMuted(fmt.Sprintf("Style: %s | Effective DPI: %.0f | Base: %.1f cm/360 | Vert: %.2fx",
					prof.AimStyle, prof.EffectiveDPI, prof.BaseCmPer360, prof.VerticalMultiplier)).Style(s.FontFeatures("tnum"))
				renderScopeTableHeader()
				sunbeam.Divider().PassThrough(true)
				rows := calibration.CompareProfiles(l.iniSnap, prof)
				for _, row := range rows {
					slot := prof.Slots[row.Scope]
					renderScopeTableRow(row, slot)
				}
			})
		})
	}).Style(s.Width(s.Fill))
}

func renderScopeTableHeader() {
	ui.Row().Style(s.Width(s.Fill), s.Align(s.Center), s.Gap(sunbeam.SpaceUnit)).Children(func() {
		calTableCell("Scope", 24*sunbeam.SpaceUnit, true)
		calTableCell("HFOV", 15*sunbeam.SpaceUnit, true)
		calTableCell("INI", 15*sunbeam.SpaceUnit, true)
		calTableCell("Rec", 15*sunbeam.SpaceUnit, true)
		calTableCell("Delta", 15*sunbeam.SpaceUnit, true)
		calTableCell("LastConverted", 26*sunbeam.SpaceUnit, true)
		calTableCell("cm/360", 18*sunbeam.SpaceUnit, true)
	})
}

func renderScopeTableRow(row calibration.SensitivityDiffRow, slot calibration.ScopeSlotValue) {
	curText, deltaText := "-", "-"
	if row.HasCurrent {
		curText = fmt.Sprintf("%.1f", row.CurrentSlider)
		deltaText = fmt.Sprintf("%+.1f", row.Delta)
	}
	ui.Row().Style(s.Width(s.Fill), s.Align(s.Center), s.Gap(sunbeam.SpaceUnit), s.Padding(3, 0, 3, 0)).Children(func() {
		calTableCell(string(row.Scope), 24*sunbeam.SpaceUnit, false)
		calTableCell(fmt.Sprintf("%.1f", slot.HFOVDeg), 15*sunbeam.SpaceUnit, false)
		calTableCell(curText, 15*sunbeam.SpaceUnit, false)
		calTableCell(fmt.Sprintf("%.1f", slot.Slider), 15*sunbeam.SpaceUnit, false)
		calTableCell(deltaText, 15*sunbeam.SpaceUnit, false)
		calTableCell(fmt.Sprintf("%.6f", slot.LastConverted), 26*sunbeam.SpaceUnit, false)
		calTableCell(fmt.Sprintf("%.1f", slot.CmPer360), 18*sunbeam.SpaceUnit, false)
	})
}

func calTableCell(text string, width float32, muted bool) {
	st := sunbeam.TypeBodySM
	col := func() s.Color { return sunbeam.Colors().Foreground }
	if muted {
		col = func() s.Color { return sunbeam.Colors().MutedForeground }
	}
	ui.Text(text).Style(
		s.Width(width), s.NoShrink(true), s.SingleLine(true),
		s.FontSize(st.Size), s.FontWeight(st.Weight), s.LineHeight(st.LineHeight),
		s.FontFeatures("tnum"), s.TextColor(col),
	)
}

func calSectionTitle(text string) {
	st := sunbeam.TypeLabelMD
	ui.Text(text).Style(
		s.FontSize(st.Size), s.FontWeight(st.Weight), s.LineHeight(st.LineHeight),
		s.TextColor(func() s.Color { return sunbeam.Colors().Foreground }),
	)
}

func calLabelText(text string) {
	st := sunbeam.TypeBodySM
	ui.Text(text).Style(
		s.FontSize(st.Size), s.FontWeight(sunbeam.TypeLabelMD.Weight), s.LineHeight(st.LineHeight),
		s.TextColor(func() s.Color { return sunbeam.Colors().Foreground }),
	)
}
