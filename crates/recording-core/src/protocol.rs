use serde_json::{Map, Value, json};

const PROTOCOL_VERSION: u64 = 1;
const MAX_ID_LEN: usize = 64;

fn is_valid_id(id: &str) -> bool {
    !id.is_empty()
        && id.len() <= MAX_ID_LEN
        && id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
}

fn extract_valid_id(map: &Map<String, Value>) -> Option<&str> {
    map.get("id")
        .and_then(Value::as_str)
        .filter(|id| is_valid_id(id))
}

fn encode_json(value: &Value) -> Vec<u8> {
    serde_json::to_vec(value).unwrap_or_else(|_| {
        br#"{"version":1,"id":null,"error":{"code":"invalid_request","message":"response serialization failed"}}"#
            .to_vec()
    })
}

fn error_response(id: Option<&str>, code: &str, message: &str) -> Vec<u8> {
    encode_json(&json!({
        "version": PROTOCOL_VERSION,
        "id": id,
        "error": {
            "code": code,
            "message": message,
        }
    }))
}

fn hello_response(id: &str) -> Vec<u8> {
    encode_json(&json!({
        "version": PROTOCOL_VERSION,
        "id": id,
        "result": {
            "major": 1,
            "minor": 0,
            "capabilities": ["status"],
        }
    }))
}

fn status_response(id: &str) -> Vec<u8> {
    encode_json(&json!({
        "version": PROTOCOL_VERSION,
        "id": id,
        "result": {
            "state": "idle",
            "sessionId": null,
        }
    }))
}

fn check_version(map: &Map<String, Value>, id: Option<&str>) -> Option<Vec<u8>> {
    let Some(version) = map.get("version") else {
        return Some(error_response(id, "invalid_request", "missing version"));
    };
    if version.as_u64() == Some(PROTOCOL_VERSION) {
        return None;
    }
    if version.is_i64() || version.is_u64() {
        return Some(error_response(
            id,
            "unsupported_version",
            "unsupported protocol version",
        ));
    }
    Some(error_response(
        id,
        "invalid_request",
        "version must be an integer",
    ))
}

fn dispatch_object(map: &Map<String, Value>) -> Vec<u8> {
    let echo_id = extract_valid_id(map);
    if let Some(err) = check_version(map, echo_id) {
        return err;
    }
    let Some(id) = echo_id else {
        return error_response(None, "invalid_request", "missing or invalid request id");
    };
    let Some(method) = map.get("method").and_then(Value::as_str) else {
        return error_response(Some(id), "invalid_request", "missing or invalid method");
    };
    match method {
        "hello" => hello_response(id),
        "status" => status_response(id),
        _ => error_response(Some(id), "unknown_method", "unknown method"),
    }
}

