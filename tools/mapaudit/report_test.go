package main

import (
	"bytes"
	"encoding/json"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

func observation(x float32, player string, offset float32) measurement {
	return measurement{sample: sample{kind: kindPosition, player: player, point: [3]float32{x, 2, 1}}, offset: offset, hit: map3d.Job{State: 1, HitFloor: map3d.FloorUnlevelled}}
}

func TestAuditRanksRepeatedLocationsAndOmitsIdentities(t *testing.T) {
	rows := []measurement{
		observation(10, "alpha", 3), observation(11, "alpha", 3),
		observation(24, "alpha", 4), observation(26, "bravo", 5),
		observation(42, "charlie", 0.9),
	}
	rows[2].at = time.Second
	report := summarize(rows, 1, nil)
	if len(report.Areas) != 2 || report.Areas[0].Players != 2 || report.Areas[1].Players != 1 {
		t.Fatalf("unexpected ranking: %+v", report.Areas)
	}
	if report.Areas[0].Points[0].AtMS != 1000 || report.Flagged != 4 {
		t.Fatalf("wrong time or count: %+v", report)
	}
	data, err := json.Marshal(report)
	if err != nil || bytes.Contains(data, []byte("alpha")) || bytes.Contains(data, []byte("bravo")) {
		t.Fatal(err, string(data))
	}
}

func TestCalibrationSeparatesMissingCoverageAndDoorOrigins(t *testing.T) {
	var rows []measurement
	for range 30 {
		rows = append(rows, observation(11, "a", 0.8))
	}
	rows = append(rows, observation(22, "b", 5))
	door := observation(22, "", 0.01)
	door.kind = kindDoor
	missing := measurement{sample: sample{kind: kindPosition}, status: missingTile}
	unsupported := measurement{sample: sample{kind: kindPosition}, status: noSupport}
	report := summarize(append(rows, door, missing, unsupported), 0.2, nil)
	if report.Reference != 0.8 || report.Flagged != 2 || report.Uncovered != 1 || report.Counts[kindDoor] != 1 {
		t.Fatalf("bad counts or reference: %+v", report)
	}
	if len(report.Areas) != 2 || len(report.Gaps) != 1 {
		t.Fatal(report)
	}
}

func TestUnusualDatumDoesNotHideSystematicErrors(t *testing.T) {
	rows := make([]measurement, 40)
	for i := range rows {
		rows[i] = observation(100, "x", 3.2)
	}
	report := summarize(rows, 1, nil)
	if report.Flagged != len(rows) || report.Observed == nil || *report.Observed != 3.2 {
		t.Fatal(report)
	}
}

func TestFixedReferenceExposesUniformShift(t *testing.T) {
	rows := make([]measurement, minGroundSamples)
	for i := range rows {
		rows[i] = observation(100, "x", 0.6)
	}
	if r := summarize(rows, 0.2, nil); r.Flagged != 0 {
		t.Fatal(r)
	}
	var o options
	if err := o.setReference("0.90"); err != nil {
		t.Fatal(err)
	}
	r := summarize(rows, 0.2, o.reference)
	if !r.Fixed || r.Calibrated || r.Reference != 0.9 || r.Observed == nil || *r.Observed != 0.6 || r.Flagged != len(rows) {
		t.Fatal(r)
	}
}

func TestReferenceRejectsInvalidMetres(t *testing.T) {
	var o options
	for _, v := range []string{"-1", "+Inf", "NaN", "1e40", ""} {
		if o.setReference(v) == nil {
			t.Errorf("accepted %q", v)
		}
	}
	if err := o.setReference("0"); err != nil || o.reference == nil || *o.reference != 0 {
		t.Fatalf("zero reference: %v, %v", o.reference, err)
	}
}
