//go:build windows

package desktop

import (
	"fmt"
	"math"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/LSHFGJ/KYBG/internal/calibration"
	s "github.com/egoist/mygo/style"
	"github.com/egoist/mygo/ui"
)

func (l *calibrationLab) renderRangeTab() {
	ui.Column().Style(s.Grow(1), s.MinHeight(0), s.Width(s.Fill), s.Padding(reviewGap, reviewInset, reviewGap, reviewInset), s.Gap(reviewGap)).Children(func() {
		l.renderRangeControls()
		l.renderRangeViewport()
		l.renderRangeFooter()
	})
}

func (l *calibrationLab) renderRangeControls() {
	ui.Row().Style(s.Width(s.Fill), s.Align(s.Center), s.Wrap(true), s.Gap(reviewGap)).Children(func() {
		sunbeam.Segmented(l.sigDrill, calDrillLabels...).Label("Drill mode")
		sunbeam.Segmented(l.sigScope, calScopeLabels...).Label("Active scope")
		sunbeam.Segmented(l.sigStrategy, calStrategyLabels...).Label("Scope strategy")
		sunbeam.Segmented(l.sigWeapon, calWeaponLabels...).Label("Recoil weapon")
		sunbeam.Segmented(l.sigSpeed, calTrackLabels...).Label("Target speed")
	})
	ui.Watch(l.sigDrill.Get, func(idx, _ int) { l.onDrillSelected(idx) })
	ui.Watch(l.sigScope.Get, func(_, _ int) { l.syncRangeParams() })
	ui.Watch(l.sigWeapon.Get, func(_, _ int) { l.syncRangeParams() })
	ui.Watch(l.sigSpeed.Get, func(_, _ int) { l.syncRangeParams() })
}

func (l *calibrationLab) onDrillSelected(idx int) {
	if idx < 0 || idx >= len(calDrills) {
		return
	}
	l.mu.Lock()
	if l.range3d != nil {
		_ = l.range3d.SetDrill(calDrills[idx])
	}
	l.mu.Unlock()
	l.bump()
}

func (l *calibrationLab) renderRangeViewport() {
	box := ui.Box().Style(
		s.Grow(1), s.MinHeight(80*sunbeam.SpaceUnit), s.Width(s.Fill),
		s.Radius(sunbeam.RadiusMD), s.Overflow(s.Clip), s.Cursor(s.CursorCrosshair),
	).Focusable()
	box.OnPointer(func(ev ui.PointerEvent) {
		if ev.Kind == ui.PointerPress && !l.sigLocked.Peek() {
			l.tryLockRawInput()
		}
	})
	box.Draw(func(p *ui.Painter, bounds ui.Rect) {
		l.drawRange3D(p, bounds)
	})
	l.installRangeFrameLoop(box)
}

func (l *calibrationLab) installRangeFrameLoop(box ui.Element) {
	loop := ui.OnFrame(func(f ui.Frame) bool {
		if l.closed.Load() {
			return false
		}
		if l.sigTab.Peek() != calTabRange {
			return true
		}
		dt := f.Delta.Seconds()
		if dt <= 0 || dt > 0.1 {
			dt = 1.0 / 120.0
		}
		b := box.Bounds()
		if b.W <= 0 || b.H <= 0 {
			return true
		}
		l.stepRange(dt, float64(b.W), float64(b.H))
		box.Repaint()
		return true
	})
	ui.OnCleanup(loop.Stop)
}

func (l *calibrationLab) stepRange(dt, w, h float64) {
	l.mu.Lock()
	samples := l.pending
	l.pending = nil
	r := l.range3d
	if r != nil {
		for _, smp := range samples {
			r.ApplyRawSample(smp)
		}
		r.Step(dt)
		l.scene = r.BuildScene(w, h)
	}
	l.mu.Unlock()
}

func (l *calibrationLab) drawRange3D(p *ui.Painter, bounds ui.Rect) {
	l.mu.Lock()
	scene := l.scene
	l.mu.Unlock()
	if scene.ViewW <= 0 || scene.ViewH <= 0 {
		l.stepRange(1.0/120.0, float64(bounds.W), float64(bounds.H))
		l.mu.Lock()
		scene = l.scene
		l.mu.Unlock()
	}
	p.Clip(bounds, sunbeam.RadiusMD, func() {
		drawRangeBackdrop(p, bounds, float32(scene.HorizonY))
		drawRangeGrid(p, bounds, scene.GridLines)
		drawRangeTargets(p, bounds, scene.Targets)
		drawScopeVignette(p, bounds, float32(scene.ScopeVignette))
		drawRangeReticle(p, bounds, scene.HUD.Scope, scene.ReticleOffset)
		drawRangeHUDText(p, bounds, scene.HUD, l.sigLocked.Peek(), l.sigBlocked.Peek())
	})
}

