use super::{run_with_lifetime, tests};
use std::io::Read;
use std::sync::mpsc;
use std::thread;
use std::time::Duration;

#[test]
fn idle_connection_expires_and_next_hello_succeeds() {
    let name = format!("kybg-expiry-test-{}", std::process::id());
    let server_name = name.clone();
    thread::spawn(move || {
        let _ = run_with_lifetime(Some(&server_name), Duration::from_millis(300));
    });
    let mut client = tests::open_client(&name).unwrap();
    let (sender, receiver) = mpsc::channel();
    thread::spawn(move || {
        let mut byte = [0];
        let closed = !matches!(client.read(&mut byte), Ok(n) if n > 0);
        let response = tests::request(&name, "hello");
        let _ = sender.send((closed, response));
    });
    let (closed, response) = receiver.recv_timeout(Duration::from_secs(5)).unwrap();
    assert!(closed);
    assert!(
        String::from_utf8(response.unwrap())
            .unwrap()
            .contains("capabilities")
    );
}
