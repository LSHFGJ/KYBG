package pubgapi

import (
	"bytes"
	"compress/gzip"
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

type roundTripFunc func(*http.Request) (*http.Response, error)

func (f roundTripFunc) RoundTrip(req *http.Request) (*http.Response, error) {
	return f(req)
}

func makeResponse(status int, body string) *http.Response {
	return &http.Response{
		StatusCode:    status,
		Header:        make(http.Header),
		Body:          io.NopCloser(strings.NewReader(body)),
		ContentLength: int64(len(body)),
	}
}

func sampleMatchPayload(assetURL string) string {
	return `{"data":{"type":"match","id":"` + sampleMatchUUID + `","attributes":{"shardId":"steam"},"relationships":{"assets":{"data":[{"type":"asset","id":"asset-uuid"}]}}},"included":[{"type":"asset","id":"asset-uuid","attributes":{"name":"telemetry","URL":"` + assetURL + `"}}]}`
}

func TestProductionClientConfig(t *testing.T) {
	t.Parallel()

	if productionClient.baseURL != "https://api.pubg.com" {
		t.Fatalf("unexpected base URL: %q", productionClient.baseURL)
	}
	if productionClient.allowTestHostPort {
		t.Fatal("production client must not allow test host ports")
	}
	if _, ok := productionClient.allowedTelemetryHosts["telemetry-cdn.pubg.com"]; !ok || len(productionClient.allowedTelemetryHosts) != 1 {
		t.Fatalf("unexpected allowed hosts: %#v", productionClient.allowedTelemetryHosts)
	}
}

func TestFetchWithPrivateTransport(t *testing.T) {
	t.Parallel()

	const cdnURL = "https://telemetry-cdn.pubg.com/bluehole-pubg/steam/2017/11/20/19/31/asset_telemetry.json"
	const wantTelemetry = `[{"_T":"LogMatchStart"}]`
	var calls int

	rt := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		calls++
		if req.Method != http.MethodGet {
			t.Fatalf("unexpected method: %s", req.Method)
		}
		if req.Header.Get("Authorization") != "" {
			t.Fatal("must not send Authorization header")
		}
		if req.Header.Get("Accept") != jsonAPIAcceptHeader {
			t.Fatalf("unexpected Accept header: %q", req.Header.Get("Accept"))
		}
		switch req.URL.String() {
		case "https://api.pubg.com/shards/steam/matches/" + sampleMatchUUID:
			return makeResponse(http.StatusOK, sampleMatchPayload(cdnURL)), nil
		case cdnURL:
			return makeResponse(http.StatusOK, wantTelemetry), nil
		default:
			t.Fatalf("unexpected request URL: %s", req.URL.String())
			return nil, nil
		}
	})

	c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
	var buf bytes.Buffer
	if err := c.fetch(context.Background(), strings.ToUpper(sampleMatchUUID), &buf); err != nil {
		t.Fatalf("fetch failed: %v", err)
	}
	if calls != 2 {
		t.Fatalf("expected 2 requests, got %d", calls)
	}
	if buf.String() != wantTelemetry {
		t.Fatalf("got %q, want %q", buf.String(), wantTelemetry)
	}
}

func TestFetchInputAndStatusErrors(t *testing.T) {
	t.Parallel()

	var buf bytes.Buffer
	var nilCtx context.Context //nolint:staticcheck // Intentionally verifying nil context handling.
	if err := Fetch(nilCtx, sampleMatchUUID, &buf); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("expected ErrInvalidArgument for nil ctx, got %v", err)
	}
	if err := Fetch(context.Background(), sampleMatchUUID, nil); !errors.Is(err, ErrInvalidArgument) {
		t.Fatalf("expected ErrInvalidArgument for nil writer, got %v", err)
	}
	if err := Fetch(context.Background(), "bad-id", &buf); !errors.Is(err, ErrInvalidMatchID) {
		t.Fatalf("expected ErrInvalidMatchID, got %v", err)
	}

	statusCases := map[int]error{
		http.StatusNotFound:            ErrMatchNotFound,
		http.StatusTooManyRequests:     ErrRateLimited,
		http.StatusInternalServerError: ErrRequestFailed,
	}
	for code, want := range statusCases {
		rt := roundTripFunc(func(*http.Request) (*http.Response, error) {
			return makeResponse(code, "secret upstream body"), nil
		})
		c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
		err := c.fetch(context.Background(), sampleMatchUUID, &buf)
		if !errors.Is(err, want) {
			t.Fatalf("status %d: got %v, want %v", code, err, want)
		}
		if strings.Contains(err.Error(), "api.pubg.com") || strings.Contains(err.Error(), "secret") {
			t.Fatalf("error leaked internal details: %q", err.Error())
		}
	}
}

