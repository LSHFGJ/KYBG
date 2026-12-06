package pubgmatchid

import "testing"

const (
	testMatchUUIDLower = "1ad97f85-cf9b-11e7-b84e-0a586460f004"
	testMatchUUIDUpper = "1AD97F85-CF9B-11E7-B84E-0A586460F004"
)

type matchIDCase struct {
	name string
	raw  string
	want string
}

func runMatchIDCases(t *testing.T, fn func(string) string, fnName string, cases []matchIDCase) {
	t.Helper()
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			if got := fn(tc.raw); got != tc.want {
				t.Fatalf("%s(%q) = %q, want %q", fnName, tc.raw, got, tc.want)
			}
		})
	}
}

func TestFromReplayNameValid(t *testing.T) {
	t.Parallel()
	runMatchIDCases(t, FromReplayName, "FromReplayName", []matchIDCase{
		{"confirmed ai royale with user suffix", "match.bro.airoyale.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower + "__USER__account.0123456789abcdef", testMatchUUIDLower},
		{"official with user suffix and uppercase uuid", "match.bro.official.pc-2018-44.steam.squad-fpp.na.2026.12.06.08." + testMatchUUIDUpper + "__USER__76561198000000000", testMatchUUIDLower},
		{"legacy or telemetry without user suffix", "match.bro.official.pc-2018-44.steam.solo.eu.2026.12.06.08." + testMatchUUIDLower, testMatchUUIDLower},
		{"ai royale telemetry without user suffix", "match.bro.airoyale.pc-2018-44.steam.duo-fpp.krjp.2026.12.06.23." + testMatchUUIDUpper, testMatchUUIDLower},
	})
}

func TestFromReplayNameRejectsSyntheticAndNonSteam(t *testing.T) {
	t.Parallel()
	runMatchIDCases(t, FromReplayName, "FromReplayName", []matchIDCase{
		{"empty", "", ""},
		{"synthetic dir short", "m1", ""},
		{"synthetic dir name", "Replay_2026_12_06", ""},
		{"bare uuid rejected", testMatchUUIDLower, ""},
		{"non-steam kakao", "match.bro.official.pc-2018-44.kakao.squad.as.2026.12.06.08." + testMatchUUIDLower + "__USER__opaque", ""},
		{"non-steam xbox", "match.bro.official.pc-2018-44.xbox.squad.na.2026.12.06.08." + testMatchUUIDLower, ""},
		{"non-steam capitalized Steam", "match.bro.official.pc-2018-44.Steam.squad.as.2026.12.06.08." + testMatchUUIDLower, ""},
		{"wrong prefix", "session.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower, ""},
		{"wrong second segment", "match.pubg.official.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower, ""},
		{"too few segments", "match.bro.official.pc-2018-44.steam.squad.2026.12.06.08." + testMatchUUIDLower, ""},
		{"extra segment", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower + ".extra", ""},
		{"empty token segment", "match.bro..pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower, ""},
	})
}

func TestFromReplayNameRejectsMalformedFields(t *testing.T) {
	t.Parallel()
	runMatchIDCases(t, FromReplayName, "FromReplayName", []matchIDCase{
		{"invalid month", "match.bro.official.pc-2018-44.steam.squad.as.2026.13.06.08." + testMatchUUIDLower, ""},
		{"invalid month zero", "match.bro.official.pc-2018-44.steam.squad.as.2026.00.06.08." + testMatchUUIDLower, ""},
		{"invalid day", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.32.08." + testMatchUUIDLower, ""},
		{"invalid hour", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.24." + testMatchUUIDLower, ""},
		{"short year", "match.bro.official.pc-2018-44.steam.squad.as.26.12.06.08." + testMatchUUIDLower, ""},
		{"single digit day", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.6.08." + testMatchUUIDLower, ""},
		{"invalid uuid non-hex", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08.1ad97f85-cf9b-11e7-b84e-0a586460f00g", ""},
		{"invalid uuid braces", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08.{" + testMatchUUIDLower + "}", ""},
		{"invalid uuid underscores", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08.1ad97f85_cf9b_11e7_b84e_0a586460f004", ""},
		{"unknown suffix without user marker", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower + "_suffix", ""},
		{"empty user suffix", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower + "__USER__", ""},
		{"leading whitespace", " match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower, ""},
		{"user suffix with whitespace", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower + "__USER__bad user", ""},
		{"user suffix with slash", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDLower + "__USER__bad/user", ""},
	})
}

func TestNormalizeValid(t *testing.T) {
	t.Parallel()
	runMatchIDCases(t, Normalize, "Normalize", []matchIDCase{
		{"canonical lowercase uuid", testMatchUUIDLower, testMatchUUIDLower},
		{"canonical uppercase uuid", testMatchUUIDUpper, testMatchUUIDLower},
		{"telemetry ai royale match id", "match.bro.airoyale.pc-2018-44.steam.squad.as.2026.12.06.08." + testMatchUUIDUpper, testMatchUUIDLower},
		{"replay directory name with user suffix", "match.bro.official.pc-2018-44.steam.squad-fpp.na.2026.12.06.08." + testMatchUUIDLower + "__USER__opaque", testMatchUUIDLower},
	})
}

func TestNormalizeUnsupported(t *testing.T) {
	t.Parallel()
	runMatchIDCases(t, Normalize, "Normalize", []matchIDCase{
		{"empty", "", ""},
		{"whitespace", "   ", ""},
		{"uuid with leading space", " " + testMatchUUIDLower, ""},
		{"uuid with trailing space", testMatchUUIDLower + " ", ""},
		{"braced uuid", "{" + testMatchUUIDLower + "}", ""},
		{"underscored uuid", "1ad97f85_cf9b_11e7_b84e_0a586460f004", ""},
		{"short synthetic id", "abc", ""},
		{"non-steam telemetry match id", "match.bro.official.pc-2018-44.kakao.squad.as.2026.12.06.08." + testMatchUUIDLower, ""},
		{"malformed replay match id", "match.bro.official.pc-2018-44.steam.squad.as.2026.12.06.08.not-a-uuid", ""},
	})
}
