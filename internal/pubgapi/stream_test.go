package pubgapi

import (
	"bytes"
	"compress/gzip"
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
	"time"
)

func gzipBytes(t *testing.T, plain []byte) []byte {
	t.Helper()
	var buf bytes.Buffer
	gz := gzip.NewWriter(&buf)
	if _, err := gz.Write(plain); err != nil {
		t.Fatalf("gzip write: %v", err)
	}
	if err := gz.Close(); err != nil {
		t.Fatalf("gzip close: %v", err)
	}
	return buf.Bytes()
}

func TestFetchRawGzipWithoutContentEncoding(t *testing.T) {
	t.Parallel()

	const wantJSON = `[{"_T":"LogMatchStart"},{"_T":"LogPlayerKillV2"}]`
	compressed := gzipBytes(t, []byte(wantJSON))
	if len(compressed) < 2 || compressed[0] != 0x1f || compressed[1] != 0x8b {
		t.Fatalf("expected raw gzip magic bytes")
	}

	cdnSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/octet-stream")
		_, _ = w.Write(compressed)
	}))
	defer cdnSrv.Close()

	cdnParsed, _ := url.Parse(cdnSrv.URL)
	apiSrv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(sampleMatchPayload(cdnSrv.URL + "/raw.json.gz")))
	}))
	defer apiSrv.Close()

	c := newClient(apiSrv.URL, []string{cdnParsed.Host}, true, apiSrv.Client().Transport, 5*time.Second, 1<<20, 1<<20)
	var out bytes.Buffer
	if err := c.fetch(context.Background(), sampleMatchUUID, &out); err != nil {
		t.Fatalf("raw gzip fetch failed: %v", err)
	}
	if out.String() != wantJSON || !json.Valid(out.Bytes()) {
		t.Fatalf("expected decoded JSON %q, got %q", wantJSON, out.String())
	}
}

func TestFetchRawGzipCapsDecompressedBytes(t *testing.T) {
	t.Parallel()

	const cdnURL = "https://telemetry-cdn.pubg.com/steam/2026/01/01/0/0/match-telemetry.json"
	largePlain := []byte(`[{"_T":"` + strings.Repeat("A", 1024) + `"}]`)
	largeCompressed := gzipBytes(t, largePlain)
	if int64(len(largeCompressed)) >= 128 {
		t.Fatalf("expected compressed fixture < 128 bytes, got %d", len(largeCompressed))
	}

	rtBomb := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		if strings.Contains(req.URL.Path, "/matches/") {
			return makeResponse(http.StatusOK, sampleMatchPayload(cdnURL)), nil
		}
		return makeResponse(http.StatusOK, string(largeCompressed)), nil
	})
	c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rtBomb, 5*time.Second, 1<<20, 128)
	var out bytes.Buffer
	if err := c.fetch(context.Background(), sampleMatchUUID, &out); !errors.Is(err, ErrResponseTooLarge) {
		t.Fatalf("expected ErrResponseTooLarge for decompressed overflow, got %v", err)
	}
	if int64(out.Len()) > 128 {
		t.Fatalf("decompressed output exceeded cap 128: got %d", out.Len())
	}

	smallPlain := []byte(`[{"a":1}]`)
	smallCompressed := gzipBytes(t, smallPlain)
	rtSmall := roundTripFunc(func(req *http.Request) (*http.Response, error) {
		if strings.Contains(req.URL.Path, "/matches/") {
			return makeResponse(http.StatusOK, sampleMatchPayload(cdnURL)), nil
		}
		return makeResponse(http.StatusOK, string(smallCompressed)), nil
	})
	smallClient := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rtSmall, 5*time.Second, 1<<20, int64(len(smallPlain)))
	out.Reset()
	if err := smallClient.fetch(context.Background(), sampleMatchUUID, &out); err != nil {
		t.Fatalf("expected exact-limit gzip payload to succeed, got %v", err)
	}
	if out.String() != string(smallPlain) {
		t.Fatalf("got %q, want %q", out.String(), smallPlain)
	}
}

func TestFetchRawGzipRejectsCorruptAndEmpty(t *testing.T) {
	t.Parallel()

	const cdnURL = "https://telemetry-cdn.pubg.com/steam/2026/01/01/0/0/match-telemetry.json"
	badBodies := map[string][]byte{
		"corrupt gzip": {0x1f, 0x8b, 0x08, 0x00, 0xff, 0xff},
		"empty gzip":   gzipBytes(t, nil),
	}
	for name, payload := range badBodies {
		rt := roundTripFunc(func(req *http.Request) (*http.Response, error) {
			if strings.Contains(req.URL.Path, "/matches/") {
				return makeResponse(http.StatusOK, sampleMatchPayload(cdnURL)), nil
			}
			return makeResponse(http.StatusOK, string(payload)), nil
		})
		c := newClient(defaultMatchBaseURL, []string{defaultTelemetryCDNHost}, false, rt, 5*time.Second, 1<<20, 1<<20)
		var out bytes.Buffer
		if err := c.fetch(context.Background(), sampleMatchUUID, &out); !errors.Is(err, ErrInvalidResponse) {
			t.Fatalf("%s: expected ErrInvalidResponse, got %v", name, err)
		}
	}
}
