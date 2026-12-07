package pubgapi

import (
	"errors"
	"testing"
)

const sampleMatchUUID = "1ad97f85-cf9b-11e7-b84e-0a586460f004"

func TestValidateMatchID(t *testing.T) {
	t.Parallel()

	got, err := validateMatchID("1AD97F85-CF9B-11E7-B84E-0A586460F004")
	if err != nil || got != sampleMatchUUID {
		t.Fatalf("unexpected uppercase UUID result: got=%q err=%v", got, err)
	}

	invalid := []string{
		"",
		"1ad97f85-cf9b-11e7-b84e-0a586460f00",
		"1ad97f85-cf9b-11e7-b84e-0a586460f0045",
		"1ad97f85_cf9b_11e7_b84e_0a586460f004",
		"1ad97f85-cf9b-11e7-b84e-0a586460f00g",
		"{" + sampleMatchUUID + "}",
		" " + sampleMatchUUID,
		"../" + sampleMatchUUID,
		sampleMatchUUID + "?foo=bar",
	}
	for _, input := range invalid {
		if _, err := validateMatchID(input); !errors.Is(err, ErrInvalidMatchID) {
			t.Fatalf("expected ErrInvalidMatchID for %q, got %v", input, err)
		}
	}
}

func TestExtractTelemetryURLValid(t *testing.T) {
	t.Parallel()

	payload := []byte(`{
		"data": {
			"type": "match",
			"id": "1AD97F85-CF9B-11E7-B84E-0A586460F004",
			"attributes": {"shardId": "steam"},
			"relationships": {
				"assets": {"data": [{"type": "asset", "id": "asset-1"}]}
			}
		},
		"included": [
			{"type": "participant", "id": "p-1"},
			{"type": "asset", "id": "unreferenced", "attributes": {"name": "telemetry", "URL": "https://telemetry-cdn.pubg.com/other.json"}},
			{"type": "asset", "id": "asset-1", "attributes": {"name": "telemetry", "URL": "https://telemetry-cdn.pubg.com/pc-krjp/2018/01/01/0/0/1ad97f85-cf9b-11e7-b84e-0a586460f004-telemetry.json"}}
		]
	}`)
	got, err := extractTelemetryURL(payload, sampleMatchUUID)
	if err != nil {
		t.Fatalf("expected valid extraction, got %v", err)
	}
	want := "https://telemetry-cdn.pubg.com/pc-krjp/2018/01/01/0/0/1ad97f85-cf9b-11e7-b84e-0a586460f004-telemetry.json"
	if got != want {
		t.Fatalf("got %q, want %q", got, want)
	}
}

func TestExtractTelemetryURLOfficialSchema(t *testing.T) {
	t.Parallel()

	payload := []byte(`{
		"data": {
			"type": "match",
			"id": "1ad97f85-cf9b-11e7-b84e-0a586460f004",
			"attributes": {
				"createdAt": "2018-01-01T00:00:00Z",
				"duration": 1824,
				"gameMode": "squad-fpp",
				"isCustomMatch": false,
				"mapName": "Erangel_Main",
				"matchType": "official",
				"seasonState": "progress",
				"shardId": "steam",
				"stats": null,
				"tags": null,
				"titleId": "bluehole-pubg"
			},
			"relationships": {
				"rosters": {"data": [{"type": "roster", "id": "roster-1"}]},
				"assets": {"data": [{"type": "asset", "id": "8e3c7b40-cf9b-11e7-b84e-0a586460f004"}]}
			},
			"links": {"self": "https://api.pubg.com/shards/steam/matches/1ad97f85-cf9b-11e7-b84e-0a586460f004"}
		},
		"included": [
			{"type": "participant", "id": "part-1", "attributes": {"actor": "", "shardId": "steam", "stats": {"kills": 2}}},
			{"type": "roster", "id": "roster-1", "attributes": {"shardId": "steam", "won": "false"}, "relationships": {"participants": {"data": [{"type": "participant", "id": "part-1"}]}}},
			{"type": "asset", "id": "8e3c7b40-cf9b-11e7-b84e-0a586460f004", "attributes": {"URL": "https://telemetry-cdn.pubg.com/bluehole-pubg/steam/2018/01/01/00/00/8e3c7b40-cf9b-11e7-b84e-0a586460f004-telemetry.json", "createdAt": "2018-01-01T00:30:00Z", "description": "", "name": "telemetry"}}
		],
		"links": {"self": "https://api.pubg.com/shards/steam/matches/1ad97f85-cf9b-11e7-b84e-0a586460f004"},
		"meta": {}
	}`)
	got, err := extractTelemetryURL(payload, sampleMatchUUID)
	if err != nil {
		t.Fatalf("expected valid extraction for official schema, got %v", err)
	}
	want := "https://telemetry-cdn.pubg.com/bluehole-pubg/steam/2018/01/01/00/00/8e3c7b40-cf9b-11e7-b84e-0a586460f004-telemetry.json"
	if got != want {
		t.Fatalf("got %q, want %q", got, want)
	}
}

