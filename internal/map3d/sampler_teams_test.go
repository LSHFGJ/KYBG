package map3d

import (
	"github.com/LSHFGJ/KYBG/internal/pubgtelemetry"
	"testing"
)

func TestTrackPointsForTeams(t *testing.T) {
	r := replay(periodic(0, 1, 1))
	r.Tracks["mate"] = []pubgtelemetry.Position{periodic(0, 2, 2)}
	r.Tracks["enemy"] = []pubgtelemetry.Position{periodic(0, 3, 3)}
	r.Tracks["unknown"] = []pubgtelemetry.Position{periodic(0, 4, 4)}
	r.Teams = map[string]int{"p": 5, "mate": 5, "enemy": 7}
	s := NewSampler(r)
	r.Teams["mate"] = 9
	for _, tc := range []struct {
		self string
		want []uint32
	}{{"p", []uint32{0, TrackTeamMate, TrackTeamSelf, 0}}, {"unknown", []uint32{0, 0, 0, TrackTeamSelf}}, {"", []uint32{0, 0, 0, 0}}} {
		got := s.TrackPointsFor(tc.self)
		for i, p := range got {
			if p.Flags&(3<<3) != tc.want[i] {
				t.Errorf("%q: %+v", tc.self, got)
			}
		}
	}
}
