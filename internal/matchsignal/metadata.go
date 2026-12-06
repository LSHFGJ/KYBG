package matchsignal

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"io"
	"os"
)

const maxMetadataSize = 1 << 20

type metadata struct {
	live       *bool
	incomplete *bool
	length     float64
	mode       string
	mapName    string
}

type labels struct {
	Mode    string
	MapName string
}

type replayMetadata struct {
	Live       *bool           `json:"bIsLive"`
	Incomplete json.RawMessage `json:"bIncomplete"`
	Length     float64         `json:"LengthInMS"`
	Friendly   string          `json:"FriendlyName"`
	Mode       string          `json:"Mode"`
	MapName    string          `json:"MapName"`
	Metadata   labels          `json:"Metadata"`
}

func readMetadata(path string, before os.FileInfo) (metadata, bool) {
	data, ok := readStable(path, before)
	if !ok {
		return metadata{}, false
	}
	payload, ok := jsonPayload(data)
	if !ok {
		return metadata{}, false
	}
	var outer replayMetadata
	if json.NewDecoder(bytes.NewReader(payload)).Decode(&outer) != nil || outer.Live == nil {
		return metadata{}, false
	}
	incomplete, ok := optionalBool(outer.Incomplete)
	if !ok {
		return metadata{}, false
	}
	values := resolveLabels(outer)
	return metadata{live: outer.Live, incomplete: incomplete, length: outer.Length,
		mode: values.Mode, mapName: values.MapName}, true
}

func readStable(path string, before os.FileInfo) ([]byte, bool) {
	file, err := os.Open(path)
	if err != nil {
		return nil, false
	}
	data, readErr := io.ReadAll(io.LimitReader(file, maxMetadataSize+1))
	after, statErr := file.Stat()
	closeErr := file.Close()
	if readErr != nil || statErr != nil || closeErr != nil || len(data) > maxMetadataSize {
		return nil, false
	}
	return data, before.Size() == after.Size() && before.ModTime().Equal(after.ModTime())
}

func jsonPayload(data []byte) ([]byte, bool) {
	start := bytes.IndexByte(data, '{')
	if start < 0 {
		return nil, false
	}
	payload := data[start:]
	if start != 4 {
		return payload, true
	}
	length := uint64(binary.LittleEndian.Uint32(data[:4]))
	if length == 0 || length > uint64(len(payload)) {
		return nil, false
	}
	return payload[:int(length)], true
}

func optionalBool(raw json.RawMessage) (*bool, bool) {
	if len(raw) == 0 {
		return nil, true
	}
	var value *bool
	if json.Unmarshal(raw, &value) != nil || value == nil {
		return nil, false
	}
	return value, true
}

func resolveLabels(outer replayMetadata) labels {
	result := labels{Mode: outer.Mode, MapName: outer.MapName}
	var friendly labels
	_ = json.Unmarshal([]byte(outer.Friendly), &friendly)
	if result.Mode == "" {
		result.Mode = outer.Metadata.Mode
		if result.Mode == "" {
			result.Mode = friendly.Mode
		}
	}
	if result.MapName == "" {
		result.MapName = outer.Metadata.MapName
		if result.MapName == "" {
			result.MapName = friendly.MapName
		}
	}
	return result
}