func TestFetchTLSServerGzipAndBounds(t *testing.T) {
	t.Parallel()

	const telemetryBody = `[{"_T":"LogMatchStart"},{"_T":"LogMatchEnd"}]`
	cdnSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Encoding", "gzip")
		gz := gzip.NewWriter(w)
		_, _ = gz.Write([]byte(telemetryBody))
		_ = gz.Close()
	}))
	defer cdnSrv.Close()

	cdnParsed, err := url.Parse(cdnSrv.URL)
	if err != nil {
		t.Fatal(err)
	}
	apiSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(sampleMatchPayload(cdnSrv.URL + "/telemetry.json")))
	}))
	defer apiSrv.Close()

	c := newClient(apiSrv.URL, []string{cdnParsed.Host}, true, apiSrv.Client().Transport, 5*time.Second, 1<<20, 1<<20)
	var buf bytes.Buffer
	if err := c.fetch(context.Background(), sampleMatchUUID, &buf); err != nil {
		t.Fatalf("gzip fetch failed: %v", err)
	}
	if buf.String() != telemetryBody {
		t.Fatalf("got %q, want %q", buf.String(), telemetryBody)
	}

	bounded := newClient(apiSrv.URL, []string{cdnParsed.Host}, true, apiSrv.Client().Transport, 5*time.Second, 1<<20, 10)
	buf.Reset()
	if err := bounded.fetch(context.Background(), sampleMatchUUID, &buf); !errors.Is(err, ErrResponseTooLarge) {
		t.Fatalf("expected ErrResponseTooLarge, got %v", err)
	}
	if int64(buf.Len()) > 10 {
		t.Fatalf("wrote %d bytes past maxTelemetryBytes=10", buf.Len())
	}
}

func TestFetchRejectsRedirects(t *testing.T) {
	t.Parallel()

	evilHits := 0
	evilSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		evilHits++
		_, _ = w.Write([]byte(`[]`))
	}))
	defer evilSrv.Close()

	cdnSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, evilSrv.URL+"/steal.json", http.StatusFound)
	}))
	defer cdnSrv.Close()

	cdnParsed, _ := url.Parse(cdnSrv.URL)
	apiSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(sampleMatchPayload(cdnSrv.URL + "/telemetry.json")))
	}))
	defer apiSrv.Close()

	c := newClient(apiSrv.URL, []string{cdnParsed.Host}, true, apiSrv.Client().Transport, 5*time.Second, 1<<20, 1<<20)
	var buf bytes.Buffer
	err := c.fetch(context.Background(), sampleMatchUUID, &buf)
	if !errors.Is(err, ErrUntrustedURL) {
		t.Fatalf("expected ErrUntrustedURL on redirect, got %v", err)
	}
	if evilHits != 0 {
		t.Fatalf("redirect target should not be fetched, got %d hits", evilHits)
	}
	if strings.Contains(err.Error(), evilParsedHost(evilSrv.URL)) {
		t.Fatalf("error leaked redirect target: %q", err.Error())
	}
}

func TestFetchEnforcesTimeoutAndCancel(t *testing.T) {
	t.Parallel()

	var buf bytes.Buffer
	canceledCtx, cancel := context.WithCancel(context.Background())
	cancel()
	if err := Fetch(canceledCtx, sampleMatchUUID, &buf); !errors.Is(err, context.Canceled) {
		t.Fatalf("expected context.Canceled, got %v", err)
	}

	slowSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		select {
		case <-r.Context().Done():
		case <-time.After(2 * time.Second):
		}
	}))
	defer slowSrv.Close()

	slowClient := newClient(slowSrv.URL, []string{defaultTelemetryCDNHost}, false, slowSrv.Client().Transport, 50*time.Millisecond, 1<<20, 1<<20)
	if err := slowClient.fetch(context.Background(), sampleMatchUUID, &buf); !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("expected context.DeadlineExceeded, got %v", err)
	}
}

func TestFetchMatchBoundsAndEmptyTelemetry(t *testing.T) {
	t.Parallel()

	const cdnURL = "https://telemetry-cdn.pubg.com/a_telemetry.json"
	rtMatch := roundTripFunc(func(*http.Request) (*http.Response, error) {
		return makeResponse(http.StatusOK, sampleMatchPayload(cdnURL)), nil
	})
	smallMatchClient := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rtMatch, 5*time.Second, 32, 1<<20)
	var buf bytes.Buffer
	if err := smallMatchClient.fetch(context.Background(), sampleMatchUUID, &buf); !errors.Is(err, ErrResponseTooLarge) {
		t.Fatalf("expected ErrResponseTooLarge for match body, got %v", err)
	}

	rtEmpty := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		if strings.Contains(req.URL.Path, "/matches/") {
			return makeResponse(http.StatusOK, sampleMatchPayload(cdnURL)), nil
		}
		return makeResponse(http.StatusOK, ""), nil
	})
	emptyClient := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rtEmpty, 5*time.Second, 1<<20, 1<<20)
	if err := emptyClient.fetch(context.Background(), sampleMatchUUID, &buf); !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected ErrInvalidResponse for empty telemetry, got %v", err)
	}
}

func TestFetchWriteFailureSanitized(t *testing.T) {
	t.Parallel()

	const cdnURL = "https://telemetry-cdn.pubg.com/a_telemetry.json"
	rt := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		if strings.Contains(req.URL.Path, "/matches/") {
			return makeResponse(http.StatusOK, sampleMatchPayload(cdnURL)), nil
		}
		return makeResponse(http.StatusOK, `[{"_T":"LogMatchStart"}]`), nil
	})
	c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
	err := c.fetch(context.Background(), sampleMatchUUID, failingWriter{})
	if !errors.Is(err, ErrWriteFailed) {
		t.Fatalf("expected ErrWriteFailed, got %v", err)
	}
	if strings.Contains(err.Error(), "secret/local/path") {
		t.Fatalf("error leaked writer path: %q", err.Error())
	}
}

type failingWriter struct{}

func (failingWriter) Write([]byte) (int, error) {
	return 0, errors.New("open secret/local/path: disk full")
}

func evilParsedHost(raw string) string {
	u, err := url.Parse(raw)
	if err != nil {
		return raw
	}
	return u.Host
}
