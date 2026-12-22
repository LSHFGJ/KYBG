package pubgtelemetry

import (
	"bytes"
	"encoding/json"
	"encoding/json/jsontext"
	jsonv2 "encoding/json/v2"
	"errors"
	"fmt"
	"io"
	"strings"
	"time"
)

const (
	eventMatchDefinition  = "LogMatchDefinition"
	eventMatchStart       = "LogMatchStart"
	eventMatchEnd         = "LogMatchEnd"
	eventParachuteLanding = "LogParachuteLanding"
	eventMakeGroggy       = "LogPlayerMakeGroggy"
	eventPlayerKill       = "LogPlayerKill"
	eventPlayerKillV2     = "LogPlayerKillV2"
)

func isMatchEvent(kind string) bool {
	switch kind {
	case eventMatchDefinition, eventMatchStart, eventMatchEnd, eventParachuteLanding, eventMakeGroggy, eventPlayerKill, eventPlayerKillV2:
		return true
	default:
		return false
	}
}

func isTypeKey(key string) bool {
	return len(key) == 2 && key[0] == '_' && (key[1] == 'T' || key[1] == 't')
}

func extractEventType(raw []byte) (string, error) {
	dec := jsontext.NewDecoder(bytes.NewReader(raw))
	if tok, err := dec.ReadToken(); err != nil || tok.Kind() != '{' {
		return "", errors.New("telemetry element must be a JSON object")
	}
	var eventType string
	for dec.PeekKind() != '}' {
		key, err := dec.ReadToken()
		if err != nil {
			return "", fmt.Errorf("decode telemetry envelope: %w", err)
		}
		if err := readEnvelopeValue(dec, key.String(), &eventType); err != nil {
			return "", err
		}
	}
	if _, err := dec.ReadToken(); err != nil {
		return "", fmt.Errorf("decode telemetry envelope: %w", err)
	}
	if _, err := dec.ReadToken(); err != io.EOF {
		return "", errors.New("unexpected trailing data in telemetry event")
	}
	if strings.TrimSpace(eventType) == "" {
		return "", errors.New("telemetry event missing _T type")
	}
	return eventType, nil
}

func readEnvelopeValue(dec *jsontext.Decoder, key string, eventType *string) error {
	if !isTypeKey(key) {
		if err := dec.SkipValue(); err != nil {
			return fmt.Errorf("decode telemetry envelope: %w", err)
		}
		return nil
	}
	if dec.PeekKind() == 'n' {
		return dec.SkipValue()
	}
	val, err := dec.ReadToken()
	if err != nil || val.Kind() != '"' {
		return errors.New("decode telemetry envelope: _T must be a string")
	}
	*eventType = val.String()
	return nil
}

type rawCharacter struct {
	AccountID string `json:"accountId"`
	Name      string `json:"name"`
}

type rawCharacterEntry struct {
	Character json.RawMessage `json:"character"`
	AccountID string          `json:"accountId"`
	Name      string          `json:"name"`
}

type rawMatchDefinition struct {
	At      string          `json:"_D"`
	MatchID json.RawMessage `json:"MatchId"`
}

type rawMatchStart struct {
	At         string              `json:"_D"`
	MapName    string              `json:"mapName"`
	Characters []rawCharacterEntry `json:"characters"`
}

type rawMatchEnd struct {
	At         string              `json:"_D"`
	Characters []rawCharacterEntry `json:"characters"`
}

type rawParachuteLanding struct {
	At        string        `json:"_D"`
	Character *rawCharacter `json:"character"`
}

type rawMakeGroggy struct {
	At       string        `json:"_D"`
	Attacker *rawCharacter `json:"attacker"`
	Victim   *rawCharacter `json:"victim"`
}

type rawPlayerKill struct {
	At        string        `json:"_D"`
	Killer    *rawCharacter `json:"killer"`
	Victim    *rawCharacter `json:"victim"`
	Assistant *rawCharacter `json:"assistant"`
}

type rawPlayerKillV2 struct {
	At        string        `json:"_D"`
	Killer    *rawCharacter `json:"killer"`
	Victim    *rawCharacter `json:"victim"`
	DBNOMaker *rawCharacter `json:"dBNOMaker"`
	Finisher  *rawCharacter `json:"finisher"`
}

func parseTimestamp(raw string) (time.Time, error) {
	if raw == "" || strings.TrimSpace(raw) != raw {
		return time.Time{}, errors.New("telemetry timestamp must be non-empty RFC3339Nano")
	}
	parsed, err := time.Parse(time.RFC3339Nano, raw)
	if err != nil {
		return time.Time{}, fmt.Errorf("invalid telemetry timestamp %q: %w", raw, err)
	}
	return parsed.UTC(), nil
}

func requiredPlayer(ch *rawCharacter, role string) (Player, error) {
	if ch == nil {
		return Player{}, fmt.Errorf("missing required %s character", role)
	}
	if strings.TrimSpace(ch.AccountID) == "" || strings.TrimSpace(ch.Name) == "" {
		return Player{}, fmt.Errorf("malformed %s character: accountId and name must be non-empty", role)
	}
	return Player{ID: ch.AccountID, Name: ch.Name}, nil
}

func optionalPlayer(ch *rawCharacter, role string) (Player, error) {
	if ch == nil || (ch.AccountID == "" && ch.Name == "") {
		return Player{}, nil
	}
	if strings.TrimSpace(ch.AccountID) == "" || strings.TrimSpace(ch.Name) == "" {
		return Player{}, fmt.Errorf("malformed optional %s character", role)
	}
	return Player{ID: ch.AccountID, Name: ch.Name}, nil
}

func extractCharacterEntry(entry rawCharacterEntry) (Player, error) {
	if len(entry.Character) > 0 {
		trimmed := bytes.TrimSpace(entry.Character)
		if len(trimmed) == 0 || bytes.Equal(trimmed, []byte("null")) || trimmed[0] != '{' {
			return Player{}, errors.New("malformed character wrapper entry")
		}
		var ch rawCharacter
		if err := json.Unmarshal(trimmed, &ch); err != nil {
			return Player{}, fmt.Errorf("decode wrapped character: %w", err)
		}
		return requiredPlayer(&ch, "roster")
	}
	return requiredPlayer(&rawCharacter{AccountID: entry.AccountID, Name: entry.Name}, "roster")
}

func decodeEvent[T any](raw []byte) (T, error) {
	var event T
	if err := jsonv2.Unmarshal(raw, &event, jsonv2.MatchCaseInsensitiveNames(true)); err != nil {
		return event, err
	}
	return event, nil
}

func decodeOptionalString(raw json.RawMessage, field string) (string, error) {
	if len(raw) == 0 {
		return "", nil
	}
	trimmed := bytes.TrimSpace(raw)
	if bytes.Equal(trimmed, []byte("null")) {
		return "", fmt.Errorf("malformed %s: must be a string", field)
	}
	var value string
	if err := json.Unmarshal(trimmed, &value); err != nil {
		return "", fmt.Errorf("malformed %s: %w", field, err)
	}
	if value != "" && strings.TrimSpace(value) == "" {
		return "", fmt.Errorf("malformed %s: must not be whitespace-only", field)
	}
	return value, nil
}
