//go:build windows

package desktop

import (
	"slices"
	"testing"

	"github.com/LSHFGJ/KYBG/internal/matchsignal"
	"github.com/LSHFGJ/KYBG/internal/recordinglibrary"
)

func recordingIDs(recordings []recordinglibrary.Recording) []string {
	ids := make([]string, len(recordings))
	for i, rec := range recordings {
		ids[i] = rec.ID
	}
	return ids
}

func TestAllReviewRecordingsRestoresUnassignedHistory(t *testing.T) {
	const match = "11111111-1111-1111-1111-111111111111"
	catalog := []recordinglibrary.Recording{
		{ID: "owned", MatchID: match},
		{ID: "legacy"},
	}
	accounts := reviewAccounts{
		active: "Alice",
		owners: []matchsignal.ReplayOwner{{MatchID: match, Player: "Alice"}},
	}
	if got := recordingIDs(accounts.history(catalog)); !slices.Equal(got, []string{"owned"}) {
		t.Fatalf("expected only the account's recording, got %v", got)
	}
	accounts.showAll = true
	if got := accounts.history(catalog); !slices.Equal(got, catalog) {
		t.Fatalf("expected all managed recordings, got %v", recordingIDs(got))
	}
}

func TestRecordingsForReviewPlayerEmpty(t *testing.T) {
	const matchA = "11111111-1111-1111-1111-111111111111"
	catalog := []recordinglibrary.Recording{
		{ID: "rec-1", MatchID: matchA},
		{ID: "rec-2"},
	}
	owners := []matchsignal.ReplayOwner{
		{MatchID: matchA, Player: "Alice"},
	}

	if got := recordingsForReviewPlayer(catalog, owners, ""); !slices.Equal(got, catalog) {
		t.Fatalf("empty player should return catalog unchanged, got %v", recordingIDs(got))
	}
	if got := recordingsForReviewPlayer(catalog, owners, "   "); !slices.Equal(got, catalog) {
		t.Fatalf("whitespace player should return catalog unchanged, got %v", recordingIDs(got))
	}
	if got := recordingsForReviewPlayer(nil, owners, ""); got != nil {
		t.Fatalf("nil catalog with empty player should stay nil, got %v", got)
	}
	if got := recordingsForReviewPlayer(nil, owners, "Alice"); len(got) != 0 {
		t.Fatalf("nil catalog with selected player should be empty, got %v", got)
	}
	if got := recordingsForReviewPlayer(catalog, nil, "Alice"); len(got) != 0 {
		t.Fatalf("empty owners with selected player should be empty, got %v", got)
	}
}

func TestRecordingsForReviewPlayerDistinctAccounts(t *testing.T) {
	const (
		matchAlice = "11111111-1111-1111-1111-111111111111"
		matchBob   = "22222222-2222-2222-2222-222222222222"
	)
	catalog := []recordinglibrary.Recording{
		{ID: "alice-1", MatchID: matchAlice},
		{ID: "bob-1", MatchID: matchBob},
	}
	owners := []matchsignal.ReplayOwner{
		{MatchID: matchAlice, Player: "Alice"},
		{MatchID: matchBob, Player: "Bob"},
	}

	if got := recordingIDs(recordingsForReviewPlayer(catalog, owners, "Alice")); !slices.Equal(got, []string{"alice-1"}) {
		t.Fatalf("Alice recordings = %v, want [alice-1]", got)
	}
	if got := recordingIDs(recordingsForReviewPlayer(catalog, owners, "Bob")); !slices.Equal(got, []string{"bob-1"}) {
		t.Fatalf("Bob recordings = %v, want [bob-1]", got)
	}
	if got := recordingsForReviewPlayer(catalog, owners, "Charlie"); len(got) != 0 {
		t.Fatalf("Charlie recordings = %v, want empty", recordingIDs(got))
	}
}