func TestExtractTelemetryURLRejectsInvalid(t *testing.T) {
	t.Parallel()

	cases := map[string]string{
		"bad json":           `{`,
		"wrong id":           `{"data":{"type":"match","id":"2ad97f85-cf9b-11e7-b84e-0a586460f004","relationships":{"assets":{"data":[{"type":"asset","id":"a1"}]}}},"included":[{"type":"asset","id":"a1","attributes":{"URL":"https://telemetry-cdn.pubg.com/a.json"}}]}`,
		"wrong type":         `{"data":{"type":"player","id":"` + sampleMatchUUID + `","relationships":{"assets":{"data":[{"type":"asset","id":"a1"}]}}},"included":[{"type":"asset","id":"a1","attributes":{"URL":"https://telemetry-cdn.pubg.com/a.json"}}]}`,
		"wrong shard":        `{"data":{"type":"match","id":"` + sampleMatchUUID + `","attributes":{"shardId":"kakao"},"relationships":{"assets":{"data":[{"type":"asset","id":"a1"}]}}},"included":[{"type":"asset","id":"a1","attributes":{"URL":"https://telemetry-cdn.pubg.com/a.json"}}]}`,
		"missing asset rel":  `{"data":{"type":"match","id":"` + sampleMatchUUID + `","relationships":{"assets":{"data":[]}}},"included":[]}`,
		"dup rel id":         `{"data":{"type":"match","id":"` + sampleMatchUUID + `","relationships":{"assets":{"data":[{"type":"asset","id":"a1"},{"type":"asset","id":"a1"}]}}},"included":[{"type":"asset","id":"a1","attributes":{"URL":"https://telemetry-cdn.pubg.com/a.json"}}]}`,
		"multiple telemetry": `{"data":{"type":"match","id":"` + sampleMatchUUID + `","relationships":{"assets":{"data":[{"type":"asset","id":"a1"},{"type":"asset","id":"a2"}]}}},"included":[{"type":"asset","id":"a1","attributes":{"name":"telemetry","URL":"https://telemetry-cdn.pubg.com/a.json"}},{"type":"asset","id":"a2","attributes":{"name":"telemetry","URL":"https://telemetry-cdn.pubg.com/b.json"}}]}`,
		"non telemetry name": `{"data":{"type":"match","id":"` + sampleMatchUUID + `","relationships":{"assets":{"data":[{"type":"asset","id":"a1"}]}}},"included":[{"type":"asset","id":"a1","attributes":{"name":"replay","URL":"https://telemetry-cdn.pubg.com/a.json"}}]}`,
		"unreferenced only":  `{"data":{"type":"match","id":"` + sampleMatchUUID + `","relationships":{"assets":{"data":[{"type":"asset","id":"a1"}]}}},"included":[{"type":"asset","id":"other","attributes":{"name":"telemetry","URL":"https://telemetry-cdn.pubg.com/a.json"}}]}`,
	}
	for name, body := range cases {
		if _, err := extractTelemetryURL([]byte(body), sampleMatchUUID); !errors.Is(err, ErrInvalidResponse) {
			t.Fatalf("%s: expected ErrInvalidResponse, got %v", name, err)
		}
	}
}

func TestValidateTelemetryURL(t *testing.T) {
	t.Parallel()

	allow := map[string]struct{}{defaultTelemetryCDNHost: {}}
	valid := []string{
		"https://telemetry-cdn.pubg.com/pc-krjp/2018/01/01/0/0/1ad97f85-cf9b-11e7-b84e-0a586460f004-telemetry.json",
		"HTTPS://TELEMETRY-CDN.PUBG.COM/bluehole-pubg/steam/2017/11/20/19/31/asset_telemetry.json",
	}
	for _, raw := range valid {
		if _, err := validateTelemetryURL(raw, allow, false); err != nil {
			t.Fatalf("expected valid URL %q, got %v", raw, err)
		}
	}

	rejected := []string{
		"",
		"http://telemetry-cdn.pubg.com/a.json",
		"https:telemetry-cdn.pubg.com/a.json",
		"https://evil.example/a.json",
		"https://evil.telemetry-cdn.pubg.com/a.json",
		"https://telemetry-cdn.pubg.com.evil.example/a.json",
		"https://api.pubg.com/a.json",
		"https://telemetry-cdn.pubg.com:80/a.json",
		"https://telemetry-cdn.pubg.com:443/a.json",
		"https://telemetry-cdn.pubg.com:8443/a.json",
		"https://telemetry-cdn.pubg.com:/a.json",
		"https://user@telemetry-cdn.pubg.com/a.json",
		"https://user:pass@telemetry-cdn.pubg.com/a.json",
		"https://telemetry-cdn.pubg.com/a.json?token=1",
		"https://telemetry-cdn.pubg.com/a.json?",
		"https://telemetry-cdn.pubg.com/a.json#frag",
		"https://telemetry-cdn.pubg.com/",
		"https://telemetry-cdn.pubg.com",
		" https://telemetry-cdn.pubg.com/a.json",
		"https://telemetry-cdn.pubg.com/a\\b.json",
	}
	for _, raw := range rejected {
		if _, err := validateTelemetryURL(raw, allow, false); !errors.Is(err, ErrUntrustedURL) {
			t.Fatalf("expected ErrUntrustedURL for %q, got %v", raw, err)
		}
	}
}