func drawRangeBackdrop(p *ui.Painter, b ui.Rect, horizon float32) {
	clampedH := min(max(horizon, 0), b.H)
	sky := ui.Rect{X: b.X, Y: b.Y, W: b.W, H: clampedH}
	ground := ui.Rect{X: b.X, Y: b.Y + clampedH, W: b.W, H: b.H - clampedH}
	p.FillGradient(sky, ui.LinearGradient{From: s.RGB(18, 22, 30), To: s.RGB(38, 44, 54), Angle: 180}, 0)
	p.FillGradient(ground, ui.LinearGradient{From: s.RGB(34, 32, 28), To: s.RGB(18, 17, 15), Angle: 180}, 0)
	p.Line(b.X, b.Y+clampedH, b.X+b.W, b.Y+clampedH, 1, s.RGBA(180, 170, 150, 0.25))
}

func drawRangeGrid(p *ui.Painter, b ui.Rect, lines []calibration.GridLine) {
	for _, gl := range lines {
		col := s.RGBA(180, 172, 158, 0.16)
		w := float32(1)
		if gl.Major {
			col = s.RGBA(230, 190, 110, 0.34)
			w = 1.4
		}
		p.Line(b.X+float32(gl.X1), b.Y+float32(gl.Y1), b.X+float32(gl.X2), b.Y+float32(gl.Y2), w, col)
		if gl.DistanceM > 0 {
			lbl := p.ShapeText(fmt.Sprintf("%.0fm", gl.DistanceM), s.Of(s.FontSize(10), s.FontFeatures("tnum")), 48)
			p.Text(lbl, b.X+float32(gl.X2)-36, b.Y+float32(gl.Y2)-12, s.RGBA(210, 200, 184, 0.55))
		}
	}
}

func drawRangeTargets(p *ui.Painter, b ui.Rect, targets []calibration.TargetSilhouette) {
	for _, t := range targets {
		if !t.Visible {
			continue
		}
		fill := s.RGB(214, 108, 62)
		if t.HitFlash > 0.05 {
			fill = fill.Mix(s.RGB(255, 244, 180), float32(min(1.0, t.HitFlash)))
		}
		var quad ui.Path
		quad.MoveTo(b.X+float32(t.TorsoQuad[0].X), b.Y+float32(t.TorsoQuad[0].Y))
		for i := 1; i < 4; i++ {
			quad.LineTo(b.X+float32(t.TorsoQuad[i].X), b.Y+float32(t.TorsoQuad[i].Y))
		}
		quad.Close()
		p.FillPath(&quad, fill)
		p.StrokePath(&quad, 1.2, s.RGBA(255, 245, 230, 0.7))

		var head ui.Path
		r := float32(math.Max(3.0, t.HeadRadiusPx))
		head.Circle(b.X+float32(t.HeadCenter.X), b.Y+float32(t.HeadCenter.Y), r)
		p.FillPath(&head, fill.Mix(s.RGB(255, 210, 130), 0.25))
		p.StrokePath(&head, 1.2, s.RGBA(255, 245, 230, 0.85))
	}
}

func drawScopeVignette(p *ui.Painter, b ui.Rect, strength float32) {
	if strength <= 0.05 {
		return
	}
	alpha := min(0.88, strength*0.95)
	p.FillRadialGradient(b, ui.RadialGradient{
		Stops: []ui.GradientStop{
			{Color: s.Transparent, At: 0.42},
			{Color: s.RGBA(5, 6, 8, alpha*0.55), At: 0.68},
			{Color: s.RGBA(4, 5, 7, alpha), At: 1.0},
		},
	}, 0)
}

func drawRangeReticle(p *ui.Painter, b ui.Rect, scope calibration.ScopeType, offset calibration.Point2D) {
	cx := b.X + b.W*0.5 + float32(offset.X)
	cy := b.Y + b.H*0.5 + float32(offset.Y)
	ret := s.RGBA(110, 255, 160, 0.92)
	if scope == calibration.ScopeIronRedDot {
		var dot ui.Path
		dot.Circle(cx, cy, 2.5)
		p.FillPath(&dot, s.RGBA(255, 75, 75, 0.95))
		return
	}
	gap, arm := float32(5), float32(12)
	if scope != calibration.ScopeGeneral && scope != calibration.ScopeTargeting {
		gap, arm = 2, 26
		p.Line(cx-44, cy, cx-gap, cy, 1, s.RGBA(220, 230, 220, 0.45))
		p.Line(cx+gap, cy, cx+44, cy, 1, s.RGBA(220, 230, 220, 0.45))
		p.Line(cx, cy+gap, cx, cy+44, 1, s.RGBA(220, 230, 220, 0.45))
	}
	p.Line(cx-arm, cy, cx-gap, cy, 1.5, ret)
	p.Line(cx+gap, cy, cx+arm, cy, 1.5, ret)
	p.Line(cx, cy-arm, cx, cy-gap, 1.5, ret)
	p.Line(cx, cy+gap, cx, cy+arm, 1.5, ret)
}