func TestRecordingsForReviewPlayerUnassigned(t *testing.T) {
	const (
		matchOwned      = "11111111-1111-1111-1111-111111111111"
		matchUnowned    = "22222222-2222-2222-2222-222222222222"
		matchBlankOwner = "33333333-3333-3333-3333-333333333333"
	)
	catalog := []recordinglibrary.Recording{
		{ID: "owned", MatchID: matchOwned},
		{ID: "no-match-id"},
		{ID: "invalid-match-id", MatchID: "not-a-pubg-uuid"},
		{ID: "unowned-uuid", MatchID: matchUnowned},
		{ID: "blank-owner", MatchID: matchBlankOwner},
	}
	owners := []matchsignal.ReplayOwner{
		{MatchID: matchOwned, Player: "Alice"},
		{MatchID: matchBlankOwner, Player: "   "},
		{MatchID: "invalid-owner-id", Player: "Alice"},
	}

	if got := recordingIDs(recordingsForReviewPlayer(catalog, owners, "Alice")); !slices.Equal(got, []string{"owned"}) {
		t.Fatalf("unassigned recordings should be omitted, got %v", got)
	}
}

func TestRecordingsForReviewPlayerAmbiguous(t *testing.T) {
	const (
		matchConflict = "11111111-1111-1111-1111-111111111111"
		matchSameCase = "22222222-2222-2222-2222-222222222222"
	)
	catalog := []recordinglibrary.Recording{
		{ID: "conflict", MatchID: matchConflict},
		{ID: "consistent", MatchID: matchSameCase},
	}
	owners := []matchsignal.ReplayOwner{
		{MatchID: matchConflict, Player: "Alice"},
		{MatchID: "11111111-1111-1111-1111-111111111111", Player: "Bob"},
		{MatchID: matchSameCase, Player: "Alice"},
		{MatchID: "22222222-2222-2222-2222-222222222222", Player: "alice"},
	}

	if got := recordingIDs(recordingsForReviewPlayer(catalog, owners, "Alice")); !slices.Equal(got, []string{"consistent"}) {
		t.Fatalf("Alice recordings = %v, want [consistent]", got)
	}
	if got := recordingsForReviewPlayer(catalog, owners, "Bob"); len(got) != 0 {
		t.Fatalf("Bob should not receive conflicted match, got %v", recordingIDs(got))
	}
}

func TestRecordingsForReviewPlayerCaseAndNormalization(t *testing.T) {
	const (
		canonicalUUID = "abcdef12-3456-7890-abcd-ef1234567890"
		replayName    = "match.bro.official.pc-2018-01.steam.solo.na.2024.01.02.03." + canonicalUUID + "__USER__76561198000000000"
	)
	catalog := []recordinglibrary.Recording{
		{ID: "upper-uuid", MatchID: "ABCDEF12-3456-7890-ABCD-EF1234567890"},
		{ID: "replay-name", MatchID: replayName},
	}
	owners := []matchsignal.ReplayOwner{
		{MatchID: canonicalUUID, Player: "Alice_One"},
	}

	if got := recordingIDs(recordingsForReviewPlayer(catalog, owners, "alice_one")); !slices.Equal(got, []string{"upper-uuid", "replay-name"}) {
		t.Fatalf("case-insensitive player and normalized UUIDs = %v, want [upper-uuid replay-name]", got)
	}
	if got := recordingsForReviewPlayer(catalog, owners, "Alice"); len(got) != 0 {
		t.Fatalf("partial player name should not match, got %v", recordingIDs(got))
	}
}

func TestRecordingsForReviewPlayerStableOrderAndImmutableInputs(t *testing.T) {
	const (
		match1 = "11111111-1111-1111-1111-111111111111"
		match2 = "22222222-2222-2222-2222-222222222222"
		match3 = "33333333-3333-3333-3333-333333333333"
	)
	catalog := []recordinglibrary.Recording{
		{ID: "row-1", MatchID: match1},
		{ID: "row-2", MatchID: match2},
		{ID: "row-3", MatchID: match3},
		{ID: "row-4", MatchID: match1},
	}
	owners := []matchsignal.ReplayOwner{
		{MatchID: match3, Player: "Alice"},
		{MatchID: match2, Player: "Bob"},
		{MatchID: match1, Player: "Alice"},
	}
	catalogSnapshot := slices.Clone(catalog)
	ownersSnapshot := slices.Clone(owners)

	got := recordingsForReviewPlayer(catalog, owners, "Alice")
	if ids := recordingIDs(got); !slices.Equal(ids, []string{"row-1", "row-3", "row-4"}) {
		t.Fatalf("filtered order = %v, want [row-1 row-3 row-4]", ids)
	}
	if !slices.Equal(catalog, catalogSnapshot) {
		t.Fatal("recordings input slice was modified")
	}
	if !slices.Equal(owners, ownersSnapshot) {
		t.Fatal("owners input slice was modified")
	}
}