/// Dispatches one UTF-8 JSON request payload and returns a serialized JSON response.
pub fn dispatch(input: &[u8]) -> Vec<u8> {
    let Ok(text) = std::str::from_utf8(input) else {
        return error_response(None, "invalid_request", "request must be valid UTF-8");
    };
    let Ok(value) = serde_json::from_str::<Value>(text) else {
        return error_response(None, "invalid_request", "request must be valid JSON");
    };
    let Some(map) = value.as_object() else {
        return error_response(None, "invalid_request", "request must be a JSON object");
    };
    dispatch_object(map)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn parse_reply(bytes: Vec<u8>) -> Value {
        serde_json::from_slice(&bytes).expect("reply must be valid JSON")
    }

    #[test]
    fn valid_hello_and_status_replies() {
        let hello = parse_reply(dispatch(
            br#"{"version":1,"id":"Example_1.a-b","method":"hello","extra":true}"#,
        ));
        assert_eq!(
            hello,
            json!({
                "version": 1,
                "id": "Example_1.a-b",
                "result": {
                    "major": 1,
                    "minor": 0,
                    "capabilities": ["status"]
                }
            })
        );

        let status = parse_reply(dispatch(
            br#"{"version":1,"id":"req-2","method":"status","unknown":{"k":1}}"#,
        ));
        assert_eq!(
            status,
            json!({
                "version": 1,
                "id": "req-2",
                "result": {
                    "state": "idle",
                    "sessionId": null
                }
            })
        );
    }

    #[test]
    fn invalid_and_unsupported_versions() {
        let v2 = parse_reply(dispatch(br#"{"version":2,"id":"req-v2","method":"hello"}"#));
        assert_eq!(v2["version"], 1);
        assert_eq!(v2["id"], "req-v2");
        assert_eq!(v2["error"]["code"], "unsupported_version");
        assert!(v2["error"]["message"].as_str().is_some());

        let v_no_id = parse_reply(dispatch(br#"{"version":0,"method":"hello"}"#));
        assert_eq!(v_no_id["id"], Value::Null);
        assert_eq!(v_no_id["error"]["code"], "unsupported_version");

        let v_str = parse_reply(dispatch(
            br#"{"version":"1","id":"req-str","method":"hello"}"#,
        ));
        assert_eq!(v_str["id"], "req-str");
        assert_eq!(v_str["error"]["code"], "invalid_request");
    }

    #[test]
    fn invalid_ids_and_malformed_wire() {
        let max_id = "a".repeat(64);
        let ok_max = parse_reply(dispatch(
            format!(r#"{{"version":1,"id":"{max_id}","method":"status"}}"#).as_bytes(),
        ));
        assert_eq!(ok_max["id"], max_id);
        assert_eq!(ok_max["result"]["state"], "idle");

        let too_long_id = "a".repeat(65);
        let too_long_req = format!(r#"{{"version":1,"id":"{too_long_id}","method":"hello"}}"#);
        let bad_cases: [&[u8]; 10] = [
            b"",
            b"\xff\xfe",
            b"not-json",
            b"[]",
            br#"{"version":1,"method":"hello"}"#,
            br#"{"version":1,"id":null,"method":"hello"}"#,
            br#"{"version":1,"id":"","method":"hello"}"#,
            br#"{"version":1,"id":"bad id","method":"hello"}"#,
            br#"{"version":1,"id":123,"method":"hello"}"#,
            too_long_req.as_bytes(),
        ];

        for input in bad_cases {
            let reply = parse_reply(dispatch(input));
            assert_eq!(reply["version"], 1);
            assert_eq!(reply["id"], Value::Null);
            assert_eq!(reply["error"]["code"], "invalid_request");
        }
    }

    #[test]
    fn rejects_float_version_and_accepts_allowed_id_chars() {
        let float_ver = parse_reply(dispatch(
            br#"{"version":1.0,"id":"A-Z_0.9","method":"hello"}"#,
        ));
        assert_eq!(float_ver["id"], "A-Z_0.9");
        assert_eq!(float_ver["error"]["code"], "invalid_request");

        let ok_chars = parse_reply(dispatch(
            br#"{"version":1,"id":"AZaz09._-","method":"status"}"#,
        ));
        assert_eq!(ok_chars["id"], "AZaz09._-");
        assert_eq!(ok_chars["result"]["state"], "idle");
        assert_eq!(ok_chars["result"]["sessionId"], Value::Null);
    }

    #[test]
    fn unknown_and_invalid_methods() {
        let unknown = parse_reply(dispatch(br#"{"version":1,"id":"m-1","method":"start"}"#));
        assert_eq!(unknown["version"], 1);
        assert_eq!(unknown["id"], "m-1");
        assert_eq!(unknown["error"]["code"], "unknown_method");

        let missing = parse_reply(dispatch(br#"{"version":1,"id":"m-2"}"#));
        assert_eq!(missing["id"], "m-2");
        assert_eq!(missing["error"]["code"], "invalid_request");

        let wrong_type = parse_reply(dispatch(br#"{"version":1,"id":"m-3","method":42}"#));
        assert_eq!(wrong_type["id"], "m-3");
        assert_eq!(wrong_type["error"]["code"], "invalid_request");
    }
}
