// Package pubgmatchid parses and normalizes Steam PUBG match identifiers across
// replay directory names, telemetry logs, and official API match responses.
package pubgmatchid

import "strings"

const (
	replayKeySegmentCount = 12
	replayUserSeparator   = "__USER__"
	canonicalUUIDLength   = 36
)

// FromReplayName parses a Steam PUBG replay directory key (with or without a
// trailing __USER__<opaque> suffix) and returns its canonical lowercase match
// UUID, or "" when raw is empty, synthetic, non-Steam, or malformed.
func FromReplayName(raw string) string {
	base, ok := stripReplayUserSuffix(raw)
	if !ok {
		return ""
	}
	parts := strings.Split(base, ".")
	if !validReplayParts(parts) {
		return ""
	}
	uuid, ok := parseCanonicalUUID(parts[11])
	if !ok {
		return ""
	}
	return uuid
}

// Normalize returns the canonical lowercase Steam match UUID for either a
// standard 8-4-4-4-12 UUID or a valid Steam replay-name string, or "" if raw
// is empty or unsupported.
func Normalize(raw string) string {
	if raw == "" {
		return ""
	}
	if uuid, ok := parseCanonicalUUID(raw); ok {
		return uuid
	}
	return FromReplayName(raw)
}

func stripReplayUserSuffix(raw string) (string, bool) {
	if raw == "" {
		return "", false
	}
	prefix, userSuffix, hasUser := strings.Cut(raw, replayUserSeparator)
	if !hasUser {
		return raw, true
	}
	return prefix, isOpaqueUserSuffix(userSuffix)
}

func validReplayParts(parts []string) bool {
	if len(parts) != replayKeySegmentCount {
		return false
	}
	if parts[0] != "match" || parts[1] != "bro" || parts[4] != "steam" {
		return false
	}
	for _, idx := range []int{2, 3, 5, 6} {
		if !isReplayToken(parts[idx]) {
			return false
		}
	}
	return isReplayDateParts(parts[7], parts[8], parts[9], parts[10])
}

func isOpaqueUserSuffix(s string) bool {
	if s == "" {
		return false
	}
	for i := 0; i < len(s); i++ {
		ch := s[i]
		if ch <= ' ' || ch == 0x7f || ch == '/' || ch == '\\' {
			return false
		}
	}
	return true
}

func isReplayToken(s string) bool {
	if s == "" {
		return false
	}
	for i := 0; i < len(s); i++ {
		if !isReplayTokenChar(s[i]) {
			return false
		}
	}
	return true
}

func isReplayTokenChar(ch byte) bool {
	return (ch >= 'a' && ch <= 'z') ||
		(ch >= 'A' && ch <= 'Z') ||
		(ch >= '0' && ch <= '9') ||
		ch == '-' ||
		ch == '_'
}

func isReplayDateParts(year, month, day, hour string) bool {
	return isDigitsInRange(year, 4, 0, 9999) &&
		isDigitsInRange(month, 2, 1, 12) &&
		isDigitsInRange(day, 2, 1, 31) &&
		isDigitsInRange(hour, 2, 0, 23)
}

func isDigitsInRange(s string, width, minVal, maxVal int) bool {
	if len(s) != width {
		return false
	}
	val := 0
	for i := 0; i < len(s); i++ {
		ch := s[i]
		if ch < '0' || ch > '9' {
			return false
		}
		val = val*10 + int(ch-'0')
	}
	return val >= minVal && val <= maxVal
}

func parseCanonicalUUID(s string) (string, bool) {
	if len(s) != canonicalUUIDLength {
		return "", false
	}
	for i := 0; i < canonicalUUIDLength; i++ {
		if !validUUIDByteAt(i, s[i]) {
			return "", false
		}
	}
	return strings.ToLower(s), true
}

func validUUIDByteAt(idx int, ch byte) bool {
	switch idx {
	case 8, 13, 18, 23:
		return ch == '-'
	default:
		return isHexByte(ch)
	}
}

func isHexByte(ch byte) bool {
	return (ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f') || (ch >= 'A' && ch <= 'F')
}
