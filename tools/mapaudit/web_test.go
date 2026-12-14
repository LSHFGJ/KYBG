package main

import (
	"bytes"
	"strings"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/map3d"
)

func TestWebReportOmitsPrivateFieldsAndCoverageGaps(t *testing.T) {
	rows := []measurement{
		observation(11, "account.secret", 3),
		{sample: sample{kind: kindPosition, point: [3]float32{2000, 0, 2}}, status: outside},
	}
	r := summarize(rows, 1, nil)
	r.Map = "</script><script>alert(1)</script>"
	area, _ := map3d.LookupMap("haven")
	var out bytes.Buffer
	if err := writeHTML(&out, webData(r, area, rows)); err != nil {
		t.Fatal(err)
	}
	page := out.String()
	for _, bad := range []string{"account.secret", r.Map, "{{.}}"} {
		if strings.Contains(page, bad) {
			t.Fatalf("unsafe template data %q", bad)
		}
	}
	for _, want := range []string{`"bounds_m":[-55,-55,1075,1075]`, `"coverage_xz_m":[[11,1]]`, `"coverage":"outside_extent"`} {
		if !strings.Contains(page, want) {
			t.Fatalf("missing %q", want)
		}
	}
}
