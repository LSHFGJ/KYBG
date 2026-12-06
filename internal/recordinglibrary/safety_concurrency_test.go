package recordinglibrary_test

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

const helperModeEnv = "KYBG_RL_TEST_HELPER"

func TestPinUnknownAndUnpin(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 10})
	unknown := filepath.Join(root, "matches", "foreign.mp4")
	if err := os.WriteFile(unknown, []byte("foreign"), 0o600); err != nil {
		t.Fatalf("write foreign file failed: %v", err)
	}
	if _, err := lib.Pin(unknown); !errors.Is(err, recordinglibrary.ErrNotOwned) {
		t.Fatalf("expected ErrNotOwned for foreign file, got %v", err)
	}
	ts := time.Date(2026, 12, 6, 11, 0, 0, 0, time.UTC)
	clip := publishBytes(t, lib, recordinglibrary.Info{Start: ts, Match: true}, []byte("0123456789abcdef"))
	if _, err := lib.Pin(clip); err != nil {
		t.Fatalf("Pin failed: %v", err)
	}
	if _, err := lib.Unpin(clip); err != nil {
		t.Fatalf("Unpin failed: %v", err)
	}
	if err := lib.Maintain(); err != nil {
		t.Fatalf("Maintain after Unpin failed: %v", err)
	}
	assertMissing(t, clip)
	assertExists(t, unknown)
}

func TestHardlinkStageProtection(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 5})
	outside := filepath.Join(t.TempDir(), "secret.txt")
	if err := os.WriteFile(outside, []byte("do-not-touch"), 0o600); err != nil {
		t.Fatalf("write outside file failed: %v", err)
	}
	stage, err := lib.Allocate(time.Now().UTC())
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	if err := os.Link(outside, stage); err != nil {
		t.Fatalf("hardlink failed: %v", err)
	}
	if _, err := lib.Publish(stage, recordinglibrary.Info{Match: true}); !errors.Is(err, recordinglibrary.ErrUnsafePath) {
		t.Fatalf("expected ErrUnsafePath publishing hardlinked stage, got %v", err)
	}
	_ = os.Remove(stage)
}

func TestActiveLeaseNotRecoveredUntilCrash(t *testing.T) {
	root := t.TempDir()
	lib1 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	ts := time.Date(2026, 12, 6, 13, 0, 0, 0, time.UTC)
	stage, err := lib1.Allocate(ts)
	if err != nil {
		t.Fatalf("Allocate failed: %v", err)
	}
	if err := os.WriteFile(stage, []byte("active-stage-bytes"), 0o600); err != nil {
		t.Fatalf("write stage failed: %v", err)
	}
	lib2 := openTestLibrary(t, recordinglibrary.Options{Root: root})
	if err := lib2.Maintain(); err != nil {
		t.Fatalf("Maintain failed: %v", err)
	}
	assertExists(t, stage)
	out, err := lib1.Publish(stage, recordinglibrary.Info{Start: ts, Match: true, Map: "Sanhok"})
	if err != nil {
		t.Fatalf("Publish after concurrent Maintain failed: %v", err)
	}
	assertFileContent(t, out, "active-stage-bytes")
}

func TestCrashRecoveryViaSubprocess(t *testing.T) {
	root := t.TempDir()
	runHelper(t, "crash-stage", root, "0")
	runHelper(t, "crash-empty", root, "1")

	lib := openTestLibrary(t, recordinglibrary.Options{Root: root})
	recent, err := lib.Recent()
	if err != nil {
		t.Fatalf("Recent failed: %v", err)
	}
	if len(recent) != 1 {
		t.Fatalf("expected 1 recovered session (and 0-byte dropped), got %v", recent)
	}
	if !strings.Contains(recent[0], string(filepath.Separator)+"sessions"+string(filepath.Separator)) {
		t.Fatalf("expected recovered clip in sessions/, got %s", recent[0])
	}
	assertFileContent(t, recent[0], "recovered-mp4-data")
}

func TestConcurrentProcessesPublishAndMaintain(t *testing.T) {
	root := t.TempDir()
	lib := openTestLibrary(t, recordinglibrary.Options{Root: root, MaxBytes: 1024 * 1024})
	const workers = 6
	var wg sync.WaitGroup
	errs := make(chan error, workers)
	for i := range workers {
		wg.Add(1)
		go func(idx int) {
			defer wg.Done()
			errs <- runHelperErr("concurrent-worker", root, fmt.Sprintf("%d", idx))
		}(i)
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		if err != nil {
			t.Fatalf("concurrent worker failed: %v", err)
		}
	}
	recent, err := lib.Recent()
	if err != nil {
		t.Fatalf("Recent failed: %v", err)
	}
	if len(recent) != workers*2 {
		t.Fatalf("expected %d unique clips, got %d (%v)", workers*2, len(recent), recent)
	}
}

func TestHelperProcess(t *testing.T) {
	mode := os.Getenv(helperModeEnv)
	if mode == "" {
		return
	}
	args := flagArgsAfterMarker(os.Args)
	if len(args) < 2 {
		os.Exit(2)
	}
	switch mode {
	case "crash-stage":
		helperCrashStage(args[0], []byte("recovered-mp4-data"))
	case "crash-empty":
		helperCrashStage(args[0], nil)
	case "concurrent-worker":
		helperConcurrentWorker(args[0], args[1])
	default:
		os.Exit(3)
	}
	os.Exit(0)
}

func flagArgsAfterMarker(args []string) []string {
	for i, arg := range args {
		if arg == "--" && i+1 < len(args) {
			return args[i+1:]
		}
	}
	return nil
}

func helperCrashStage(root string, payload []byte) {
	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: root})
	if err != nil {
		os.Exit(10)
	}
	stage, err := lib.Allocate(time.Date(2026, 12, 6, 14, 0, 0, 0, time.UTC))
	if err != nil {
		os.Exit(11)
	}
	if err := os.WriteFile(stage, payload, 0o600); err != nil {
		os.Exit(12)
	}
	// Exit abruptly without Publish or Close to simulate process crash.
}

func helperConcurrentWorker(root, id string) {
	lib, err := recordinglibrary.Open(recordinglibrary.Options{Root: root, MaxBytes: 1024 * 1024})
	if err != nil {
		os.Exit(20)
	}
	defer func() { _ = lib.Close() }()
	ts := time.Date(2026, 12, 6, 15, 0, 0, 0, time.UTC)
	for n := range 2 {
		stage, err := lib.Allocate(ts)
		if err != nil {
			os.Exit(21)
		}
		if err := os.WriteFile(stage, fmt.Appendf(nil, "worker-%s-%d", id, n), 0o600); err != nil {
			os.Exit(22)
		}
		if _, err := lib.Publish(stage, recordinglibrary.Info{Start: ts, Match: n == 0, Mode: "Squad", Map: "Erangel"}); err != nil {
			os.Exit(23)
		}
	}
	if err := lib.Maintain(); err != nil {
		os.Exit(24)
	}
}

func runHelper(t *testing.T, mode, root, extra string) {
	t.Helper()
	if err := runHelperErr(mode, root, extra); err != nil {
		t.Fatalf("helper %s failed: %v", mode, err)
	}
}

func runHelperErr(mode, root, extra string) error {
	exe, err := os.Executable()
	if err != nil {
		exe = os.Args[0]
	}
	cmd := exec.Command(exe, "-test.run=^TestHelperProcess$", "--", root, extra)
	cmd.Env = append(os.Environ(), helperModeEnv+"="+mode)
	out, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("%w: %s", err, string(out))
	}
	return nil
}