func drawRangeHUDText(p *ui.Painter, b ui.Rect, hud calibration.RangeHUD, locked, blocked bool) {
	bar := ui.Rect{X: b.X + 12, Y: b.Y + 12, W: b.W - 24, H: 30}
	p.Fill(bar, s.RGBA(12, 13, 16, 0.72), sunbeam.RadiusSM)
	top := fmt.Sprintf("Scope: %s (%.1f deg)  |  %.1f cm/360  |  Vert %.2fx  |  Hits: %d  Trials: %d",
		hud.Scope, hud.ActiveHFOVDeg, hud.ActiveCmPer360, hud.ActiveVerticalMult, hud.HitCount, hud.TrialCount)
	if hud.Drill == calibration.DrillDPIRuler {
		top = fmt.Sprintf("10cm DPI Ruler  |  Counts: %d  |  Click 'Finish 10cm Glide' below when done", hud.DPICounts)
	}
	lbl := p.ShapeText(top, s.Of(s.FontSize(12), s.FontFeatures("tnum")), bar.W-20)
	p.Text(lbl, bar.X+10, bar.Y+7, s.RGB(238, 235, 228))

	if blocked || !locked {
		msg := "Click viewport to lock mouse (Foreground WM_INPUT)  -  Press ESC to unlock"
		if blocked {
			msg = "CALIBRATION LOCKED: Close PUBG (TslGame.exe) to enable offline 3D range"
		}
		pill := ui.Rect{X: b.X + b.W*0.5 - 240, Y: b.Y + b.H - 46, W: 480, H: 30}
		p.Fill(pill, s.RGBA(14, 15, 19, 0.84), sunbeam.RadiusFull)
		t := p.ShapeText(msg, s.Of(s.FontSize(12)), pill.W-24)
		p.Text(t, pill.X+12, pill.Y+7, s.RGB(250, 235, 190))
	}
}

func (l *calibrationLab) renderRangeFooter() {
	ui.Row().Style(s.Width(s.Fill), s.Align(s.Center), s.Wrap(true), s.Gap(reviewGap)).Children(func() {
		ui.Dynamic(func() {
			_ = l.sigRev.Get()
			l.mu.Lock()
			hud := l.scene.HUD
			l.mu.Unlock()
			reviewMuted(formatRangeTelemetrySummary(hud)).Style(s.FontFeatures("tnum"))
		})
		ui.Spacer().Style(s.Grow(1))
		ui.Show(func() bool { return l.sigDrill.Get() == 1 }, func() {
			sunbeam.Button("Finish 10cm Glide").OnClick(l.finishDPIGlide)
		})
		sunbeam.Button("Reset Drill").OnClick(func() { l.onDrillSelected(l.sigDrill.Peek()) })
		sunbeam.PrimaryButton("Apply to Converter").OnClick(func() {
			l.applyRangeResults()
			l.sigTab.Set(calTabAudit)
		})
	})
}

func (l *calibrationLab) finishDPIGlide() {
	l.mu.Lock()
	r := l.range3d
	var res calibration.DPITestResult
	var err error
	if r != nil {
		res, err = r.FinishDPIRuler()
	}
	l.mu.Unlock()
	if err != nil {
		l.sigStatus.Set("DPI glide failed: " + err.Error())
		return
	}
	l.lastDPI = &res
	l.sigMeasDPI.Set(res.MeasuredDPI)
	l.sigStatus.Set(fmt.Sprintf("Measured %.0f DPI (%.1f%% deviation)", res.MeasuredDPI, res.DeviationPct))
	l.bump()
}

func formatRangeTelemetrySummary(hud calibration.RangeHUD) string {
	switch {
	case hud.Bracket != nil && hud.Bracket.TrialsCompleted > 0:
		b := hud.Bracket
		return fmt.Sprintf("Comfort bracket: %.1f-%.1f cm/360 (Rec %.1f, Fitts %.2f bps, Overshoot %.1f%%)",
			b.LowCmPer360, b.HighCmPer360, b.RecommendedCmPer360, b.AvgThroughputBPS, b.AvgOvershootPct)
	case hud.Tracking != nil:
		tr := hud.Tracking
		return fmt.Sprintf("Tracking: On-Target %.1f%% | Err %.2f deg | Lag %+.2f deg | Jitter %.2f",
			tr.TimeOnTargetPct, tr.MeanAngularErrorDeg, tr.LagBiasDeg, tr.JitterEnergy)
	case hud.Recoil != nil:
		return hud.Recoil.Summary
	case hud.StatusText != "":
		return hud.StatusText
	default:
		return "Switch scopes (1x-8x) and strategies live to compare feel."
	}
}
