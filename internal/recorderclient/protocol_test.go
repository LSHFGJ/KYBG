package recorderclient

import (
	"bytes"
	"encoding/binary"
	"encoding/json"
	"errors"
	"io"
	"net"
	"os"
	"strings"
	"testing"
)

func frame(body string) []byte {
	b := make([]byte, 4+len(body))
	binary.LittleEndian.PutUint32(b, uint32(len(body)))
	copy(b[4:], body)
	return b
}

func TestReadResponse(t *testing.T) {
	cases := []struct {
		name, body, method string
		wantErr            bool
	}{
		{"hello", `{"version":1,"id":"a","result":{"major":1,"minor":0,"capabilities":["status"],"extra":true}}`, "hello", false},
		{"status null", `{"version":1,"id":"a","result":{"state":"idle","sessionId":null}}`, "status", false},
		{"status string", `{"version":1,"id":"a","result":{"state":"idle","sessionId":"s"}}`, "status", false},
		{"wrong id", `{"version":1,"id":"b","result":{"state":"idle","sessionId":null}}`, "status", true},
		{"wrong version", `{"version":2,"id":"a","result":{"state":"idle","sessionId":null}}`, "status", true},
		{"missing session", `{"version":1,"id":"a","result":{"state":"idle"}}`, "status", true},
		{"null capabilities", `{"version":1,"id":"a","result":{"major":1,"minor":0,"capabilities":null}}`, "hello", true},
		{"null capability", `{"version":1,"id":"a","result":{"major":1,"minor":0,"capabilities":[null]}}`, "hello", true},
		{"two outcomes", `{"version":1,"id":"a","result":{},"error":{}}`, "hello", true},
		{"invalid utf8", "\xff", "hello", true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			var result any = &HelloResult{}
			if tc.method == "status" {
				result = &StatusResult{}
			}
			err := readResponse(bytes.NewReader(frame(tc.body)), "a", responseTarget{tc.method, result})
			if (err != nil) != tc.wantErr {
				t.Fatalf("error = %v, want error %v", err, tc.wantErr)
			}
		})
	}
}

func TestFramingErrors(t *testing.T) {
	for _, data := range [][]byte{{0, 0, 0, 0}, {1, 0, 1, 0}, {2, 0, 0, 0, '{'}, {1, 0}} {
		if err := readResponse(bytes.NewReader(data), "a", responseTarget{"hello", &HelloResult{}}); err == nil {
			t.Fatalf("accepted frame %v", data)
		}
	}
}

func TestRemoteError(t *testing.T) {
	err := readResponse(bytes.NewReader(frame(`{"version":1,"id":"a","error":{"code":"unknown_method","message":"Unknown method"}}`)), "a", responseTarget{"hello", &HelloResult{}})
	var remote *RemoteError
	if !errors.As(err, &remote) || remote.Code != "unknown_method" {
		t.Fatalf("unexpected error: %v", err)
	}
}

func TestExchange(t *testing.T) {
	client, server := net.Pipe()
	defer func() { _ = client.Close() }()
	defer func() { _ = server.Close() }()
	done := make(chan error, 1)
	go func() { done <- serveTestStatus(server) }()
	var result StatusResult
	if err := exchange(client, responseTarget{"status", &result}); err != nil {
		t.Fatal(err)
	}
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	if result.State != "idle" || result.SessionID != nil {
		t.Fatalf("unexpected result: %+v", result)
	}
}

func serveTestStatus(server net.Conn) error {
	var h [4]byte
	if _, err := io.ReadFull(server, h[:]); err != nil {
		return err
	}
	body := make([]byte, binary.LittleEndian.Uint32(h[:]))
	if _, err := io.ReadFull(server, body); err != nil {
		return err
	}
	var request struct {
		Version int    `json:"version"`
		ID      string `json:"id"`
		Method  string `json:"method"`
	}
	if err := json.Unmarshal(body, &request); err != nil {
		return err
	}
	if request.Version != 1 || len(request.ID) != 32 || request.Method != "status" {
		return errors.New("invalid request")
	}
	response := `{"version":1,"id":"` + request.ID + `","result":{"state":"idle","sessionId":null}}`
	_, err := server.Write(frame(response))
	return err
}

func TestValidLeaf(t *testing.T) {
	for _, name := range []string{"", ".", "..", `a\b`, "a/b", strings.Repeat("x", 129)} {
		if ValidPipeName(name) {
			t.Fatalf("accepted %q", name)
		}
	}
	if !ValidPipeName(strings.Repeat("x", 128)) {
		t.Fatal("rejected maximum leaf")
	}
	if ValidPipeName("é") {
		t.Fatal("accepted non-ASCII leaf")
	}
	if !ValidPipeName("synthetic-1") {
		t.Fatal("rejected SID leaf")
	}
}

