package gamewindow

import (
	"io"
	"os"
	"strings"
)

const maxManifestBytes = 1 << 20

func isSteamGameExecutable(exe string) bool {
	return isSteamGameExecutableWith(exe, readManifest)
}

func isSteamGameExecutableWith(exe string, read func(string) ([]byte, error)) bool {
	manifest, install, ok := steamManifestPath(exe)
	if !ok {
		return false
	}
	data, err := read(manifest)
	return err == nil && len(data) <= maxManifestBytes && matchesManifest(string(data), install)
}

func readManifest(path string) ([]byte, error) {
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer func() { _ = file.Close() }()
	return io.ReadAll(io.LimitReader(file, maxManifestBytes+1))
}

func steamManifestPath(exe string) (string, string, bool) {
	value := strings.ReplaceAll(exe, `\`, "/")
	if !absoluteLibraryPath(value) {
		return "", "", false
	}
	parts := strings.Split(value, "/")
	for _, part := range parts {
		if part == "." || part == ".." {
			return "", "", false
		}
	}
	n := len(parts)
	if n < 8 || !validGamePathParts(parts) {
		return "", "", false
	}
	return strings.Join(parts[:n-6], "/") + "/appmanifest_578080.acf", parts[n-5], true
}

func absoluteLibraryPath(value string) bool {
	if strings.HasPrefix(value, "//") {
		parts := strings.Split(value, "/")
		return len(parts) >= 4 && parts[2] != "" && parts[3] != "" && parts[2] != "?" && parts[2] != "."
	}
	return strings.HasPrefix(value, "/") || len(value) >= 3 && value[1:3] == ":/"
}

func validGamePathParts(parts []string) bool {
	n := len(parts)
	return strings.EqualFold(strings.Join(parts[n-4:], "/"), strings.TrimPrefix(expectedExeSuffix, "/")) &&
		strings.EqualFold(parts[n-7], "steamapps") && strings.EqualFold(parts[n-6], "common") && parts[n-5] != ""
}

type manifestToken struct {
	text string
	kind byte
}

type manifestLexer struct {
	source string
	offset int
}

type manifestValues struct {
	appid, directory string
	seenID, seenDir  bool
}

func (v *manifestValues) add(key, value string) bool {
	switch {
	case strings.EqualFold(key, "appid"):
		if v.seenID {
			return false
		}
		v.seenID, v.appid = true, value
	case strings.EqualFold(key, "installdir"):
		if v.seenDir {
			return false
		}
		v.seenDir, v.directory = true, value
	}
	return true
}

func (l *manifestLexer) next() (manifestToken, bool) {
	l.skipSpace()
	if l.offset == len(l.source) {
		return manifestToken{}, false
	}
	c := l.source[l.offset]
	l.offset++
	if c == '{' || c == '}' {
		return manifestToken{kind: c}, true
	}
	if c != '"' {
		return manifestToken{kind: '!'}, true
	}
	return l.quoted(), true
}

func (l *manifestLexer) skipSpace() {
	for l.offset < len(l.source) {
		c := l.source[l.offset]
		if strings.ContainsRune(" \t\r\n", rune(c)) {
			l.offset++
			continue
		}
		if strings.HasPrefix(l.source[l.offset:], "//") {
			for l.offset < len(l.source) && l.source[l.offset] != '\n' {
				l.offset++
			}
			continue
		}
		break
	}
}

func (l *manifestLexer) quoted() manifestToken {
	var text strings.Builder
	for l.offset < len(l.source) {
		c := l.source[l.offset]
		l.offset++
		if c == '"' {
			return manifestToken{text: text.String(), kind: 's'}
		}
		if c == '\\' && l.offset < len(l.source) && (l.source[l.offset] == '\\' || l.source[l.offset] == '"') {
			c = l.source[l.offset]
			l.offset++
		}
		text.WriteByte(c)
	}
	return manifestToken{kind: '!'}
}

func matchesManifest(source, install string) bool {
	lexer := manifestLexer{source: source}
	root, ok := lexer.next()
	if !ok || root.kind != 's' || !strings.EqualFold(root.text, "AppState") {
		return false
	}
	open, ok := lexer.next()
	if !ok || open.kind != '{' {
		return false
	}
	appid, directory, ok := manifestFields(&lexer, 0)
	if !ok || appid != "578080" || !strings.EqualFold(directory, install) {
		return false
	}
	_, more := lexer.next()
	return !more
}

func manifestFields(lexer *manifestLexer, depth int) (string, string, bool) {
	if depth > 16 {
		return "", "", false
	}
	var fields manifestValues
	for {
		key, ok := lexer.next()
		if !ok {
			return "", "", false
		}
		if key.kind == '}' {
			return fields.appid, fields.directory, true
		}
		if key.kind != 's' {
			return "", "", false
		}
		if !manifestEntry(lexer, key.text, depth, &fields) {
			return "", "", false
		}
	}
}

func manifestEntry(lexer *manifestLexer, key string, depth int, fields *manifestValues) bool {
	value, ok := lexer.next()
	if !ok {
		return false
	}
	if value.kind == 's' {
		return fields.add(key, value.text)
	}
	if value.kind != '{' || strings.EqualFold(key, "appid") || strings.EqualFold(key, "installdir") {
		return false
	}
	_, _, ok = manifestFields(lexer, depth+1)
	return ok
}
