package pubgapi

import (
	"bytes"
	"context"
	"errors"
	"net/http"
	"strings"
	"testing"
	"time"
)

func samplePlayerPayload(name, shardID string) string {
	return `{"data":[{"type":"player","id":"account.c0e53d4a9b1e4c2a","attributes":{"name":"` + name + `","shardId":"` + shardID + `"}}]}`
}

func assertPlayerLookupRequest(t *testing.T, req *http.Request, wantQueryVal, secretKey string) {
	t.Helper()
	if req.Method != http.MethodGet {
		t.Fatalf("unexpected method: %s", req.Method)
	}
	if req.URL.Path != "/shards/steam/players" {
		t.Fatalf("unexpected path: %q", req.URL.Path)
	}
	if got := req.URL.Query().Get("filter[playerNames]"); got != wantQueryVal {
		t.Fatalf("filter[playerNames] = %q, want %q (raw=%q)", got, wantQueryVal, req.URL.RawQuery)
	}
	if got := req.Header.Get("Authorization"); got != "Bearer "+secretKey {
		t.Fatalf("unexpected Authorization header: %q", got)
	}
	if got := req.Header.Get("Accept"); got != jsonAPIAcceptHeader {
		t.Fatalf("unexpected Accept header: %q", got)
	}
	if got := req.Header.Get("User-Agent"); got != userAgentHeader {
		t.Fatalf("unexpected User-Agent header: %q", got)
	}
}

func assertNoSecretOrURLLeak(t *testing.T, err error, secretKey string) {
	t.Helper()
	msg := err.Error()
	if strings.Contains(msg, "api.pubg.com") || strings.Contains(msg, "secret") || (secretKey != "" && strings.Contains(msg, secretKey)) {
		t.Fatalf("error leaked internal details: %q", msg)
	}
}

func TestLookupSteamPlayerSuccessAndRequestEncoding(t *testing.T) {
	t.Parallel()

	cases := []struct {
		name          string
		inputNickname string
		apiName       string
	}{
		{
			name:          "canonical_case_returned",
			inputNickname: "  shroud  ",
			apiName:       "Shroud",
		},
		{
			name:          "no_nickname_format_restriction",
			inputNickname: "a&b=c \u73a9\u5bb6!",
			apiName:       "A&B=C \u73a9\u5bb6!",
		},
	}

	for _, tc := range cases {
		tc := tc
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()

			const secretKey = "test-pubg-secret-key"
			var calls int
			rt := roundTripFunc(func(req *http.Request) (*http.Response, error) {
				calls++
				assertPlayerLookupRequest(t, req, strings.TrimSpace(tc.inputNickname), secretKey)
				return makeResponse(http.StatusOK, samplePlayerPayload(tc.apiName, "steam")), nil
			})

			c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
			got, err := c.lookupSteamPlayer(context.Background(), " "+secretKey+" ", tc.inputNickname)
			if err != nil {
				t.Fatalf("lookupSteamPlayer failed: %v", err)
			}
			if got != tc.apiName {
				t.Fatalf("canonical name = %q, want %q", got, tc.apiName)
			}
			if calls != 1 {
				t.Fatalf("expected 1 request, got %d", calls)
			}
		})
	}
}

func TestLookupSteamPlayerNoAuthorizationLeakage(t *testing.T) {
	t.Parallel()

	const secretKey = "super-secret-api-key"
	const cdnURL = "https://telemetry-cdn.pubg.com/bluehole-pubg/steam/2017/11/20/19/31/asset_telemetry.json"

	var playerAuthSeen bool
	rt := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		switch req.URL.Path {
		case "/shards/steam/players":
			if req.Header.Get("Authorization") != "Bearer "+secretKey {
				t.Fatalf("missing bearer token on player lookup: %q", req.Header.Get("Authorization"))
			}
			playerAuthSeen = true
			return makeResponse(http.StatusOK, samplePlayerPayload("Shroud", "steam")), nil
		case "/shards/steam/matches/" + sampleMatchUUID:
			if req.Header.Get("Authorization") != "" {
				t.Fatalf("match request leaked Authorization header: %q", req.Header.Get("Authorization"))
			}
			return makeResponse(http.StatusOK, sampleMatchPayload(cdnURL)), nil
		default:
			if req.URL.String() == cdnURL {
				if req.Header.Get("Authorization") != "" {
					t.Fatalf("telemetry request leaked Authorization header: %q", req.Header.Get("Authorization"))
				}
				return makeResponse(http.StatusOK, `[{"_T":"LogMatchStart"}]`), nil
			}
			t.Fatalf("unexpected request URL: %s", req.URL.String())
			return nil, nil
		}
	})

	c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
	if _, err := c.lookupSteamPlayer(context.Background(), secretKey, "shroud"); err != nil {
		t.Fatalf("lookupSteamPlayer failed: %v", err)
	}
	if !playerAuthSeen {
		t.Fatal("expected player lookup request")
	}

	var buf bytes.Buffer
	if err := c.fetch(context.Background(), sampleMatchUUID, &buf); err != nil {
		t.Fatalf("fetch failed: %v", err)
	}
}

func TestLookupSteamPlayerRedirectBlocked(t *testing.T) {
	t.Parallel()

	var calls int
	rt := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		calls++
		resp := makeResponse(http.StatusFound, "")
		resp.Header.Set("Location", "https://evil.example/steal-token")
		return resp, nil
	})

	c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
	_, err := c.lookupSteamPlayer(context.Background(), "secret-token", "Shroud")
	if !errors.Is(err, ErrUntrustedURL) {
		t.Fatalf("expected ErrUntrustedURL, got %v", err)
	}
	if calls != 1 {
		t.Fatalf("expected redirect to be blocked after 1 request, got %d", calls)
	}
	if strings.Contains(err.Error(), "evil.example") || strings.Contains(err.Error(), "secret-token") {
		t.Fatalf("error leaked URL or secret: %q", err.Error())
	}
}

