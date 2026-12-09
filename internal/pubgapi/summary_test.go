package pubgapi

import (
	"context"
	"errors"
	"net/http"
	"strings"
	"testing"
	"time"
)

const sampleSummaryMatchPayload = `{
	"data": {
		"type": "match",
		"id": "1AD97F85-CF9B-11E7-B84E-0A586460F004",
		"attributes": {
			"createdAt": "2025-04-01T12:34:56Z",
			"gameMode": "squad-fpp",
			"matchType": "official",
			"shardId": "steam"
		},
		"relationships": {
			"rosters": {
				"data": [
					{"type": "roster", "id": "roster-1"},
					{"type": "roster", "id": "roster-2"},
					{"type": "roster", "id": "roster-2"}
				]
			},
			"assets": {
				"data": [{"type": "asset", "id": "asset-1"}]
			}
		}
	},
	"included": [
		{
			"type": "participant",
			"id": "part-1",
			"attributes": {
				"shardId": "steam",
				"stats": {
					"name": "PlayerOne",
					"winPlace": 2,
					"kills": 5,
					"DBNOs": 4,
					"assists": 1,
					"damageDealt": 612.5,
					"timeSurvived": 1542.25
				}
			}
		},
		{
			"type": "participant",
			"id": "part-2",
			"attributes": {
				"shardId": "steam",
				"stats": {
					"name": "OtherPlayer",
					"winPlace": 1,
					"kills": 8
				}
			}
		},
		{"type": "roster", "id": "roster-1", "attributes": {"shardId": "steam"}},
		{"type": "roster", "id": "roster-2", "attributes": {"shardId": "steam"}},
		{"type": "roster", "id": "roster-unlinked", "attributes": {"shardId": "steam"}},
		{"type": "asset", "id": "asset-1", "attributes": {"name": "telemetry", "URL": "https://telemetry-cdn.pubg.com/a.json"}}
	]
}`

func TestFetchMatchSummaryWithPrivateTransport(t *testing.T) {
	t.Parallel()

	var calls int
	rt := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		calls++
		assertSummaryRequest(t, req)
		return makeResponse(http.StatusOK, sampleSummaryMatchPayload), nil
	})

	c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
	got, err := c.fetchMatchSummary(context.Background(), strings.ToUpper(sampleMatchUUID), "playerone")
	if err != nil {
		t.Fatalf("fetchMatchSummary failed: %v", err)
	}
	if calls != 1 {
		t.Fatalf("expected exactly 1 HTTP request, got %d", calls)
	}
	assertFullSummary(t, got)
}

func assertSummaryRequest(t *testing.T, req *http.Request) {
	t.Helper()
	if req.Method != http.MethodGet {
		t.Fatalf("unexpected method: %s", req.Method)
	}
	if req.Header.Get("Authorization") != "" {
		t.Fatal("must not send Authorization header")
	}
	if req.Header.Get("Accept") != jsonAPIAcceptHeader {
		t.Fatalf("unexpected Accept header: %q", req.Header.Get("Accept"))
	}
	wantURL := "https://api.pubg.com/shards/steam/matches/" + sampleMatchUUID
	if req.URL.String() != wantURL {
		t.Fatalf("unexpected URL: got %q, want %q", req.URL.String(), wantURL)
	}
}

func assertFullSummary(t *testing.T, got MatchSummary) {
	t.Helper()
	if got.GameMode != "squad-fpp" || got.MatchType != "official" {
		t.Fatalf("unexpected mode/type: %+v", got)
	}
	wantCreatedAt := time.Date(2025, 4, 1, 12, 34, 56, 0, time.UTC)
	if !got.CreatedAt.Equal(wantCreatedAt) {
		t.Fatalf("unexpected CreatedAt: got %v, want %v", got.CreatedAt, wantCreatedAt)
	}
	assertIntPtr(t, "Entrants", got.Entrants, 2)
	assertIntPtr(t, "Placement", got.Placement, 2)
	assertIntPtr(t, "Kills", got.Kills, 5)
	assertIntPtr(t, "Knockdowns", got.Knockdowns, 4)
	assertIntPtr(t, "Assists", got.Assists, 1)
	assertFloatPtr(t, "Damage", got.Damage, 612.5)
	assertFloatPtr(t, "SurvivalSeconds", got.SurvivalSeconds, 1542.25)
}

