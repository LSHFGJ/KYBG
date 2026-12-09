package matchsignal

import (
	"context"
	"encoding/binary"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
	"time"
)

func writeReplayWithTime(t *testing.T, root, dirName, body string, prefixed bool, modTime time.Time) {
	t.Helper()
	dir := filepath.Join(root, dirName)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	var data []byte
	if prefixed {
		data = make([]byte, 4)
		binary.LittleEndian.PutUint32(data, uint32(len(body)+1))
		data = append(data, []byte(body)...)
		data = append(data, 0, 0, 0)
	} else {
		data = []byte(body)
	}
	path := filepath.Join(dir, "PUBG.replayinfo")
	if err := os.WriteFile(path, data, 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.Chtimes(path, modTime, modTime); err != nil {
		t.Fatal(err)
	}
}

func TestScanReplayOwnersOrderingAndTieBreak(t *testing.T) {
	root := t.TempDir()
	baseTime := time.Unix(1700000000, 0)

	dirA := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
	dirB := "match.bro.official.pc-2018-01.steam.solo.tpp.2026.12.08.11.bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb__USER__opaque1"
	dirC := "match.bro.official.pc-2018-01.steam.duo.fpp.2026.12.08.12.cccccccc-cccc-4ccc-8ccc-cccccccccccc"

	// dirA and dirC share the same modTime; dirA should come before dirC by MatchID tie-break.
	// dirB is newer than both.
	writeReplayWithTime(t, root, dirC, `{"bIsLive":false,"LengthInMS":120000,"RecordUserNickName":"  Charlie  "}`, false, baseTime)
	writeReplayWithTime(t, root, dirA, `{"bIsLive":false,"bIncomplete":false,"LengthInMS":150000,"RecordUserNickName":"Alice"}`, true, baseTime)
	writeReplayWithTime(t, root, dirB, `{"bIsLive":false,"LengthInMS":180000,"RecordUserNickName":"Bob"}`, true, baseTime.Add(10*time.Second))

	got := ScanReplayOwners(context.Background(), root)
	want := []ReplayOwner{
		{MatchID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", Player: "Bob"},
		{MatchID: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", Player: "Alice"},
		{MatchID: "cccccccc-cccc-4ccc-8ccc-cccccccccccc", Player: "Charlie"},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %#v, want %#v", got, want)
	}
}

func TestScanReplayOwnersSkipsInvalidLiveAndBadNames(t *testing.T) {
	root := t.TempDir()
	now := time.Unix(1700000100, 0)

	validDir := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.11111111-1111-4111-8111-111111111111"
	writeReplayWithTime(t, root, validDir, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"ValidPlayer"}`, true, now)
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.22222222-2222-4222-8222-222222222222",
		`{"bIsLive":true,"LengthInMS":5000,"RecordUserNickName":"LivePlayer"}`, true, now.Add(time.Second))
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.33333333-3333-4333-8333-333333333333",
		`{"bIsLive":false,"bIncomplete":true,"LengthInMS":5000,"RecordUserNickName":"IncompletePlayer"}`, true, now.Add(2*time.Second))
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.44444444-4444-4444-8444-444444444444",
		`{"bIsLive":false,"LengthInMS":0,"RecordUserNickName":"ZeroLenPlayer"}`, true, now.Add(3*time.Second))
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.88888888-8888-4888-8888-888888888888__USER__InferredName",
		`{"bIsLive":false,"LengthInMS":5000,"FriendlyName":"InferredName"}`, true, now.Add(7*time.Second))
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.99999999-9999-4999-8999-999999999999",
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Bad\u0000Name"}`, true, now.Add(8*time.Second))
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"`+strings.Repeat("a", maxOwnerNameRunes+1)+`"}`, true, now.Add(9*time.Second))

	got := ScanReplayOwners(context.Background(), root)
	want := []ReplayOwner{{MatchID: "11111111-1111-4111-8111-111111111111", Player: "ValidPlayer"}}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %#v, want %#v", got, want)
	}
}

func TestScanReplayOwnersSkipsClipsServerSymlinksAndUnrelated(t *testing.T) {
	root := t.TempDir()
	now := time.Unix(1700000150, 0)

	validDir := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.11111111-1111-4111-8111-111111111111"
	writeReplayWithTime(t, root, validDir, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"ValidPlayer"}`, true, now)
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.55555555-5555-4555-8555-555555555555",
		`{"bIsLive":false,"bIsClip":true,"LengthInMS":5000,"RecordUserNickName":"ClipPlayer"}`, true, now.Add(time.Second))
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.66666666-6666-4666-8666-666666666666",
		`{"bIsLive":false,"bIsServerRecording":true,"LengthInMS":5000,"RecordUserNickName":"ServerPlayer"}`, true, now.Add(2*time.Second))
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.77777777-7777-4777-8777-777777777777",
		`{"bIsLive":false,"bIsServerReplay":true,"LengthInMS":5000,"RecordUserNickName":"ServerPlayer2"}`, true, now.Add(3*time.Second))
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.xbox.squad.fpp.2026.12.08.10.bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"XboxPlayer"}`, true, now.Add(4*time.Second))
	writeReplayWithTime(t, root, filepath.Join("nested", validDir),
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"NestedPlayer"}`, true, now.Add(5*time.Second))
	if err := os.WriteFile(filepath.Join(root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.cccccccc-cccc-4ccc-8ccc-cccccccccccc"), []byte("file"), 0o600); err != nil {
		t.Fatal(err)
	}
	symDir := filepath.Join(root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.dddddddd-dddd-4ddd-8ddd-dddddddddddd")
	if err := os.MkdirAll(symDir, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(filepath.Join(root, validDir, "PUBG.replayinfo"), filepath.Join(symDir, "PUBG.replayinfo")); err != nil {
		t.Skip("symlink creation not supported")
	}

	got := ScanReplayOwners(context.Background(), root)
	want := []ReplayOwner{{MatchID: "11111111-1111-4111-8111-111111111111", Player: "ValidPlayer"}}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %#v, want %#v", got, want)
	}
}

func TestScanReplayOwnersDedupeAndConflictSuppression(t *testing.T) {
	root := t.TempDir()
	now := time.Unix(1700000200, 0)

	// Same match ID, same owner differing only by case -> dedupe, keep newest casing.
	sameMatchOlder := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.11111111-1111-4111-8111-111111111111"
	sameMatchNewer := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.11111111-1111-4111-8111-111111111111__USER__u1"
	writeReplayWithTime(t, root, sameMatchOlder, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"alice"}`, true, now)
	writeReplayWithTime(t, root, sameMatchNewer, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Alice"}`, true, now.Add(5*time.Second))

	// Same match ID, conflicting different owners -> suppress entire match ID.
	conflict1 := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.22222222-2222-4222-8222-222222222222"
	conflict2 := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.22222222-2222-4222-8222-222222222222__USER__u1"
	conflict3 := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.22222222-2222-4222-8222-222222222222__USER__u2"
	writeReplayWithTime(t, root, conflict1, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Bob"}`, true, now.Add(10*time.Second))
	writeReplayWithTime(t, root, conflict2, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Bob"}`, true, now.Add(11*time.Second))
	writeReplayWithTime(t, root, conflict3, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Carol"}`, true, now.Add(1*time.Second))

	// Match with one valid owner and one live sibling -> valid owner preserved.
	liveSiblingValid := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.33333333-3333-4333-8333-333333333333"
	liveSiblingOther := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.33333333-3333-4333-8333-333333333333__USER__u2"
	writeReplayWithTime(t, root, liveSiblingValid, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Dave"}`, true, now.Add(20*time.Second))
	writeReplayWithTime(t, root, liveSiblingOther, `{"bIsLive":true,"LengthInMS":5000,"RecordUserNickName":"Eve"}`, true, now.Add(21*time.Second))

	got := ScanReplayOwners(context.Background(), root)
	want := []ReplayOwner{
		{MatchID: "33333333-3333-4333-8333-333333333333", Player: "Dave"},
		{MatchID: "11111111-1111-4111-8111-111111111111", Player: "Alice"},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %#v, want %#v", got, want)
	}
}

func TestScanReplayOwnersRootValidationAndCancellation(t *testing.T) {
	if got := ScanReplayOwners(context.Background(), ""); got != nil {
		t.Fatalf("expected nil for empty root, got %#v", got)
	}
	if got := ScanReplayOwners(context.Background(), "relative/demos"); got != nil {
		t.Fatalf("expected nil for relative root, got %#v", got)
	}
	if got := ScanReplayOwners(context.Background(), filepath.Join(t.TempDir(), "missing")); got != nil {
		t.Fatalf("expected nil for missing root, got %#v", got)
	}

	root := t.TempDir()
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.11111111-1111-4111-8111-111111111111",
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Alice"}`, true, time.Unix(1700000300, 0))

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if got := ScanReplayOwners(ctx, root); got != nil {
		t.Fatalf("expected nil for cancelled context, got %#v", got)
	}
}

func TestScanReplayOwnersSteamHash(t *testing.T) {
	root := t.TempDir()
	now := time.Unix(1700000400, 0)
	h1 := "0123456789abcdef0123456789abcdef"
	h2 := "FEDCBA9876543210FEDCBA9876543210"

	// Valid match: RecordUserId matches __USER__ suffix case-insensitively -> canonical lowercase.
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.11111111-1111-4111-8111-111111111111__USER__"+strings.ToUpper(h1),
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Alice","RecordUserId":"`+h1+`"}`, true, now.Add(4*time.Second))
	// Suffix only, no RecordUserId -> empty hash.
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.22222222-2222-4222-8222-222222222222__USER__"+h1,
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Bob"}`, true, now.Add(3*time.Second))
	// Mismatched RecordUserId vs suffix -> empty hash.
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.33333333-3333-4333-8333-333333333333__USER__"+h1,
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Carol","RecordUserId":"`+h2+`"}`, true, now.Add(2*time.Second))
	// RecordUserId without __USER__ suffix -> empty hash.
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.44444444-4444-4444-8444-444444444444",
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Dave","RecordUserId":"`+h2+`"}`, true, now.Add(time.Second))
	// Non-hex 32-char RecordUserId matching suffix -> empty hash.
	nonHex := "zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz"
	writeReplayWithTime(t, root, "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.55555555-5555-4555-8555-555555555555__USER__"+nonHex,
		`{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Eve","RecordUserId":"`+nonHex+`"}`, true, now)

	got := ScanReplayOwners(context.Background(), root)
	want := []ReplayOwner{
		{MatchID: "11111111-1111-4111-8111-111111111111", Player: "Alice", SteamOwnerHash: h1},
		{MatchID: "22222222-2222-4222-8222-222222222222", Player: "Bob"},
		{MatchID: "33333333-3333-4333-8333-333333333333", Player: "Carol"},
		{MatchID: "44444444-4444-4444-8444-444444444444", Player: "Dave"},
		{MatchID: "55555555-5555-4555-8555-555555555555", Player: "Eve"},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %#v, want %#v", got, want)
	}
}

func TestScanReplayOwnersSteamHashConflict(t *testing.T) {
	root := t.TempDir()
	now := time.Unix(1700000500, 0)
	h1 := "0123456789abcdef0123456789abcdef"
	h2 := "abcdef0123456789abcdef0123456789"

	// Same MatchID, same Player, conflicting non-empty hashes; third entry repeats h1 -> hash stays suppressed.
	base1 := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.11111111-1111-4111-8111-111111111111"
	writeReplayWithTime(t, root, base1+"__USER__"+h1, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Alice","RecordUserId":"`+h1+`"}`, true, now.Add(3*time.Second))
	writeReplayWithTime(t, root, base1+"__USER__"+h2, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"alice","RecordUserId":"`+h2+`"}`, true, now.Add(2*time.Second))
	// Use a distinct replay key so this fixture works on case-insensitive filesystems.
	older := strings.Replace(base1, ".12.08.10.", ".12.08.09.", 1)
	writeReplayWithTime(t, root, older+"__USER__"+strings.ToUpper(h1), `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"ALICE","RecordUserId":"`+strings.ToUpper(h1)+`"}`, true, now.Add(time.Second))

	// Same MatchID, same Player, one empty hash + one valid hash -> valid hash preserved.
	base2 := "match.bro.official.pc-2018-01.steam.squad.fpp.2026.12.08.10.22222222-2222-4222-8222-222222222222"
	writeReplayWithTime(t, root, base2, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"Bob"}`, true, now.Add(10*time.Second))
	writeReplayWithTime(t, root, base2+"__USER__"+h2, `{"bIsLive":false,"LengthInMS":5000,"RecordUserNickName":"bob","RecordUserId":"`+strings.ToUpper(h2)+`"}`, true, now.Add(9*time.Second))

	got := ScanReplayOwners(context.Background(), root)
	want := []ReplayOwner{
		{MatchID: "22222222-2222-4222-8222-222222222222", Player: "Bob", SteamOwnerHash: h2},
		{MatchID: "11111111-1111-4111-8111-111111111111", Player: "Alice"},
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %#v, want %#v", got, want)
	}
}
