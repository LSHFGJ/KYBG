// Package pubgapi fetches Steam match data and telemetry and looks up players
// using the official PUBG API.
package pubgapi

import (
	"bytes"
	"context"
	"crypto/tls"
	"errors"
	"io"
	"net"
	"net/http"
	"strings"
	"time"
)

const (
	defaultMatchBaseURL      = "https://api.pubg.com"
	defaultTelemetryCDNHost  = "telemetry-cdn.pubg.com"
	defaultRequestTimeout    = 60 * time.Second
	defaultDialTimeout       = 10 * time.Second
	defaultTLSTimeout        = 10 * time.Second
	defaultHeaderTimeout     = 15 * time.Second
	defaultIdleConnTimeout   = 30 * time.Second
	defaultMaxMatchBytes     = 8 << 20
	defaultMaxTelemetryBytes = 128 << 20
	userAgentHeader          = "kybg-pubgapi/1"
	jsonAPIAcceptHeader      = "application/vnd.api+json"
)

var (
	// ErrInvalidArgument indicates a nil context or output writer.
	ErrInvalidArgument = errors.New("pubgapi: invalid arguments")
	// ErrInvalidMatchID indicates the supplied match ID is not a valid UUID.
	ErrInvalidMatchID = errors.New("pubgapi: invalid match id")
	// ErrMatchNotFound indicates the match or telemetry asset does not exist.
	ErrMatchNotFound = errors.New("pubgapi: match not found")
	// ErrRateLimited indicates the upstream endpoint rejected the request with HTTP 429.
	ErrRateLimited = errors.New("pubgapi: rate limited")
	// ErrInvalidResponse indicates malformed or mismatched match metadata.
	ErrInvalidResponse = errors.New("pubgapi: invalid match metadata")
	// ErrUntrustedURL indicates an asset URL or redirect violated host or HTTPS rules.
	ErrUntrustedURL = errors.New("pubgapi: untrusted telemetry url")
	// ErrResponseTooLarge indicates an upstream response exceeded configured byte limits.
	ErrResponseTooLarge = errors.New("pubgapi: response too large")
	// ErrRequestFailed indicates an upstream transport or HTTP failure.
	ErrRequestFailed = errors.New("pubgapi: upstream request failed")
	// ErrWriteFailed indicates writing streamed telemetry bytes to output failed.
	ErrWriteFailed = errors.New("pubgapi: failed to write telemetry")

	errRedirectBlocked = errors.New("redirect blocked")
)

type client struct {
	baseURL               string
	allowedTelemetryHosts map[string]struct{}
	allowTestHostPort     bool
	httpClient            *http.Client
	requestTimeout        time.Duration
	maxMatchBytes         int64
	maxTelemetryBytes     int64
}

var productionClient = newDefaultClient()

func newDefaultClient() *client {
	transport := &http.Transport{
		DialContext: (&net.Dialer{
			Timeout:   defaultDialTimeout,
			KeepAlive: defaultIdleConnTimeout,
		}).DialContext,
		TLSHandshakeTimeout:   defaultTLSTimeout,
		ResponseHeaderTimeout: defaultHeaderTimeout,
		IdleConnTimeout:       defaultIdleConnTimeout,
		ExpectContinueTimeout: time.Second,
		MaxIdleConns:          4,
		ForceAttemptHTTP2:     true,
		TLSClientConfig: &tls.Config{
			MinVersion: tls.VersionTLS12,
		},
	}
	return newClient(
		defaultMatchBaseURL,
		[]string{defaultTelemetryCDNHost},
		false,
		transport,
		defaultRequestTimeout,
		defaultMaxMatchBytes,
		defaultMaxTelemetryBytes,
	)
}

func newClient(
	baseURL string,
	allowedHosts []string,
	allowTestHostPort bool,
	transport http.RoundTripper,
	requestTimeout time.Duration,
	maxMatchBytes int64,
	maxTelemetryBytes int64,
) *client {
	hosts := make(map[string]struct{}, len(allowedHosts))
	for _, host := range allowedHosts {
		hosts[strings.ToLower(host)] = struct{}{}
	}
	return &client{
		baseURL:               strings.TrimRight(baseURL, "/"),
		allowedTelemetryHosts: hosts,
		allowTestHostPort:     allowTestHostPort,
		httpClient: &http.Client{
			Transport: transport,
			CheckRedirect: func(*http.Request, []*http.Request) error {
				return errRedirectBlocked
			},
		},
		requestTimeout:    requestTimeout,
		maxMatchBytes:     maxMatchBytes,
		maxTelemetryBytes: maxTelemetryBytes,
	}
}

