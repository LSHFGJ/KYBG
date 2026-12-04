//go:build windows

package desktop

import (
	"errors"

	"github.com/egoist/mygo"
	"github.com/egoist/mygo/ui"
)

type app struct {
	pipe    string
	window  *mygo.Window
	busy    bool
	closed  bool
	heading string
	detail  string
}

func Run(pipe string) error {
	a := &app{pipe: pipe}
	mygo.App.WhenReady(func() {
		a.window = mygo.NewWindow(mygo.WindowOptions{
			Title: "KYBG Review", Width: 760, Height: 520,
			BackgroundColor: "#111318", Content: ui.View(a.view),
		})
		a.window.OnClosed(func() { a.closed = true })
		a.connect()
		a.window.Invalidate()
	})
	return mygo.App.Run()
}

func (a *app) view(c *ui.Context) {
	theme := ui.DarkTheme()
	theme.Background = ui.Hex("#111318")
	theme.Surface = ui.Hex("#20242d")
	theme.Accent = ui.Hex("#779dfb")
	c.SetTheme(theme)
	ui.Column(c).Fill().Padding(40).Gap(20).Children(func() {
		ui.Text(c, "Recorder").FontSize(30).Bold()
		ui.Text(c, a.heading).FontSize(22).Bold()
		ui.Text(c, a.detail).FontSize(14)
		label := "Retry"
		if a.heading == "Recorder connected" {
			label = "Refresh"
		}
		if a.busy {
			label = "Connecting..."
		}
		if ui.PrimaryButton(c, label).Clicked() && !a.busy {
			a.connect()
		}
	})
}

func (a *app) connect() {
	a.busy = true
	a.heading = "Connecting"
	a.detail = "Checking the recorder..."
	go func() {
		result, err := connectRecorder(a.pipe)
		mygo.RunOnMain(func() {
			if a.closed {
				return
			}
			a.busy = false
			if err != nil {
				a.heading = "Recorder unavailable"
				a.detail = "Check that the recorder is available, then try again."
				if errors.Is(err, errIncompatible) {
					a.detail = "The recorder is incompatible. Update it, then retry."
				}
			} else {
				a.heading = "Recorder connected"
				a.detail = "Status available"
				if result.State == "idle" {
					a.detail = "Idle"
				}
			}
			a.window.Invalidate()
		})
	}()
}
