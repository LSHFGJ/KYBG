//go:build windows

package desktop

import (
	"bytes"
	"image"
	"image/draw"
	"image/jpeg"
	"io"
	"math"
	"os"
	"path/filepath"
	"sync"

	"github.com/AstraFoundry/design/packages/mygo/sunbeam"
	"github.com/egoist/mygo/ui"
)

const (
	reviewMapArtWidth  = 36 * sunbeam.SpaceUnit
	reviewMapRowHeight = 11 * sunbeam.SpaceUnit
	reviewMapMaxBytes  = 16 << 20
	reviewMapMaxPixels = 16 << 20
)

var reviewMapArtSubdirs = []string{
	filepath.Join("assets", "maps"),
	"review-map-art",
}

var reviewMapArtFiles = map[string]string{
	"Erangel": "erangel-pochinki.jpg", "Miramar": "miramar-partona.jpg",
	"Sanhok": "sanhok-bootcamp.jpg", "Karakin": "karakin-dome.jpg",
	"Paramo": "paramo-volcano.jpg", "Taego": "taego-temple.jpg",
	"Deston": "deston-ripton.jpg", "Vikendi": "vikendi-cosmodrome.jpg",
	"Rondo": "rondo-lake.jpg", "Haven": "haven-waterfront.jpg",
}

type reviewMapArtKey struct {
	packDir string
	name    string
}

type reviewMapArtBgProps struct {
	packDir string
	mapName string
	offset  float32
}

var reviewMapArtCache sync.Map

func reviewMapArt(packDir, name string) *ui.Bitmap {
	file, ok := reviewMapArtFiles[name]
	if !ok {
		return nil
	}
	resolved := resolveMap3DPackDir(packDir, defaultMap3DPackEnv())
	key := reviewMapArtKey{packDir: resolved, name: name}
	entry, _ := reviewMapArtCache.LoadOrStore(key, sync.OnceValue(func() *ui.Bitmap {
		return loadReviewMapArt(resolved, file)
	}))
	return entry.(func() *ui.Bitmap)()
}

func reviewMapArtCandidates(packDir, exeDir, file string) []string {
	var dirs []string
	if packDir != "" {
		dirs = append(dirs, packDir)
	}
	if exeDir != "" && exeDir != packDir {
		dirs = append(dirs, exeDir)
	}
	out := make([]string, 0, len(dirs)*len(reviewMapArtSubdirs))
	for _, root := range dirs {
		for _, sub := range reviewMapArtSubdirs {
			out = append(out, filepath.Join(root, sub, file))
		}
	}
	return out
}

func openReviewMapArt(packDir, exeDir, file string) (*os.File, error) {
	var lastErr error = os.ErrNotExist
	for _, candidate := range reviewMapArtCandidates(packDir, exeDir, file) {
		f, err := os.Open(candidate)
		if err == nil {
			return f, nil
		}
		lastErr = err
	}
	return nil, lastErr
}

func loadReviewMapArt(packDir, file string) *ui.Bitmap {
	exeDir := ""
	if exe, err := os.Executable(); err == nil {
		exeDir = filepath.Dir(exe)
	}
	f, err := openReviewMapArt(packDir, exeDir, file)
	if err != nil {
		return nil
	}
	defer func() { _ = f.Close() }()
	data, err := io.ReadAll(io.LimitReader(f, reviewMapMaxBytes+1))
	if err != nil || len(data) > reviewMapMaxBytes {
		return nil
	}
	config, err := jpeg.DecodeConfig(bytes.NewReader(data))
	if err != nil || config.Width <= 0 || config.Height <= 0 || config.Width > reviewMapMaxPixels/config.Height {
		return nil
	}
	source, err := jpeg.Decode(bytes.NewReader(data))
	if err != nil {
		return nil
	}
	return ui.NewBitmap(fadeReviewMapArt(source))
}

func fadeReviewMapArt(source image.Image) *image.NRGBA {
	bounds := source.Bounds()
	ratio := float64(reviewMapArtWidth / reviewMapRowHeight)
	cropWidth := min(bounds.Dx(), max(1, int(float64(bounds.Dy())*ratio)))
	cropHeight := min(bounds.Dy(), max(1, int(float64(bounds.Dx())/ratio)))
	bounds.Max = bounds.Min.Add(image.Pt(cropWidth, cropHeight))
	art := image.NewNRGBA(bounds)
	draw.Draw(art, bounds, source, bounds.Min, draw.Src)
	span := max(float64(bounds.Dx()-1)*(1-0.42), 1)
	for x := bounds.Min.X; x < bounds.Max.X; x++ {
		remaining := min(max(float64(bounds.Max.X-1-x)/span, 0), 1)
		alpha := uint8(255*math.Pow(remaining, 1.5) + 0.5)
		for y := bounds.Min.Y; y < bounds.Max.Y; y++ {
			art.Pix[art.PixOffset(x, y)+3] = alpha
		}
	}
	return art
}

func reviewMapCellBackground(c *ui.Context, props reviewMapArtBgProps) {
	if props.offset >= reviewMapArtWidth {
		return
	}
	art := reviewMapArt(props.packDir, props.mapName)
	if art == nil {
		return
	}
	scrim := sunbeam.Colors(c).Scrim
	shade := scrim.Alpha(0.48)
	ui.Box(c).Absolute().Top(0).Bottom(0).Left(0).Right(0).ZIndex(-1).
		PassThrough().AccessHidden(true).Draw(func(p *ui.Painter, bounds ui.Rect) {
		strip := ui.Rect{X: bounds.X - props.offset, Y: bounds.Y, W: reviewMapArtWidth, H: bounds.H}
		p.Image(art, strip, ui.FillBox)
		p.FillGradient(strip, ui.LinearGradient{Angle: 90, Stops: []ui.GradientStop{
			{Color: scrim.Alpha(0), At: 0}, {Color: shade, At: 0.15},
			{Color: shade, At: 0.65}, {Color: scrim.Alpha(0), At: 1},
		}}, 0)
	})
}
