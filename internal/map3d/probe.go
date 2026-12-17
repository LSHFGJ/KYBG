package map3d

const (
	// The v1 ABI always applies this lift in map3d_core::Segment::eyes.
	nativeEyeLift = 1.4
	floorDepth    = 8
	ceilingHeight = 25
)

// SegmentJob tests the specified world-space segment, including its actual
// elevation. Raw v1 Job coordinates instead describe points below the ray.
func SegmentJob(start, finish [3]float32) Job {
	start[1] -= nativeEyeLift
	finish[1] -= nativeEyeLift
	return Job{Start: start, Finish: finish, Roles: RoleSolids, Floor: FloorAny}
}

// FloorProbes starts both probes at the observed player position. Raising
// the origin can put the downward probe on the storey above the player.
func FloorProbes(point [3]float32) []WorldJob {
	down, up := point, point
	down[1] -= floorDepth
	up[1] += ceilingHeight
	return []WorldJob{{Ray: SegmentJob(point, down)}, {Ray: SegmentJob(point, up)}}
}
