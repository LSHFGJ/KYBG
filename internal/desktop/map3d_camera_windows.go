//go:build windows

package desktop

import (
	"math"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

const (
	map3dDefaultYaw      = 0.7853981633974483 // pi/4
	map3dDefaultPitch    = 0.72
	map3dDefaultDistance = 220.0
	map3dMinPitch        = 0.12
	map3dMaxPitch        = 1.48
	map3dMinDistance     = 12.0
	map3dMaxDistance     = 8500.0
	map3dOrbitStep       = 0.006
	map3dPanScale        = 0.0015
	map3dZoomBase        = 0.88
	map3dWheelNotch      = 120.0
	map3dScrollNotchDIP  = 99.0 // Windows default 3 lines * 33 DIPs/line
	map3dFOVYDeg         = 48.0
	map3dMinNear         = 0.5
	map3dNearScale       = 0.002
	map3dMinFar          = 2500.0
	map3dFarScale        = 6.0
	map3dRoofRoleBit     = 3
)

var map3dFloorOptions = []string{"All", "Auto", "B2", "B1", "1F", "2F", "3F", "4F"}

var map3dFloorByLabel = map[string]int16{
	"All": map3d.FloorAny,
	"B2":  -2,
	"B1":  -1,
	"1F":  0,
	"2F":  1,
	"3F":  2,
	"4F":  3,
}

type vec3 struct {
	x, y, z float64
}

type map3dCameraState struct {
	target     [3]float64
	yaw        float64
	pitch      float64
	distance   float64
	follow     bool
	hideRoofs  bool
	creases    bool
	ssao       bool
	basemap    bool
	floorLabel string
	theme      uint32
	autoFloor  int16
	generation uint64
}

func newMap3DCameraState() map3dCameraState {
	return map3dCameraState{
		yaw:        map3dDefaultYaw,
		pitch:      map3dDefaultPitch,
		distance:   map3dDefaultDistance,
		follow:     true,
		creases:    true,
		ssao:       true,
		basemap:    true,
		floorLabel: map3dFloorOptions[0],
		autoFloor:  map3d.FloorAny,
		generation: 1,
	}
}

func (c *map3dCameraState) reset(target [3]float64) {
	c.target = target
	c.yaw = map3dDefaultYaw
	c.pitch = map3dDefaultPitch
	c.distance = map3dDefaultDistance
	c.follow = true
	c.generation++
}

func (c *map3dCameraState) setTarget(target [3]float64) {
	if c.target == target {
		return
	}
	c.target = target
	c.generation++
}

func (c *map3dCameraState) orbit(dx, dy int) {
	if dx == 0 && dy == 0 {
		return
	}
	c.yaw -= float64(dx) * map3dOrbitStep
	c.pitch = clampFloat64(c.pitch+float64(dy)*map3dOrbitStep, map3dMinPitch, map3dMaxPitch)
	c.generation++
}

func (c *map3dCameraState) pan(dx, dy int) {
	if dx == 0 && dy == 0 {
		return
	}
	c.follow = false
	scale := c.distance * map3dPanScale
	rightX, rightZ := math.Cos(c.yaw), -math.Sin(c.yaw)
	fwdX, fwdZ := -math.Sin(c.yaw), -math.Cos(c.yaw)
	c.target[0] += (-float64(dx)*rightX + float64(dy)*fwdX) * scale
	c.target[2] += (-float64(dx)*rightZ + float64(dy)*fwdZ) * scale
	c.generation++
}

func (c *map3dCameraState) zoom(wheelDelta int) {
	if wheelDelta == 0 {
		return
	}
	factor := math.Pow(map3dZoomBase, float64(wheelDelta)/map3dWheelNotch)
	c.distance = clampFloat64(c.distance*factor, map3dMinDistance, map3dMaxDistance)
	c.generation++
}

// zoomScroll applies a MyGo ScrollEvent vertical delta (negative = wheel up = zoom in).
func (c *map3dCameraState) zoomScroll(dy float32) {
	if dy == 0 {
		return
	}
	factor := math.Pow(map3dZoomBase, float64(-dy)/map3dScrollNotchDIP)
	c.distance = clampFloat64(c.distance*factor, map3dMinDistance, map3dMaxDistance)
	c.generation++
}

func (c *map3dCameraState) bump() {
	c.generation++
}

func (c *map3dCameraState) buildCamera(widthPx, heightPx uint32) map3d.Camera {
	return c.buildCameraInteractive(widthPx, heightPx, false)
}

func (c *map3dCameraState) buildCameraInteractive(widthPx, heightPx uint32, suppressSSAO bool) map3d.Camera {
	eye := c.eyePosition()
	target := vec3{c.target[0], c.target[1], c.target[2]}
	forward := normalize3(sub3(target, eye))
	right := normalize3(cross3(forward, vec3{0, 1, 0}))
	if right == (vec3{}) {
		right = vec3{1, 0, 0}
	}
	up := cross3(right, forward)
	back := vec3{-forward.x, -forward.y, -forward.z}

	effects := c.effectsMask()
	if suppressSSAO {
		effects &^= map3d.EffectSSAO
	}
	return map3d.Camera{
		Generation: c.generation,
		EyeWorld:   [3]float64{eye.x, eye.y, eye.z},
		Rotation: [12]float32{
			float32(right.x), float32(up.x), float32(back.x), 0,
			float32(right.y), float32(up.y), float32(back.y), 0,
			float32(right.z), float32(up.z), float32(back.z), 0,
		},
		Projection:   map3dProjectionMatrix(widthPx, heightPx, c.distance),
		VisibleRoles: map3dVisibleRoles(c.hideRoofs),
		VisibleFloor: c.visibleFloor(),
		Effects:      effects,
	}
}

func (c *map3dCameraState) eyePosition() vec3 {
	cosP := math.Cos(c.pitch)
	return vec3{
		x: c.target[0] + c.distance*cosP*math.Sin(c.yaw),
		y: c.target[1] + c.distance*math.Sin(c.pitch),
		z: c.target[2] + c.distance*cosP*math.Cos(c.yaw),
	}
}

func map3dProjectionMatrix(widthPx, heightPx uint32, distance float64) [16]float32 {
	aspect := 1.0
	if widthPx > 0 && heightPx > 0 {
		aspect = float64(widthPx) / float64(heightPx)
	}
	fovY := map3dFOVYDeg * math.Pi / 180.0
	f := 1.0 / math.Tan(fovY/2.0)
	near := max(map3dMinNear, distance*map3dNearScale)
	far := max(map3dMinFar, distance*map3dFarScale)
	denom := near - far
	return [16]float32{
		float32(f / aspect), 0, 0, 0,
		0, float32(f), 0, 0,
		0, 0, float32(far / denom), -1,
		0, 0, float32((near * far) / denom), 0,
	}
}

func map3dVisibleRoles(hideRoofs bool) uint16 {
	roles := map3d.RoleSolids | map3d.RoleWater
	if hideRoofs {
		return roles &^ (1 << map3dRoofRoleBit)
	}
	return roles
}

func map3dLOSRoles(hideRoofs bool) uint16 {
	return map3dVisibleRoles(hideRoofs) & map3d.RoleSolids
}

func map3dFloorValue(label string) int16 {
	if floor, ok := map3dFloorByLabel[label]; ok {
		return floor
	}
	return map3d.FloorAny
}

func (c *map3dCameraState) effectsMask() uint32 {
	mask := (c.theme << map3d.ThemeShift) & map3d.ThemeMask
	if c.creases {
		mask |= map3d.EffectCrease
	}
	if c.ssao {
		mask |= map3d.EffectSSAO
	}
	if c.basemap {
		mask |= map3d.EffectBasemap
	}
	return mask
}

func sub3(a, b vec3) vec3 {
	return vec3{a.x - b.x, a.y - b.y, a.z - b.z}
}

func cross3(a, b vec3) vec3 {
	return vec3{
		x: a.y*b.z - a.z*b.y,
		y: a.z*b.x - a.x*b.z,
		z: a.x*b.y - a.y*b.x,
	}
}

func normalize3(v vec3) vec3 {
	length := math.Sqrt(v.x*v.x + v.y*v.y + v.z*v.z)
	if length == 0 {
		return vec3{}
	}
	return vec3{v.x / length, v.y / length, v.z / length}
}

func clampFloat64(v, lo, hi float64) float64 {
	return min(max(v, lo), hi)
}