func TestFetchMatchSummaryExplicitZeroVsMissing(t *testing.T) {
	t.Parallel()

	payload := []byte(`{
		"data": {"type": "match", "id": "` + sampleMatchUUID + `", "attributes": {"shardId": "steam"}},
		"included": [{
			"type": "participant",
			"id": "part-1",
			"attributes": {"stats": {"name": "ZeroHero", "kills": 0, "DBNOs": 0, "damageDealt": 0.0, "timeSurvived": 0}}
		}]
	}`)

	got, err := parseMatchSummary(payload, sampleMatchUUID, "ZEROHERO")
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if got.GameMode != "" || got.MatchType != "" || !got.CreatedAt.IsZero() {
		t.Fatalf("expected empty metadata and zero CreatedAt, got %+v", got)
	}
	if got.Entrants != nil || got.Placement != nil || got.Assists != nil {
		t.Fatalf("expected nil missing fields, got %+v", got)
	}
	assertIntPtr(t, "Kills", got.Kills, 0)
	assertIntPtr(t, "Knockdowns", got.Knockdowns, 0)
	assertFloatPtr(t, "Damage", got.Damage, 0.0)
	assertFloatPtr(t, "SurvivalSeconds", got.SurvivalSeconds, 0.0)
}

func TestFetchMatchSummaryUnsubstantiatedEntrants(t *testing.T) {
	t.Parallel()

	cases := map[string]string{
		"missing included roster": `{
			"data": {
				"type": "match",
				"id": "` + sampleMatchUUID + `",
				"relationships": {"rosters": {"data": [{"type": "roster", "id": "r1"}, {"type": "roster", "id": "r2"}]}}
			},
			"included": [
				{"type": "roster", "id": "r1"},
				{"type": "participant", "id": "p1", "attributes": {"stats": {"name": "Alice"}}}
			]
		}`,
		"malformed roster ref": `{
			"data": {
				"type": "match",
				"id": "` + sampleMatchUUID + `",
				"relationships": {"rosters": {"data": [{"type": "participant", "id": "p1"}]}}
			},
			"included": [{"type": "participant", "id": "p1", "attributes": {"stats": {"name": "Alice"}}}]
		}`,
	}

	for name, raw := range cases {
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			got, err := parseMatchSummary([]byte(raw), sampleMatchUUID, "Alice")
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			if got.Entrants != nil {
				t.Fatalf("expected nil Entrants, got %d", *got.Entrants)
			}
		})
	}
}

func TestFetchMatchSummaryValidationAndErrors(t *testing.T) {
	t.Parallel()

	var nilCtx context.Context //nolint:staticcheck // Intentionally verifying nil context handling.
	if _, err := FetchMatchSummary(nilCtx, sampleMatchUUID, "Alice"); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("expected ErrInvalidArgument for nil ctx, got %v", err)
	}
	if _, err := FetchMatchSummary(context.Background(), sampleMatchUUID, "   "); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("expected ErrInvalidArgument for empty player, got %v", err)
	}
	if _, err := FetchMatchSummary(context.Background(), "not-a-uuid", "Alice"); !errors.Is(err, ErrInvalidMatchID) {
		t.Fatalf("expected ErrInvalidMatchID, got %v", err)
	}

	statusCases := map[int]error{
		http.StatusNotFound:            ErrMatchNotFound,
		http.StatusTooManyRequests:     ErrRateLimited,
		http.StatusInternalServerError: ErrRequestFailed,
	}
	for code, want := range statusCases {
		rt := roundTripFunc(func(*http.Request) (*http.Response, error) {
			return makeResponse(code, "upstream error"), nil
		})
		c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
		if _, err := c.fetchMatchSummary(context.Background(), sampleMatchUUID, "Alice"); !errors.Is(err, want) {
			t.Fatalf("status %d: got %v, want %v", code, err, want)
		}
	}
}

