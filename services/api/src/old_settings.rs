//! Settings under the project's old name are not read, and the API says so as it
//! starts: a setting that is ignored without a word would be taken to hold.

use std::ffi::OsString;

const OLD_PREFIX: &str = "SLM_OCR_";
const PREFIX: &str = "AVIKALA_";

/// One line that names the variables of `vars` under the old name and what each
/// is now called, or `None` if there is none. Only names are in it, as a value
/// can be a secret. A variable that is empty counts as not set.
pub fn line(vars: impl IntoIterator<Item = (OsString, OsString)>) -> Option<String> {
    let mut found: Vec<String> = vars
        .into_iter()
        .filter(|(_, value)| !value.is_empty())
        .map(|(name, _)| name.to_string_lossy().into_owned())
        .filter(|name| name.starts_with(OLD_PREFIX))
        .collect();
    if found.is_empty() {
        return None;
    }
    found.sort();
    let named: Vec<String> = found
        .iter()
        .map(|name| format!("{name} (now {PREFIX}{})", &name[OLD_PREFIX.len()..]))
        .collect();
    Some(format!(
        "these settings are no longer read, under their old names: {}",
        named.join(", ")
    ))
}

#[cfg(test)]
mod tests {
    use super::line;

    fn said(vars: &[(&str, &str)]) -> Option<String> {
        line(vars.iter().map(|(name, value)| (name.into(), value.into())))
    }

    #[test]
    fn each_old_name_is_given_with_the_new_one_and_no_value() {
        let vars = [
            ("SLM_OCR_PROFILE", "secret"),
            ("API_REDIS_URL", "redis://u:secret@host"),
            ("SLM_OCR_MODEL", "m"),
        ];

        assert_eq!(
            said(&vars).as_deref(),
            Some(
                "these settings are no longer read, under their old names: \
                 SLM_OCR_MODEL (now AVIKALA_MODEL), SLM_OCR_PROFILE (now AVIKALA_PROFILE)"
            )
        );
    }

    #[test]
    fn nothing_is_said_where_no_old_setting_holds_anything() {
        assert_eq!(said(&[("AVIKALA_MODEL", "m"), ("SLM_OCR_MODEL", "")]), None);
    }
}
