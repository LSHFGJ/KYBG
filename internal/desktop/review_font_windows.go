//go:build windows

package desktop

import (
	"os"
	"path/filepath"

	"github.com/egoist/mygo/ui"
)

func loadReviewFont() string {
	const family = "IBM Plex Sans"
	const maxFontBytes = 1 << 20
	exe, err := os.Executable()
	if err != nil {
		return ""
	}
	for _, name := range []string{"IBMPlexSans-Regular.ttf", "IBMPlexSans-Medium.ttf"} {
		path := filepath.Join(filepath.Dir(exe), "review-fonts", name)
		info, err := os.Stat(path)
		if err != nil || !info.Mode().IsRegular() || info.Size() > maxFontBytes {
			return ""
		}
		data, err := os.ReadFile(path)
		if err != nil || ui.RegisterFont(data, family) != nil {
			return ""
		}
	}
	return family
}
