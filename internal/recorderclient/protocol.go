package recorderclient

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"regexp"
	"unicode/utf8"
)

const maxFrame = 65536

var asciiName = regexp.MustCompile("^[A-Za-z0-9._-]+$")

type response struct {
	ID     *string
	Hello  *HelloResult
	Status *StatusResult
	Error  *RemoteError
}

func writeRequest(w io.Writer, id, method string) error {
	body, err := json.Marshal(struct {
		Version int    `json:"version"`
		ID      string `json:"id"`
		Method  string `json:"method"`
	}{1, id, method})
	if err != nil {
		return err
	}
	frame := make([]byte, 4+len(body))
	binary.LittleEndian.PutUint32(frame, uint32(len(body)))
	copy(frame[4:], body)
	for len(frame) > 0 {
		n, err := w.Write(frame)
		if err != nil {
			return err
		}
		if n == 0 {
			return io.ErrShortWrite
		}
		frame = frame[n:]
	}
	return nil
}

func readResponse(r io.Reader, id string, target responseTarget) error {
	body, err := readFrame(r)
	if err != nil {
		return err
	}
	parsed, err := decodeResponse(body)
	if err != nil {
		return err
	}
	if parsed.ID == nil || *parsed.ID != id {
		return errors.New("response id mismatch")
	}
	if parsed.Error != nil {
		return parsed.Error
	}
	switch {
	case target.method == "hello" && parsed.Hello != nil:
		*target.result.(*HelloResult) = *parsed.Hello
	case target.method == "status" && parsed.Status != nil:
		*target.result.(*StatusResult) = *parsed.Status
	default:
		return errors.New("response does not match method")
	}
	return nil
}

func readFrame(r io.Reader) ([]byte, error) {
	var header [4]byte
	if _, err := io.ReadFull(r, header[:]); err != nil {
		return nil, err
	}
	size := binary.LittleEndian.Uint32(header[:])
	if size == 0 || size > maxFrame {
		return nil, errors.New("invalid frame length")
	}
	body := make([]byte, size)
	if _, err := io.ReadFull(r, body); err != nil {
		return nil, err
	}
	return body, nil
}

func decodeResponse(body []byte) (response, error) {
	var out response
	var fields map[string]json.RawMessage
	if !utf8.Valid(body) || json.Unmarshal(body, &fields) != nil || fields == nil {
		return out, errors.New("invalid response JSON")
	}
	if err := decodeIdentity(fields, &out); err != nil {
		return out, err
	}
	payload, hasResult := fields["result"]
	remote, hasError := fields["error"]
	if hasResult == hasError {
		return out, errors.New("invalid response envelope")
	}
	if hasError {
		out.Error = parseRemoteError(remote)
		if out.Error == nil {
			return out, errors.New("invalid remote error")
		}
		return out, nil
	}
	if out.ID == nil {
		return out, errors.New("result requires id")
	}
	out.Hello = parseHello(payload)
	out.Status = parseStatus(payload)
	if (out.Hello == nil) == (out.Status == nil) {
		return out, errors.New("invalid result union")
	}
	return out, nil
}

func decodeIdentity(fields map[string]json.RawMessage, out *response) error {
	var version int
	id, hasID := fields["id"]
	if json.Unmarshal(fields["version"], &version) != nil || version != 1 || !hasID || json.Unmarshal(id, &out.ID) != nil || (out.ID != nil && !validID(*out.ID)) {
		return errors.New("invalid response version or id")
	}
	return nil
}

func parseRemoteError(raw json.RawMessage) *RemoteError {
	var v struct {
		Code    string `json:"code"`
		Message string `json:"message"`
	}
	if json.Unmarshal(raw, &v) != nil || v.Code == "" || v.Message == "" {
		return nil
	}
	return &RemoteError{Code: v.Code, Message: v.Message}
}

func parseHello(raw json.RawMessage) *HelloResult {
	var v struct {
		Major        *int               `json:"major"`
		Minor        *int               `json:"minor"`
		Capabilities *[]json.RawMessage `json:"capabilities"`
	}
	if json.Unmarshal(raw, &v) != nil || v.Major == nil || *v.Major != 1 || v.Minor == nil || *v.Minor < 0 || v.Capabilities == nil {
		return nil
	}
	caps, ok := parseCapabilities(*v.Capabilities)
	if !ok {
		return nil
	}
	return &HelloResult{Major: *v.Major, Minor: *v.Minor, Capabilities: caps}
}

func parseCapabilities(items []json.RawMessage) ([]string, bool) {
	caps := make([]string, 0, len(items))
	seen := make(map[string]bool)
	for _, item := range items {
		var capability *string
		if json.Unmarshal(item, &capability) != nil || capability == nil || seen[*capability] {
			return nil, false
		}
		seen[*capability] = true
		caps = append(caps, *capability)
	}
	return caps, true
}

func parseStatus(raw json.RawMessage) *StatusResult {
	var fields map[string]json.RawMessage
	if json.Unmarshal(raw, &fields) != nil || fields == nil {
		return nil
	}
	var state string
	session, ok := fields["sessionId"]
	if json.Unmarshal(fields["state"], &state) != nil || state == "" || !ok {
		return nil
	}
	var id *string
	if json.Unmarshal(session, &id) != nil || (id != nil && !validID(*id)) {
		return nil
	}
	return &StatusResult{State: state, SessionID: id}
}

func validID(id string) bool {
	return len(id) <= 64 && asciiName.MatchString(id)
}
