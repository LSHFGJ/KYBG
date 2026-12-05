use recording_core::{dispatch, read_frame, write_frame};
use serde_json::Value;
use std::io::Cursor;

const EXAMPLES_JSON: &str = include_str!("../../../contracts/ipc/v1/examples.json");

fn frame_dispatch(req: &Value) -> Value {
    let raw = serde_json::to_vec(req).expect("serialize request");
    let mut req_wire = Vec::new();
    write_frame(&mut req_wire, &raw).expect("write request frame");
    let payload = read_frame(&mut Cursor::new(req_wire))
        .expect("read request frame")
        .expect("present request frame");

    let mut resp_wire = Vec::new();
    write_frame(&mut resp_wire, &dispatch(&payload)).expect("write response frame");
    let reply = read_frame(&mut Cursor::new(resp_wire))
        .expect("read response frame")
        .expect("present response frame");
    serde_json::from_slice(&reply).expect("valid JSON reply")
}

#[test]
fn valid_request_examples_match_fixture_responses() {
    let doc: Value = serde_json::from_str(EXAMPLES_JSON).expect("parse examples.json");
    let responses = doc["responses"].as_array().expect("responses array");
    let valid_reqs: Vec<&Value> = doc["requests"]
        .as_array()
        .expect("requests array")
        .iter()
        .filter(|entry| entry["valid"] == true)
        .map(|entry| &entry["value"])
        .collect();
    assert!(!valid_reqs.is_empty());

    for req in valid_reqs {
        let expected = responses
            .iter()
            .find(|r| r["valid"] == true && r["value"]["id"] == req["id"])
            .expect("matching valid response in fixture");
        assert_eq!(frame_dispatch(req), expected["value"]);
    }
}

#[test]
fn invalid_request_examples_return_expected_errors() {
    let doc: Value = serde_json::from_str(EXAMPLES_JSON).expect("parse examples.json");
    let invalid_reqs: Vec<&Value> = doc["requests"]
        .as_array()
        .expect("requests array")
        .iter()
        .filter(|entry| entry["valid"] == false)
        .map(|entry| &entry["value"])
        .collect();
    assert!(!invalid_reqs.is_empty());

    for req in invalid_reqs {
        let resp = frame_dispatch(req);
        let id = req["id"].as_str().filter(|s| !s.is_empty());
        let (expected_id, expected_code) =
            match (req["version"].as_u64(), id, req["method"].as_str()) {
                (Some(v), id, _) if v != 1 => (id, "unsupported_version"),
                (Some(1), None, _) => (None, "invalid_request"),
                (Some(1), Some(id), Some(_)) => (Some(id), "unknown_method"),
                _ => panic!("unmapped invalid request fixture: {req}"),
            };
        assert_eq!(resp["version"], 1);
        assert_eq!(resp["id"].as_str(), expected_id);
        assert!(resp.get("result").is_none());
        assert_eq!(resp["error"]["code"], expected_code);
        assert!(!resp["error"]["message"].as_str().unwrap_or("").is_empty());
    }
}
