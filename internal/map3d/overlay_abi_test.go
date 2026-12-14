package map3d

import (
	"testing"
	"unsafe"
)

func TestOverlayABI(t *testing.T) {
	var o Overlay
	checkLayout(t, []uintptr{72, 0, 4, 8, 16, 32, 48, 60}, []uintptr{unsafe.Sizeof(o), unsafe.Offsetof(o.Bytes), unsafe.Offsetof(o.Flags), unsafe.Offsetof(o.TrailWindowUs), unsafe.Offsetof(o.BlueZone), unsafe.Offsetof(o.SafeZone), unsafe.Offsetof(o.LOSStart), unsafe.Offsetof(o.LOSEnd)})
	for _, b := range unsafe.Slice((*byte)(unsafe.Pointer(&o)), int(unsafe.Sizeof(o))) {
		if b != 0 {
			t.Fatal("nonzero byte in zero overlay")
		}
	}
}

func TestMapThemes(t *testing.T) {
	for slug, want := range map[string]uint32{"erangel": ThemeTemperate, "taego": ThemeTemperate, "miramar": ThemeDesert, "karakin": ThemeDesert, "sanhok": ThemeJungle, "vikendi": ThemeSnow, "paramo": ThemeVolcanic, "haven": ThemeUrban, "deston": ThemeUrban, "rondo": ThemeUrban} {
		m, ok := LookupMap(slug)
		if !ok || m.Theme != want {
			t.Errorf("%s: %v", slug, m)
		}
	}
}