// Fetch looks up a Steam match by UUID on the official PUBG API and streams
// its telemetry JSON to output. Callers must discard partial writes on error.
func Fetch(ctx context.Context, matchID string, output io.Writer) error {
	return productionClient.fetch(ctx, matchID, output)
}

func (c *client) fetch(ctx context.Context, matchID string, output io.Writer) error {
	if ctx == nil || output == nil {
		return ErrInvalidArgument
	}
	if err := ctx.Err(); err != nil {
		return err
	}
	canonicalID, err := validateMatchID(matchID)
	if err != nil {
		return err
	}
	if c.requestTimeout > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, c.requestTimeout)
		defer cancel()
	}
	telemetryURL, err := c.lookupTelemetryURL(ctx, canonicalID)
	if err != nil {
		return err
	}
	return c.streamTelemetry(ctx, telemetryURL, output)
}

func (c *client) lookupTelemetryURL(ctx context.Context, matchID string) (string, error) {
	body, err := c.fetchMatchDocumentBytes(ctx, matchID)
	if err != nil {
		return "", err
	}
	rawURL, err := extractTelemetryURL(body, matchID)
	if err != nil {
		return "", err
	}
	parsed, err := validateTelemetryURL(rawURL, c.allowedTelemetryHosts, c.allowTestHostPort)
	if err != nil {
		return "", err
	}
	return parsed.String(), nil
}

func (c *client) fetchMatchDocumentBytes(ctx context.Context, matchID string) ([]byte, error) {
	matchURL := c.baseURL + "/shards/" + officialShard + "/matches/" + matchID
	resp, err := c.doGet(ctx, matchURL)
	if err != nil {
		return nil, err
	}
	defer closeBody(resp.Body)

	if err := checkHTTPStatus(resp.StatusCode); err != nil {
		return nil, err
	}
	if resp.ContentLength > c.maxMatchBytes+wireOverheadBytes {
		return nil, ErrResponseTooLarge
	}
	var body bytes.Buffer
	if err := copyDecodedStream(ctx, resp.Body, c.maxMatchBytes, &body); err != nil {
		return nil, err
	}
	return body.Bytes(), nil
}

func (c *client) streamTelemetry(ctx context.Context, telemetryURL string, output io.Writer) error {
	resp, err := c.doGet(ctx, telemetryURL)
	if err != nil {
		return err
	}
	defer closeBody(resp.Body)

	if err := checkHTTPStatus(resp.StatusCode); err != nil {
		return err
	}
	if resp.ContentLength > c.maxTelemetryBytes+wireOverheadBytes {
		return ErrResponseTooLarge
	}
	if resp.ContentLength == 0 {
		return ErrInvalidResponse
	}
	return copyDecodedStream(ctx, resp.Body, c.maxTelemetryBytes, output)
}

func (c *client) doGet(ctx context.Context, targetURL string) (*http.Response, error) {
	return c.doGetWithBearer(ctx, targetURL, "")
}

func (c *client) doGetWithBearer(ctx context.Context, targetURL, apiKey string) (*http.Response, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, targetURL, nil)
	if err != nil {
		return nil, ErrRequestFailed
	}
	req.Header.Set("Accept", jsonAPIAcceptHeader)
	req.Header.Set("User-Agent", userAgentHeader)
	if apiKey != "" {
		req.Header.Set("Authorization", "Bearer "+apiKey)
	}

	resp, err := c.httpClient.Do(req)
	if err != nil {
		if resp != nil && resp.Body != nil {
			closeBody(resp.Body)
		}
		return nil, sanitizeHTTPError(ctx, err, ErrRequestFailed)
	}
	return resp, nil
}

func checkHTTPStatus(statusCode int) error {
	switch statusCode {
	case http.StatusOK:
		return nil
	case http.StatusNotFound:
		return ErrMatchNotFound
	case http.StatusTooManyRequests:
		return ErrRateLimited
	default:
		return ErrRequestFailed
	}
}

type checkedWriter struct {
	w io.Writer
}

func (cw *checkedWriter) Write(p []byte) (int, error) {
	n, err := cw.w.Write(p)
	if err != nil {
		return n, &writerError{err: err}
	}
	return n, nil
}

type writerError struct {
	err error
}

func (e *writerError) Error() string { return e.err.Error() }

func closeBody(body io.ReadCloser) {
	if body != nil {
		_ = body.Close()
	}
}
