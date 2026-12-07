package pubgapi

import (
	"context"
	"encoding/json"
	"errors"
	"net/url"
	"strings"
)

const (
	officialShard = "steam"
	uuidLength    = 36
)

type matchDocument struct {
	Data     matchResource   `json:"data"`
	Included []includedAsset `json:"included"`
}

type matchResource struct {
	Type          string             `json:"type"`
	ID            string             `json:"id"`
	Attributes    matchAttributes    `json:"attributes"`
	Relationships matchRelationships `json:"relationships"`
}

type matchAttributes struct {
	ShardID string `json:"shardId"`
}

type matchRelationships struct {
	Assets assetRelationship `json:"assets"`
}

type assetRelationship struct {
	Data []resourceIdentifier `json:"data"`
}

type resourceIdentifier struct {
	Type string `json:"type"`
	ID   string `json:"id"`
}

type includedAsset struct {
	Type       string          `json:"type"`
	ID         string          `json:"id"`
	Attributes assetAttributes `json:"attributes"`
}

type assetAttributes struct {
	Name string `json:"name"`
	URL  string `json:"URL"`
}

// validateMatchID checks standard 8-4-4-4-12 hex UUID formatting and returns canonical lowercase.
func validateMatchID(matchID string) (string, error) {
	if len(matchID) != uuidLength {
		return "", ErrInvalidMatchID
	}
	for i := 0; i < uuidLength; i++ {
		ch := matchID[i]
		if i == 8 || i == 13 || i == 18 || i == 23 {
			if ch != '-' {
				return "", ErrInvalidMatchID
			}
			continue
		}
		if !isASCIIHex(ch) {
			return "", ErrInvalidMatchID
		}
	}
	return strings.ToLower(matchID), nil
}

func isASCIIHex(ch byte) bool {
	return (ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f') || (ch >= 'A' && ch <= 'F')
}

func extractTelemetryURL(body []byte, expectedMatchID string) (string, error) {
	var doc matchDocument
	if err := json.Unmarshal(body, &doc); err != nil {
		return "", ErrInvalidResponse
	}
	if err := validateMatchResource(doc.Data, expectedMatchID); err != nil {
		return "", err
	}
	referencedIDs, err := collectReferencedAssetIDs(doc.Data.Relationships.Assets.Data)
	if err != nil {
		return "", err
	}
	return resolveUniqueTelemetryURL(doc.Included, referencedIDs)
}

func validateMatchResource(data matchResource, expectedMatchID string) error {
	if data.Type != "match" || !strings.EqualFold(data.ID, expectedMatchID) {
		return ErrInvalidResponse
	}
	if data.Attributes.ShardID != "" && data.Attributes.ShardID != officialShard {
		return ErrInvalidResponse
	}
	return nil
}

func collectReferencedAssetIDs(refs []resourceIdentifier) (map[string]struct{}, error) {
	if len(refs) == 0 {
		return nil, ErrInvalidResponse
	}
	ids := make(map[string]struct{}, len(refs))
	for _, ref := range refs {
		if ref.Type != "asset" || ref.ID == "" {
			return nil, ErrInvalidResponse
		}
		if _, exists := ids[ref.ID]; exists {
			return nil, ErrInvalidResponse
		}
		ids[ref.ID] = struct{}{}
	}
	return ids, nil
}

func resolveUniqueTelemetryURL(included []includedAsset, referencedIDs map[string]struct{}) (string, error) {
	seenIDs := make(map[string]struct{}, len(referencedIDs))
	var telemetryURL string
	telemetryCount := 0
	for _, item := range included {
		if item.Type != "asset" {
			continue
		}
		if _, ok := referencedIDs[item.ID]; !ok {
			continue
		}
		if _, dup := seenIDs[item.ID]; dup {
			return "", ErrInvalidResponse
		}
		seenIDs[item.ID] = struct{}{}
		if item.Attributes.Name != "" && item.Attributes.Name != "telemetry" {
			continue
		}
		telemetryCount++
		telemetryURL = item.Attributes.URL
	}
	if telemetryCount != 1 || telemetryURL == "" {
		return "", ErrInvalidResponse
	}
	return telemetryURL, nil
}

func validateTelemetryURL(rawURL string, allowedHosts map[string]struct{}, allowTestHostPort bool) (*url.URL, error) {
	parsed, err := parseHTTPSURL(rawURL)
	if err != nil {
		return nil, err
	}
	if err := validateTelemetryHost(parsed, allowedHosts, allowTestHostPort); err != nil {
		return nil, err
	}
	if err := validateTelemetryPathAndQuery(parsed); err != nil {
		return nil, err
	}
	return parsed, nil
}

func parseHTTPSURL(rawURL string) (*url.URL, error) {
	if hasUnsafeURLChars(rawURL) {
		return nil, ErrUntrustedURL
	}
	parsed, err := url.Parse(rawURL)
	if err != nil || !parsed.IsAbs() || parsed.Opaque != "" {
		return nil, ErrUntrustedURL
	}
	if parsed.Scheme != "https" || parsed.User != nil {
		return nil, ErrUntrustedURL
	}
	return parsed, nil
}

func validateTelemetryPathAndQuery(parsed *url.URL) error {
	if parsed.RawQuery != "" || parsed.ForceQuery || parsed.Fragment != "" || parsed.RawFragment != "" {
		return ErrUntrustedURL
	}
	if parsed.Path == "" || parsed.Path == "/" || !strings.HasPrefix(parsed.Path, "/") {
		return ErrUntrustedURL
	}
	return nil
}

func hasUnsafeURLChars(rawURL string) bool {
	if rawURL == "" || strings.TrimSpace(rawURL) != rawURL {
		return true
	}
	for i := 0; i < len(rawURL); i++ {
		ch := rawURL[i]
		if ch < 0x20 || ch == 0x7f || ch == '\\' {
			return true
		}
	}
	return false
}

func validateTelemetryHost(parsed *url.URL, allowedHosts map[string]struct{}, allowTestHostPort bool) error {
	if strings.Contains(parsed.Host, "@") {
		return ErrUntrustedURL
	}
	if allowTestHostPort {
		if _, ok := allowedHosts[strings.ToLower(parsed.Host)]; !ok {
			return ErrUntrustedURL
		}
		return nil
	}
	if parsed.Port() != "" || strings.Contains(parsed.Host, ":") {
		return ErrUntrustedURL
	}
	hostname := strings.ToLower(parsed.Hostname())
	if hostname == "" || !strings.EqualFold(parsed.Host, hostname) {
		return ErrUntrustedURL
	}
	if _, ok := allowedHosts[hostname]; !ok {
		return ErrUntrustedURL
	}
	return nil
}

func sanitizeHTTPError(ctx context.Context, err error, fallback error) error {
	if errors.Is(err, errRedirectBlocked) {
		return ErrUntrustedURL
	}
	if ctxErr := ctx.Err(); ctxErr != nil {
		return ctxErr
	}
	if errors.Is(err, context.Canceled) {
		return context.Canceled
	}
	if errors.Is(err, context.DeadlineExceeded) {
		return context.DeadlineExceeded
	}
	return fallback
}
