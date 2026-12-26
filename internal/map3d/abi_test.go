package map3d

import (
	"slices"
	"testing"
	"unsafe"
)

// Each row lists sizeof followed by every offsetof in C declaration order.
func TestWorldABI(t *testing.T) {
	if unsafe.Sizeof(uintptr(0)) != 8 {
		t.Skip("64-bit ABI")
	}
	var j Job
	checkLayout(t, []uintptr{48, 0, 12, 24, 26, 28, 32, 36, 40, 44, 46}, []uintptr{
		unsafe.Sizeof(j), unsafe.Offsetof(j.Start), unsafe.Offsetof(j.Finish),
		unsafe.Offsetof(j.Roles), unsafe.Offsetof(j.Floor), unsafe.Offsetof(j.State),
		unsafe.Offsetof(j.Metres), unsafe.Offsetof(j.Triangle), unsafe.Offsetof(j.Span),
		unsafe.Offsetof(j.HitRole), unsafe.Offsetof(j.HitFloor)})
	var w WorldJob
	checkLayout(t, []uintptr{56, 0, 48, 52}, []uintptr{
		unsafe.Sizeof(w), unsafe.Offsetof(w.Ray), unsafe.Offsetof(w.X), unsafe.Offsetof(w.Z)})
	var c Config
	checkLayout(t, []uintptr{32, 0, 8, 16, 24}, []uintptr{
		unsafe.Sizeof(c), unsafe.Offsetof(c.Root), unsafe.Offsetof(c.Map), unsafe.Offsetof(c.Variant), unsafe.Offsetof(c.Budget)})
	var f Focus
	checkLayout(t, []uintptr{12, 0, 4, 8}, []uintptr{
		unsafe.Sizeof(f), unsafe.Offsetof(f.East), unsafe.Offsetof(f.South), unsafe.Offsetof(f.Width)})
	var v Window
	checkLayout(t, []uintptr{16, 0, 8}, []uintptr{
		unsafe.Sizeof(v), unsafe.Offsetof(v.Candidates), unsafe.Offsetof(v.Resident)})
	var s Stats
	checkLayout(t, []uintptr{64, 0, 8, 16, 24, 32, 40, 48, 56}, []uintptr{
		unsafe.Sizeof(s), unsafe.Offsetof(s.Bytes), unsafe.Offsetof(s.Peak), unsafe.Offsetof(s.Budget),
		unsafe.Offsetof(s.Tiles), unsafe.Offsetof(s.Loads), unsafe.Offsetof(s.Evictions),
		unsafe.Offsetof(s.Queries), unsafe.Offsetof(s.Traversals)})
}

func TestViewABI(t *testing.T) {
	if unsafe.Sizeof(uintptr(0)) != 8 {
		t.Skip("64-bit ABI")
	}
	var d ViewDesc
	checkLayout(t, []uintptr{32, 0, 4, 8, 16, 24, 28}, []uintptr{
		unsafe.Sizeof(d), unsafe.Offsetof(d.Bytes), unsafe.Offsetof(d.ABI), unsafe.Offsetof(d.ChildHWND),
		unsafe.Offsetof(d.VideoCapBytes), unsafe.Offsetof(d.WidthPx), unsafe.Offsetof(d.HeightPx)})
	var c Camera
	checkLayout(t, []uintptr{160, 0, 4, 8, 16, 40, 88, 152, 154, 156}, []uintptr{
		unsafe.Sizeof(c), unsafe.Offsetof(c.Bytes), unsafe.Offsetof(c.Reserved), unsafe.Offsetof(c.Generation),
		unsafe.Offsetof(c.EyeWorld), unsafe.Offsetof(c.Rotation), unsafe.Offsetof(c.Projection),
		unsafe.Offsetof(c.VisibleRoles), unsafe.Offsetof(c.VisibleFloor), unsafe.Offsetof(c.Effects)})
	var p TrackPoint
	checkLayout(t, []uintptr{32, 0, 8, 16, 28}, []uintptr{
		unsafe.Sizeof(p), unsafe.Offsetof(p.AnonymousID), unsafe.Offsetof(p.MatchUs), unsafe.Offsetof(p.World), unsafe.Offsetof(p.Flags)})
	var f FrameStatus
	checkLayout(t, []uintptr{40, 0, 4, 8, 16, 24, 32}, []uintptr{
		unsafe.Sizeof(f), unsafe.Offsetof(f.Bytes), unsafe.Offsetof(f.Flags), unsafe.Offsetof(f.ResidentBytes),
		unsafe.Offsetof(f.ReservedBytes), unsafe.Offsetof(f.CompletedSubmission), unsafe.Offsetof(f.Generation)})
	var sh Shared
	checkLayout(t, []uintptr{32, 0, 4, 8, 16, 20, 24}, []uintptr{
		unsafe.Sizeof(sh), unsafe.Offsetof(sh.Bytes), unsafe.Offsetof(sh.ABI), unsafe.Offsetof(sh.Handle),
		unsafe.Offsetof(sh.Width), unsafe.Offsetof(sh.Height), unsafe.Offsetof(sh.Generation)})
}

func checkLayout(t *testing.T, want, got []uintptr) {
	t.Helper()
	if !slices.Equal(want, got) {
		t.Errorf("want %v, got %v", want, got)
	}
}

func TestABICodes(t *testing.T) {
	for i, s := range []Status{OK, Pending, Idle} {
		if s != Status(i) || s.err() != nil {
			t.Errorf("unexpected success code %d", s)
		}
	}
	for i, s := range []Status{ErrInvalid, ErrFormat, ErrPanic, ErrMissing, ErrBudget, ErrIO, ErrUnsupported} {
		if s != Status(-1-i) || s.err() != s || s.Error() == "" {
			t.Errorf("unexpected error code %d", s)
		}
	}
}

func TestABIMasks(t *testing.T) {
	got := [10]uint32{TrackSample, TrackInterpolated, TrackBreak, EffectCrease, EffectSSAO, EffectBasemap, FrameSceneDirty, FrameTrackDirty, FrameInFlight, FrameStreaming}
	if got != [10]uint32{1, 2, 4, 1, 2, 4, 1, 2, 4, 8} {
		t.Fatal(got)
	}
	if RoleSolids != 0x01ff || RoleWater != 1<<9 || RoleSolids&RoleWater != 0 {
		t.Fatal("invalid role mask")
	}
	if FloorAny != 32767 || FloorUnlevelled != -32768 {
		t.Fatal("invalid floor")
	}
}
