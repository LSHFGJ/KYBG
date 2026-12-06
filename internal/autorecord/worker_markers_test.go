package autorecord

import (
	"io"
	"strings"
	"testing"
)

func TestRecorderMarkersCanArriveInEitherOrder(t *testing.T) {
	const origin = 1_796_544_424_886_000_000
	const line = "KYBG_FRAME_ORIGIN_NS=1796544424886000000"
	for _, parts := range [][]string{
		{"Game audio was interrupted\r\n", "KYBG_FRAME_", "ORIGIN_NS=1796544424886000000"},
		{line, "\r\nGame audio was interrupted\n"},
		{strings.Repeat("x", 80), "\n" + line + "\n", "Game audio was interrupted"},
	} {
		var writer stderrMarkerWriter
		for _, part := range parts {
			_, _ = io.WriteString(&writer, part)
		}
		writer.finish()
		if got := writer.frameOriginUnixNano(); got != origin || !writer.matched() {
			t.Fatalf("wanted clock %d and audio interruption, got clock %d and warning %t", origin, got, writer.matched())
		}
	}
}

func TestRecorderClockMarkerRejectsMalformedOrConflictingValues(t *testing.T) {
	for _, input := range []string{
		"prefix KYBG_FRAME_ORIGIN_NS=123",
		"KYBG_FRAME_ORIGIN_NS=+123",
		"KYBG_FRAME_ORIGIN_NS=0123",
		"KYBG_FRAME_ORIGIN_NS=123 ",
		"KYBG_FRAME_ORIGIN_NS=0",
		"KYBG_FRAME_ORIGIN_NS=-1",
		"KYBG_FRAME_ORIGIN_NS=9223372036854775808",
		"KYBG_FRAME_ORIGIN_NS=123\nKYBG_FRAME_ORIGIN_NS=456\n",
	} {
		var writer stderrMarkerWriter
		_, _ = io.WriteString(&writer, input)
		writer.finish()
		if got := writer.frameOriginUnixNano(); got != 0 {
			t.Fatalf("wanted no clock for %q, got %d", input, got)
		}
	}
}