func TestParseMatchSummaryRejectsInvalid(t *testing.T) {
	t.Parallel()

	parseCases := map[string]string{
		"bad json":        `{`,
		"wrong type":      `{"data":{"type":"player","id":"` + sampleMatchUUID + `"},"included":[{"type":"participant","id":"p1","attributes":{"stats":{"name":"Alice"}}}]}`,
		"wrong id":        `{"data":{"type":"match","id":"2ad97f85-cf9b-11e7-b84e-0a586460f004"},"included":[{"type":"participant","id":"p1","attributes":{"stats":{"name":"Alice"}}}]}`,
		"wrong shard":     `{"data":{"type":"match","id":"` + sampleMatchUUID + `","attributes":{"shardId":"kakao"}},"included":[{"type":"participant","id":"p1","attributes":{"stats":{"name":"Alice"}}}]}`,
		"bad createdAt":   `{"data":{"type":"match","id":"` + sampleMatchUUID + `","attributes":{"createdAt":"not-a-time"}},"included":[{"type":"participant","id":"p1","attributes":{"stats":{"name":"Alice"}}}]}`,
		"no participant":  `{"data":{"type":"match","id":"` + sampleMatchUUID + `"},"included":[{"type":"participant","id":"p1","attributes":{"stats":{"name":"Bob"}}}]}`,
		"dup participant": `{"data":{"type":"match","id":"` + sampleMatchUUID + `"},"included":[{"type":"participant","id":"p1","attributes":{"stats":{"name":"Alice"}}},{"type":"participant","id":"p2","attributes":{"stats":{"name":"alice"}}}]}`,
		"bad stat type":   `{"data":{"type":"match","id":"` + sampleMatchUUID + `"},"included":[{"type":"participant","id":"p1","attributes":{"stats":{"name":"Alice","kills":"three"}}}]}`,
	}
	for name, raw := range parseCases {
		t.Run(name, func(t *testing.T) {
			t.Parallel()
			if _, err := parseMatchSummary([]byte(raw), sampleMatchUUID, "Alice"); !errors.Is(err, ErrInvalidResponse) {
				t.Fatalf("%s: expected ErrInvalidResponse, got %v", name, err)
			}
		})
	}
}

func TestMalformedSummaryDoesNotAffectTelemetryExtraction(t *testing.T) {
	t.Parallel()

	payload := []byte(`{
		"data": {
			"type": "match",
			"id": "` + sampleMatchUUID + `",
			"attributes": {"shardId": "steam", "createdAt": "bad-timestamp"},
			"relationships": {"assets": {"data": [{"type": "asset", "id": "a1"}]}}
		},
		"included": [
			{"type": "asset", "id": "a1", "attributes": {"name": "telemetry", "URL": "https://telemetry-cdn.pubg.com/a.json"}}
		]
	}`)

	if _, err := parseMatchSummary(payload, sampleMatchUUID, "Alice"); !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected summary error, got %v", err)
	}
	url, err := extractTelemetryURL(payload, sampleMatchUUID)
	if err != nil {
		t.Fatalf("telemetry extraction must remain unaffected: %v", err)
	}
	if url != "https://telemetry-cdn.pubg.com/a.json" {
		t.Fatalf("unexpected telemetry URL: %q", url)
	}
}

func assertIntPtr(t *testing.T, name string, got *int, want int) {
	t.Helper()
	if got == nil {
		t.Fatalf("%s: expected %d, got nil", name, want)
	}
	if *got != want {
		t.Fatalf("%s: expected %d, got %d", name, want, *got)
	}
}

func assertFloatPtr(t *testing.T, name string, got *float64, want float64) {
	t.Helper()
	if got == nil {
		t.Fatalf("%s: expected %v, got nil", name, want)
	}
	if *got != want {
		t.Fatalf("%s: expected %v, got %v", name, want, *got)
	}
}
