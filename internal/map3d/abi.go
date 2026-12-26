package map3d

import "strconv"

// Status is a signed v1 return code. Negative statuses are also Go errors.
type Status int32

const (
	OK             Status = 0
	Pending        Status = 1
	Idle           Status = 2
	ErrInvalid     Status = -1
	ErrFormat      Status = -2
	ErrPanic       Status = -3
	ErrMissing     Status = -4
	ErrBudget      Status = -5
	ErrIO          Status = -6
	ErrUnsupported Status = -7

	RoleSolids      uint16 = 0x01ff
	RoleWater       uint16 = 1 << 9
	FloorAny        int16  = 32767
	FloorUnlevelled int16  = -32768

	OverlayBlueZone   uint32 = 1
	OverlaySafeZone   uint32 = 2
	OverlayLOSClear   uint32 = 4
	OverlayLOSBlocked uint32 = 8
	TrackTeamEnemy    uint32 = 0
	TrackTeamSelf     uint32 = 1 << 3
	TrackTeamMate     uint32 = 2 << 3
	ThemeShift               = 8
	ThemeMask         uint32 = 0x0F00
	ThemeTemperate    uint32 = 0
	ThemeDesert       uint32 = 1
	ThemeJungle       uint32 = 2
	ThemeSnow         uint32 = 3
	ThemeVolcanic     uint32 = 4
	ThemeUrban        uint32 = 5
	TrackSample       uint32 = 1
	TrackInterpolated uint32 = 2
	TrackBreak        uint32 = 4
	EffectCrease      uint32 = 1
	EffectSSAO        uint32 = 2
	EffectBasemap     uint32 = 4
	FrameSceneDirty   uint32 = 1
	FrameTrackDirty   uint32 = 2
	FrameInFlight     uint32 = 4
	FrameStreaming    uint32 = 8
)

func (s Status) Error() string {
	switch s {
	case ErrInvalid:
		return "map3d: invalid argument"
	case ErrFormat:
		return "map3d: invalid data"
	case ErrPanic:
		return "map3d: native panic"
	case ErrMissing:
		return "map3d: missing data"
	case ErrBudget:
		return "map3d: budget exceeded"
	case ErrIO:
		return "map3d: I/O failure"
	case ErrUnsupported:
		return "map3d: native API unavailable"
	}
	return "map3d: status " + strconv.Itoa(int(s))
}

func (s Status) err() error {
	if s < 0 {
		return s
	}
	return nil
}

// Job holds metre coordinates. State and subsequent fields are outputs.
type Job struct {
	Start, Finish  [3]float32
	Roles          uint16
	Floor          int16
	State          int32
	Metres         float32
	Triangle, Span uint32
	HitRole        uint16
	HitFloor       int16
}

type WorldJob struct {
	Ray  Job
	X, Z int32
}

// Config is the native layout. OpenWorld owns the temporary UTF-8 buffers.
type Config struct {
	Root, Map, Variant *byte
	Budget             uintptr
}

type Focus struct {
	East, South float32
	Width       uint32
}

type Window struct{ Candidates, Resident uintptr }

type Stats struct {
	Bytes, Peak, Budget, Tiles            uintptr
	Loads, Evictions, Queries, Traversals uintptr
}

// ViewDesc configures a native view. ChildHWND is unused and may be 0.
type ViewDesc struct {
	Bytes, ABI        uint32
	ChildHWND         uintptr
	VideoCapBytes     uint64
	WidthPx, HeightPx uint32
}

// Shared describes the view's D3D11 shared BGRA8 NT handle and dimensions.
type Shared struct {
	Bytes, ABI    uint32
	Handle        uint64
	Width, Height uint32
	Generation    uint64
}

// Camera uses column-major matrices. Rotation has one pad per column.
type Camera struct {
	Bytes, Reserved uint32
	Generation      uint64
	EyeWorld        [3]float64
	Rotation        [12]float32
	Projection      [16]float32
	VisibleRoles    uint16
	VisibleFloor    int16
	Effects         uint32
}

type TrackPoint struct {
	AnonymousID uint64
	MatchUs     int64
	World       [3]float32
	Flags       uint32
}

type FrameStatus struct {
	Bytes, Flags                    uint32
	ResidentBytes, ReservedBytes    uint64
	CompletedSubmission, Generation uint64
}

// Overlay is the native overlay layout in world metres.
type Overlay struct {
	Bytes, Flags       uint32
	TrailWindowUs      int64
	BlueZone, SafeZone [4]float32
	LOSStart, LOSEnd   [3]float32
}
