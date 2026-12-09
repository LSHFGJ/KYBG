package pubgapi

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/url"
	"strings"
)

var (
	// ErrPlayerNotFound indicates the requested Steam player does not exist.
	ErrPlayerNotFound = errors.New("pubgapi: player not found")
	// ErrPlayerUnauthorized indicates the PUBG API key is missing or rejected.
	ErrPlayerUnauthorized = errors.New("pubgapi: player lookup unauthorized")
)

type playerDocument struct {
	Data []playerResource `json:"data"`
}

type playerResource struct {
	Type       string           `json:"type"`
	ID         string           `json:"id"`
	Attributes playerAttributes `json:"attributes"`
}

type playerAttributes struct {
	Name    string `json:"name"`
	ShardID string `json:"shardId"`
}

// LookupSteamPlayer looks up a Steam player by nickname on the official PUBG
// Players endpoint using the supplied API key and returns the canonical name.
func LookupSteamPlayer(ctx context.Context, apiKey, nickname string) (canonicalName string, err error) {
	return productionClient.lookupSteamPlayer(ctx, apiKey, nickname)
}

func (c *client) lookupSteamPlayer(ctx context.Context, apiKey, nickname string) (string, error) {
	nickname = strings.TrimSpace(nickname)
	if ctx == nil || nickname == "" {
		return "", ErrInvalidArgument
	}
	if err := ctx.Err(); err != nil {
		return "", err
	}
	apiKey = strings.TrimSpace(apiKey)
	if apiKey == "" {
		return "", ErrPlayerUnauthorized
	}
	if c.requestTimeout > 0 {
		var cancel context.CancelFunc
		ctx, cancel = context.WithTimeout(ctx, c.requestTimeout)
		defer cancel()
	}

	targetURL, err := buildPlayerLookupURL(c.baseURL, nickname)
	if err != nil {
		return "", err
	}
	body, err := c.fetchPlayerDocumentBytes(ctx, targetURL, apiKey)
	if err != nil {
		return "", err
	}
	return parsePlayerLookupResponse(body, nickname)
}

func buildPlayerLookupURL(baseURL, nickname string) (string, error) {
	endpoint, err := url.Parse(baseURL + "/shards/" + officialShard + "/players")
	if err != nil {
		return "", ErrRequestFailed
	}
	query := url.Values{}
	query.Set("filter[playerNames]", nickname)
	endpoint.RawQuery = query.Encode()
	return endpoint.String(), nil
}

func (c *client) fetchPlayerDocumentBytes(ctx context.Context, targetURL, apiKey string) ([]byte, error) {
	resp, err := c.doGetWithBearer(ctx, targetURL, apiKey)
	if err != nil {
		return nil, err
	}
	defer closeBody(resp.Body)

	if err := checkPlayerHTTPStatus(resp.StatusCode); err != nil {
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

func checkPlayerHTTPStatus(statusCode int) error {
	switch statusCode {
	case http.StatusOK:
		return nil
	case http.StatusUnauthorized, http.StatusForbidden:
		return ErrPlayerUnauthorized
	case http.StatusNotFound:
		return ErrPlayerNotFound
	case http.StatusTooManyRequests:
		return ErrRateLimited
	default:
		return ErrRequestFailed
	}
}

func parsePlayerLookupResponse(body []byte, expectedNickname string) (string, error) {
	var doc playerDocument
	if err := json.Unmarshal(body, &doc); err != nil {
		return "", ErrInvalidResponse
	}
	if doc.Data == nil {
		return "", ErrInvalidResponse
	}
	if len(doc.Data) == 0 {
		return "", ErrPlayerNotFound
	}
	if len(doc.Data) != 1 {
		return "", ErrInvalidResponse
	}
	item := doc.Data[0]
	if err := validatePlayerResource(item, expectedNickname); err != nil {
		return "", err
	}
	return item.Attributes.Name, nil
}

func validatePlayerResource(item playerResource, expectedNickname string) error {
	if item.Type != "player" || strings.TrimSpace(item.ID) == "" {
		return ErrInvalidResponse
	}
	if item.Attributes.ShardID != "" && item.Attributes.ShardID != officialShard {
		return ErrInvalidResponse
	}
	if item.Attributes.Name == "" || !strings.EqualFold(item.Attributes.Name, expectedNickname) {
		return ErrInvalidResponse
	}
	return nil
}