func TestSharedResponseExamples(t *testing.T) {
	data, err := os.ReadFile("../../contracts/ipc/v1/examples.json")
	if err != nil {
		t.Fatal(err)
	}
	var examples struct {
		Responses []struct {
			Valid bool            `json:"valid"`
			Value json.RawMessage `json:"value"`
		} `json:"responses"`
	}
	if err := json.Unmarshal(data, &examples); err != nil {
		t.Fatal(err)
	}
	if len(examples.Responses) == 0 {
		t.Fatal("missing response examples")
	}
	for i, example := range examples.Responses {
		_, err := decodeResponse(example.Value)
		if (err == nil) != example.Valid {
			t.Errorf("example %d: error = %v, valid = %v", i, err, example.Valid)
		}
	}
}

func TestResponseContractBoundaries(t *testing.T) {
	cases := []struct {
		name, body string
		valid      bool
	}{
		{"major", `{"version":1,"id":"a","result":{"major":2,"minor":0,"capabilities":[]}}`, false},
		{"minor", `{"version":1,"id":"a","result":{"major":1,"minor":-1,"capabilities":[]}}`, false},
		{"minor extension", `{"version":1,"id":"a","result":{"major":1,"minor":2,"capabilities":[]}}`, true},
		{"duplicate capabilities", `{"version":1,"id":"a","result":{"major":1,"minor":0,"capabilities":["status","status"]}}`, false},
		{"session empty", `{"version":1,"id":"a","result":{"state":"idle","sessionId":""}}`, false},
		{"session invalid", `{"version":1,"id":"a","result":{"state":"idle","sessionId":"a/b"}}`, false},
		{"session max", `{"version":1,"id":"a","result":{"state":"idle","sessionId":"` + strings.Repeat("a", 64) + `"}}`, true},
		{"session too long", `{"version":1,"id":"a","result":{"state":"idle","sessionId":"` + strings.Repeat("a", 65) + `"}}`, false},
		{"id invalid", `{"version":1,"id":"a/b","error":{"code":"future","message":"error"}}`, false},
		{"both result shapes", `{"version":1,"id":"a","result":{"major":1,"minor":0,"capabilities":[],"state":"idle","sessionId":null}}`, false},
		{"empty error code", `{"version":1,"id":"a","error":{"code":"","message":"error"}}`, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			_, err := decodeResponse([]byte(tc.body))
			if (err == nil) != tc.valid {
				t.Fatalf("error = %v, valid = %v", err, tc.valid)
			}
		})
	}
}

func TestRemoteErrorExtensionsAndCorrelation(t *testing.T) {
	for _, code := range []string{"invalid_request", "future_code"} {
		body := `{"version":1,"id":"a","error":{"code":"` + code + `","message":"error"}}`
		err := readResponse(bytes.NewReader(frame(body)), "a", responseTarget{"hello", &HelloResult{}})
		var remote *RemoteError
		if !errors.As(err, &remote) || remote.Code != code {
			t.Fatalf("code %q: %v", code, err)
		}
	}
	for _, id := range []string{`null`, `"other"`} {
		body := `{"version":1,"id":` + id + `,"error":{"code":"invalid_request","message":"error"}}`
		err := readResponse(bytes.NewReader(frame(body)), "a", responseTarget{"hello", &HelloResult{}})
		var remote *RemoteError
		if err == nil || errors.As(err, &remote) {
			t.Fatalf("id %s: %v", id, err)
		}
	}
}

func TestSharedExampleMutations(t *testing.T) {
	data, err := os.ReadFile("../../contracts/ipc/v1/examples.json")
	if err != nil {
		t.Fatal(err)
	}
	var examples struct {
		Responses []struct {
			Valid bool           `json:"valid"`
			Value map[string]any `json:"value"`
		} `json:"responses"`
	}
	if err := json.Unmarshal(data, &examples); err != nil {
		t.Fatal(err)
	}
	for i, example := range examples.Responses {
		if !example.Valid {
			continue
		}
		for _, field := range []string{"version", "id", "union"} {
			value := mutateExample(example.Value, field)
			body, err := json.Marshal(value)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := decodeResponse(body); err == nil {
				t.Errorf("example %d accepted %s mutation", i, field)
			}
		}
	}
}

func mutateExample(original map[string]any, field string) map[string]any {
	value := make(map[string]any)
	for key, item := range original {
		value[key] = item
	}
	switch field {
	case "version":
		value["version"] = 2
	case "id":
		value["id"] = "invalid/id"
	case "union":
		value["result"] = map[string]any{"state": "idle", "sessionId": nil}
		value["error"] = map[string]any{"code": "invalid_request", "message": "error"}
	}
	return value
}
