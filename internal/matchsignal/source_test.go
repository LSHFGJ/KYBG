package matchsignal

import (
	"encoding/binary"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"testing"
	"time"
)

func writeReplay(t *testing.T, root, key, body string) {
	t.Helper()
	dir := filepath.Join(root, key)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	data := make([]byte, 8)
	binary.LittleEndian.PutUint32(data, uint32(len(body)+1))
	data = append(data, []byte(body)...)
	data = append(data, 0, 0, 0)
	path := filepath.Join(dir, "PUBG.replayinfo")
	if err := os.WriteFile(path, data, 0o600); err != nil {
		t.Fatal(err)
	}
}

func expectEvents(t *testing.T, source *Source, want ...Event) {
	t.Helper()
	got, err := source.Poll()
	if err != nil {
		t.Fatal(err)
	}
	if len(got) == 0 && len(want) == 0 {
		return
	}
	if !reflect.DeepEqual(want, got) {
		t.Fatalf("want %#v, got %#v", want, got)
	}
}

func TestSuccessiveMatches(t *testing.T) {
	root := t.TempDir()
	writeReplay(t, root, "old", `{"LengthInMS":100,"bIsLive":false}`)
	source := New(root)
	expectEvents(t, source)
	for i := 1; i <= 2; i++ {
		key := fmt.Sprintf("match-%d", i)
		if err := os.Mkdir(filepath.Join(root, key), 0o700); err != nil {
			t.Fatal(err)
		}
		expectEvents(t, source, Event{Kind: Started, Key: key})
		writeReplay(t, root, key, `{"LengthInMS":0,"bIsLive":true,"FriendlyName":"{\"Mode\":\"squad\",\"MapName\":\"Erangel\"}"}`)
		expectEvents(t, source)
		expectEvents(t, source)
		writeReplay(t, root, key, `{"LengthInMS":123456,"bIsLive":false,"Metadata":{"Mode":"squad","MapName":"Erangel"}}`)
		expectEvents(t, source, Event{Kind: Ended, Key: key, Mode: "squad", Map: "Erangel"})
		expectEvents(t, source)
	}
}

func TestBaselineAttachAndIncomplete(t *testing.T) {
	root := t.TempDir()
	writeReplay(t, root, "active", `{"bIsLive":true}`)
	writeReplay(t, root, "stale", `{"bIsLive":false,"LengthInMS":99}`)
	writeReplay(t, root, "partial", `{"bIsLive":`)
	source := New(root)
	expectEvents(t, source, Event{Kind: Started, Key: "active"})
	writeReplay(t, root, "partial", `{"bIsLive":false,"LengthInMS":50}`)
	expectEvents(t, source)
	writeReplay(t, root, "active", `{"bIsLive":false,"LengthInMS":500}`)
	expectEvents(t, source, Event{Kind: Ended, Key: "active"})
}

func TestNewFolderRequiresFinalization(t *testing.T) {
	root := t.TempDir()
	source := New(root)
	expectEvents(t, source)
	writeReplay(t, root, "new", `{"bIsLive":false,"LengthInMS":0}`)
	expectEvents(t, source, Event{Kind: Started, Key: "new"})
	writeReplay(t, root, "new", `{"bIsLive":false,"LengthInMS":50}`)
	expectEvents(t, source, Event{Kind: Ended, Key: "new"})
	expectEvents(t, source)
}

func TestMissingRootAndRetryPartial(t *testing.T) {
	root := filepath.Join(t.TempDir(), "missing")
	source := New(root)
	expectEvents(t, source)
	writeReplay(t, root, "match", `{"bIsLive":`)
	expectEvents(t, source, Event{Kind: Started, Key: "match"})
	writeReplay(t, root, "match", `{"bIsLive":true}`)
	expectEvents(t, source)
}

func TestRelativeRootFails(t *testing.T) {
	if _, err := New("relative").Poll(); err == nil {
		t.Fatal("expected an error")
	}
}

func TestUnchangedFileCanBeRetriedAfterInvalidRead(t *testing.T) {
	root := t.TempDir()
	source := New(root)
	expectEvents(t, source)
	writeReplay(t, root, "match", `{"bIsLive":`)
	path := filepath.Join(root, "match", "PUBG.replayinfo")
	stamp := time.Unix(100, 0)
	if err := os.Chtimes(path, stamp, stamp); err != nil {
		t.Fatal(err)
	}
	expectEvents(t, source, Event{Kind: Started, Key: "match"})
	writeReplay(t, root, "match", `{"bIsLive":true}`)
	expectEvents(t, source)
}

