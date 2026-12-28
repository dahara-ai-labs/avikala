//! The API names a setting under the project's old name as it starts, in its log.

use std::process::{Command, Stdio};

#[test]
fn an_old_setting_is_the_first_line_of_the_log() {
    // A bad value ends it as it reads its configuration, with no job store.
    let output = Command::new(env!("CARGO_BIN_EXE_avikala-api"))
        .env("SLM_OCR_MODEL", "secret")
        .env("API_SHUTDOWN_TIMEOUT", "soon")
        .stdin(Stdio::null())
        .output()
        .unwrap();

    assert!(!output.status.success());
    let said = String::from_utf8(output.stdout).unwrap();
    let first: serde_json::Value = serde_json::from_str(said.lines().next().unwrap()).unwrap();
    assert_eq!(first["level"], "WARN");
    assert!(
        first["message"]
            .as_str()
            .unwrap()
            .contains("SLM_OCR_MODEL (now AVIKALA_MODEL)")
    );
    assert!(!said.contains("secret"));
}