func TestLookupSteamPlayerInputValidation(t *testing.T) {
	t.Parallel()

	var nilCtx context.Context //nolint:staticcheck // Intentionally verifying nil context handling.
	if _, err := LookupSteamPlayer(nilCtx, "key", "Shroud"); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("expected ErrInvalidArgument for nil ctx, got %v", err)
	}
	if _, err := LookupSteamPlayer(context.Background(), "key", "   "); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("expected ErrInvalidArgument for blank nickname, got %v", err)
	}
	if _, err := LookupSteamPlayer(context.Background(), "   ", "Shroud"); !errors.Is(err, ErrPlayerUnauthorized) {
		t.Fatalf("expected ErrPlayerUnauthorized for blank apiKey, got %v", err)
	}

	canceledCtx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, err := LookupSteamPlayer(canceledCtx, "key", "Shroud"); !errors.Is(err, context.Canceled) {
		t.Fatalf("expected context.Canceled, got %v", err)
	}
}

func TestLookupSteamPlayerStatusAndTransportErrors(t *testing.T) {
	t.Parallel()

	const secretKey = "my-secret-token"
	statusCases := map[int]error{
		http.StatusUnauthorized:        ErrPlayerUnauthorized,
		http.StatusForbidden:           ErrPlayerUnauthorized,
		http.StatusNotFound:            ErrPlayerNotFound,
		http.StatusTooManyRequests:     ErrRateLimited,
		http.StatusInternalServerError: ErrRequestFailed,
	}
	for code, want := range statusCases {
		rt := roundTripFunc(func(*http.Request) (*http.Response, error) {
			return makeResponse(code, "secret upstream body https://api.pubg.com/internal"), nil
		})
		c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
		_, err := c.lookupSteamPlayer(context.Background(), secretKey, "Shroud")
		if !errors.Is(err, want) {
			t.Fatalf("status %d: got %v, want %v", code, err, want)
		}
		assertNoSecretOrURLLeak(t, err, secretKey)
	}

	transportErrRT := roundTripFunc(func(*http.Request) (*http.Response, error) {
		return nil, errors.New("dial tcp https://api.pubg.com:443: secret-detail")
	})
	c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, transportErrRT, 5*time.Second, 1<<20, 1<<20)
	_, err := c.lookupSteamPlayer(context.Background(), secretKey, "Shroud")
	if !errors.Is(err, ErrRequestFailed) {
		t.Fatalf("expected ErrRequestFailed, got %v", err)
	}
	assertNoSecretOrURLLeak(t, err, secretKey)

	timeoutRT := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		<-req.Context().Done()
		return nil, req.Context().Err()
	})
	timeoutClient := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, timeoutRT, 20*time.Millisecond, 1<<20, 1<<20)
	if _, err := timeoutClient.lookupSteamPlayer(context.Background(), secretKey, "Shroud"); !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("expected context.DeadlineExceeded, got %v", err)
	}
}

func TestLookupSteamPlayerResponseValidation(t *testing.T) {
	t.Parallel()

	cases := []struct {
		name string
		body string
		want error
	}{
		{name: "valid_empty_list", body: `{"data":[]}`, want: ErrPlayerNotFound},
		{name: "missing_data", body: `{}`, want: ErrInvalidResponse},
		{name: "null_data", body: `{"data":null}`, want: ErrInvalidResponse},
		{name: "malformed_json", body: `{bad`, want: ErrInvalidResponse},
		{name: "wrong_type", body: `{"data":[{"type":"match","id":"account.1","attributes":{"name":"Shroud","shardId":"steam"}}]}`, want: ErrInvalidResponse},
		{name: "missing_id", body: `{"data":[{"type":"player","id":"","attributes":{"name":"Shroud","shardId":"steam"}}]}`, want: ErrInvalidResponse},
		{name: "wrong_shard", body: samplePlayerPayload("Shroud", "kakao"), want: ErrInvalidResponse},
		{name: "wrong_identity", body: samplePlayerPayload("DifferentPlayer", "steam"), want: ErrInvalidResponse},
		{name: "empty_name", body: samplePlayerPayload("", "steam"), want: ErrInvalidResponse},
		{name: "multiple_candidates_fail_closed", body: `{"data":[{"type":"player","id":"account.1","attributes":{"name":"Shroud","shardId":"steam"}},{"type":"player","id":"account.2","attributes":{"name":"Shroud","shardId":"steam"}}]}`, want: ErrInvalidResponse},
	}

	for _, tc := range cases {
		tc := tc
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()

			rt := roundTripFunc(func(*http.Request) (*http.Response, error) {
				return makeResponse(http.StatusOK, tc.body), nil
			})
			c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
			_, err := c.lookupSteamPlayer(context.Background(), "key", "shroud")
			if !errors.Is(err, tc.want) {
				t.Fatalf("got %v, want %v", err, tc.want)
			}
		})
	}
}

func TestLookupSteamPlayerResponseBounds(t *testing.T) {
	t.Parallel()

	oversizedRT := roundTripFunc(func(*http.Request) (*http.Response, error) {
		return &http.Response{
			StatusCode:    http.StatusOK,
			Header:        make(http.Header),
			Body:          http.NoBody,
			ContentLength: 100 + wireOverheadBytes + 1,
		}, nil
	})
	c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, oversizedRT, 5*time.Second, 100, 100)
	if _, err := c.lookupSteamPlayer(context.Background(), "key", "Shroud"); !errors.Is(err, ErrResponseTooLarge) {
		t.Fatalf("expected ErrResponseTooLarge, got %v", err)
	}
}