func TestTwoMatchesWithoutLiveMetadata(t *testing.T) {
	root := t.TempDir()
	writeReplay(t, root, "stale", `{"bIsLive":false,"LengthInMS":100}`)
	source := New(root)
	expectEvents(t, source)
	for i := 1; i <= 2; i++ {
		key := fmt.Sprintf("round-%d", i)
		if err := os.Mkdir(filepath.Join(root, key), 0o700); err != nil {
			t.Fatal(err)
		}
		expectEvents(t, source, Event{Kind: Started, Key: key})
		writeReplay(t, root, key, `{"bIsLive":false,"LengthInMS":300,"FriendlyName":"{\"Mode\":\"squad\",\"MapName\":\"Erangel\"}"}`)
		expectEvents(t, source, Event{Kind: Ended, Key: key, Mode: "squad", Map: "Erangel"})
		expectEvents(t, source)
	}
}

func TestIncompleteMetadataCannotEndMatch(t *testing.T) {
	root := t.TempDir()
	source := New(root)
	expectEvents(t, source)
	writeReplay(t, root, "match", `{"bIsLive":false,"bIncomplete":true,"LengthInMS":500}`)
	expectEvents(t, source, Event{Kind: Started, Key: "match"})
	expectEvents(t, source)
	writeReplay(t, root, "match", `{"bIsLive":false,"bIncomplete":"unknown","LengthInMS":500}`)
	expectEvents(t, source)
	writeReplay(t, root, "match", `{"bIsLive":false,"bIncomplete":false,"LengthInMS":500}`)
	expectEvents(t, source, Event{Kind: Ended, Key: "match"})
}

func TestLengthPrefixedMetadataWaitsForDeclaredBytes(t *testing.T) {
	root := t.TempDir()
	source := New(root)
	expectEvents(t, source)
	dir := filepath.Join(root, "match")
	if err := os.Mkdir(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	expectEvents(t, source, Event{Kind: Started, Key: "match"})
	body := []byte(`{"bIsLive":false,"bIncomplete":false,"LengthInMS":500}`)
	data := make([]byte, 4)
	binary.LittleEndian.PutUint32(data, uint32(len(body)+1))
	data = append(data, body...)
	path := filepath.Join(dir, "PUBG.replayinfo")
	if err := os.WriteFile(path, data, 0o600); err != nil {
		t.Fatal(err)
	}
	expectEvents(t, source)
	data = append(data, 0)
	if err := os.WriteFile(path, data, 0o600); err != nil {
		t.Fatal(err)
	}
	expectEvents(t, source, Event{Kind: Ended, Key: "match"})
}

func TestOuterMetadataControlsLifecycleAndLabels(t *testing.T) {
	root := t.TempDir()
	source := New(root)
	expectEvents(t, source)
	writeReplay(t, root, "match", `{"bIsLive":false,"bIncomplete":true,"LengthInMS":100,"Mode":"outer","MapName":"outer-map","Metadata":{"bIsLive":true,"bIncomplete":false,"Mode":"nested","MapName":"nested-map"},"FriendlyName":"{\"Mode\":\"friendly\",\"MapName\":\"friendly-map\"}"}`)
	expectEvents(t, source, Event{Kind: Started, Key: "match"})
	expectEvents(t, source)
	writeReplay(t, root, "match", `{"bIsLive":false,"bIncomplete":false,"LengthInMS":100,"Mode":"outer","MapName":"outer-map","Metadata":{"Mode":"nested","MapName":"nested-map"},"FriendlyName":"{\"Mode\":\"friendly\",\"MapName\":\"friendly-map\"}"}`)
	expectEvents(t, source, Event{Kind: Ended, Key: "match", Mode: "outer", Map: "outer-map"})
}

func TestRemovedDirectoriesReleaseState(t *testing.T) {
	root := t.TempDir()
	source := New(root)
	expectEvents(t, source)
	writeReplay(t, root, "match", `{"bIsLive":false,"LengthInMS":100}`)
	expectEvents(t, source, Event{Kind: Started, Key: "match"})
	expectEvents(t, source, Event{Kind: Ended, Key: "match"})
	if err := os.RemoveAll(filepath.Join(root, "match")); err != nil {
		t.Fatal(err)
	}
	expectEvents(t, source)
	if len(source.entries) != 0 {
		t.Fatal("removed directory remains in state")
	}
	writeReplay(t, root, "match", `{"bIsLive":false,"LengthInMS":100}`)
	expectEvents(t, source, Event{Kind: Started, Key: "match"})
	expectEvents(t, source, Event{Kind: Ended, Key: "match"})
}

func TestDisappearingRootResetsBaseline(t *testing.T) {
	root := filepath.Join(t.TempDir(), "demos")
	writeReplay(t, root, "old", `{"bIsLive":false,"LengthInMS":100}`)
	source := New(root)
	expectEvents(t, source)
	if err := os.RemoveAll(root); err != nil {
		t.Fatal(err)
	}
	expectEvents(t, source)
	expectEvents(t, source)
	writeReplay(t, root, "old", `{"bIsLive":false,"LengthInMS":100}`)
	expectEvents(t, source)
}
