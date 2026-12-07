package reviewplayer

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestValidateInput(t *testing.T) {
	dir := t.TempDir()
	video := filepath.Join(dir, "private-name.MP4")
	if err := os.WriteFile(video, []byte("fixture"), 0600); err != nil {
		t.Fatal(err)
	}
	cases := []struct {
		name, path string
		offset     time.Duration
		wantError  bool
	}{
		{"regular MP4", video, time.Second, false},
		{"negative offset", video, -1, true},
		{"directory", dir, 0, true},
		{"missing", filepath.Join(dir, "missing.mp4"), 0, true},
		{"wrong extension", filepath.Join(dir, "other.txt"), 0, true},
		{"embedded NUL", "x\x00.mp4", 0, true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			path, err := validateInput(tc.path, tc.offset)
			if (err != nil) != tc.wantError {
				t.Fatalf("error = %v, want error %v", err, tc.wantError)
			}
			if err != nil && strings.Contains(err.Error(), "private-name") {
				t.Fatal("error exposed the file name")
			}
			if err == nil && path != video {
				t.Fatalf("path = %q, want %q", path, video)
			}
		})
	}
}
