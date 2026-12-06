//go:build windows

package main

import "testing"

func TestValidateReplayDir(t *testing.T) {
	for _, tc := range []struct {
		path  string
		valid bool
	}{
		{"", false},
		{"   ", false},
		{`Demos`, false},
		{`C:Demos`, false},
		{t.TempDir(), true},
		{`\\server\share\Demos`, true},
	} {
		err := validateReplayDir(tc.path)
		if (err == nil) != tc.valid {
			t.Errorf("path %q: valid = %t, error = %v", tc.path, tc.valid, err)
		}
	}
}
