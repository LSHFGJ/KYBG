//go:build windows

package desktop

import (
	"time"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/calibration"
	"github.com/LSHFGJ/KYBG/internal/calibration/rawinput"
	"github.com/egoist/mygo"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

const (
	calWindowWidth   = 1280
	calWindowHeight  = 760
	calWindowMinW    = 1020
	calWindowMinH    = 620
	calSafetyPollGap = 1 * time.Second
)

func (a *app) openCalibrationLab() {
	if a.calLab != nil && a.calLab.win != nil && !a.calLab.win.IsDestroyed() {
		a.calLab.win.Focus()
		return
	}
	lab := newCalibrationLab()
	a.calLab = lab
	win := mygo.NewWindow(mygo.WindowOptions{
		Title:          "KYBG Calibration Lab (Offline)",
		Width:          calWindowWidth,
		Height:         calWindowHeight,
		MinWidth:       calWindowMinW,
		MinHeight:      calWindowMinH,
		UseContentSize: true,
		Content:        ui.View(func() { lab.renderWindow(a.reviewFont) }),
	})
	lab.win = win
	win.OnReadyToShow(func() {
		lab.attachRawInput()
	})
	win.OnBlur(func() {
		lab.unlockRawInput("blur")
	})
	win.OnClosed(func() {
		lab.close()
		if a.calLab == lab {
			a.calLab = nil
		}
		if a.calibrationOnly {
			a.cancel()
		}
	})
	go lab.watchGameSafety()
}

func (l *calibrationLab) attachRawInput() {
	if l.win == nil {
		return
	}
	hwnd := l.win.NativeHandle()
	if hwnd == 0 {
		return
	}
	ctrl, err := rawinput.New(rawinput.Config{
		HWND: hwnd,
		OnSample: func(smp calibration.RawSample) {
			l.mu.Lock()
			l.pending = append(l.pending, smp)
			l.mu.Unlock()
		},
		OnRelease: func(reason string) {
			if l.win != nil && !l.closed.Load() {
				l.win.Update(func() {
					if l.closed.Load() {
						return
					}
					l.sigLocked.Set(false)
					l.sigStatus.Set("Mouse unlocked (" + reason + ")")
				})
			}
		},
	})
	if err != nil {
		return
	}
	l.mu.Lock()
	l.rawCtrl = ctrl
	l.mu.Unlock()
}

func (l *calibrationLab) tryLockRawInput() {
	if !l.refreshSafety() {
		l.sigStatus.Set("Blocked: close PUBG (TslGame.exe) before running offline range")
		return
	}
	l.mu.Lock()
	ctrl := l.rawCtrl
	l.mu.Unlock()
	if ctrl == nil {
		l.attachRawInput()
		l.mu.Lock()
		ctrl = l.rawCtrl
		l.mu.Unlock()
	}
	if ctrl == nil {
		l.sigStatus.Set("Foreground WM_INPUT unavailable on this window")
		return
	}
	if err := ctrl.Lock(); err != nil {
		l.sigStatus.Set("Lock failed: " + err.Error())
		return
	}
	l.sigLocked.Set(true)
	l.sigStatus.Set("Mouse locked via foreground WM_INPUT - press ESC to release")
}

func (l *calibrationLab) unlockRawInput(reason string) {
	l.mu.Lock()
	ctrl := l.rawCtrl
	l.mu.Unlock()
	if ctrl != nil {
		ctrl.Unlock(reason)
	}
	l.sigLocked.Set(false)
}

func (l *calibrationLab) close() {
	l.closed.Store(true)
	l.stopOnce.Do(func() {
		if l.stopSafety != nil {
			close(l.stopSafety)
		}
	})
	l.mu.Lock()
	ctrl := l.rawCtrl
	l.rawCtrl = nil
	l.mu.Unlock()
	if ctrl != nil {
		_ = ctrl.Close()
	}
}

func (l *calibrationLab) watchGameSafety() {
	ticker := time.NewTicker(calSafetyPollGap)
	defer ticker.Stop()
	for {
		select {
		case <-l.stopSafety:
			return
		case <-ticker.C:
			if !l.isWindowAlive() {
				return
			}
			l.postSafetyState(l.guard.EnsureSafe() != nil)
		}
	}
}

func (l *calibrationLab) isWindowAlive() bool {
	return !l.closed.Load() && l.win != nil && !l.win.IsDestroyed()
}

func (l *calibrationLab) postSafetyState(blocked bool) {
	l.win.Update(func() {
		if l.closed.Load() {
			return
		}
		if blocked && l.sigLocked.Peek() {
			l.unlockRawInput("game_detected")
		}
		if l.sigBlocked.Peek() != blocked {
			l.sigBlocked.Set(blocked)
		}
	})
}

func (l *calibrationLab) renderWindow(font string) {
	c := ui.Current()
	theme := sunbeam.Theme(true)
	if font != "" {
		theme.Font = font
	}
	c.SetTheme(theme)
	ui.Column().Style(s.Width(s.Fill), s.Height(s.Fill)).Children(func() {
		l.renderHeaderBar()
		sunbeam.Divider().PassThrough(true)
		ui.Dynamic(func() {
			if l.sigTab.Get() == calTabAudit {
				l.unlockRawInput("tab_switch")
				l.renderAuditTab()
				return
			}
			l.renderRangeTab()
		})
	})
}

func (l *calibrationLab) renderHeaderBar() {
	ui.Row().Style(
		s.Width(s.Fill), s.Height(13*sunbeam.SpaceUnit), s.NoShrink(true),
		s.Align(s.Center), s.PaddingX(reviewInset), s.Gap(reviewGap*2),
	).Children(func() {
		calSectionTitle("Calibration Lab")
		sunbeam.Tabs(l.sigTab, "Audit & Converter", "3D Calibration Range")
		ui.Spacer().Style(s.Grow(1))
		ui.Text(func() string { return l.sigStatus.Get() }).Style(
			s.FontSize(sunbeam.TypeBodySM.Size), s.LineHeight(sunbeam.TypeBodySM.LineHeight),
			s.TextColor(func() s.Color { return sunbeam.Colors().MutedForeground }),
			s.SingleLine(true),
		)
	})
}
