//! OPA-oth-8: the user's list of apps never touched. The list belongs to the
//! whole program, so this test has a program of its own.

use openpa_app_core::settings::{Settings, SettingsStore};
use openpa_client_core::privacy::{is_never_touch, never_touch_error};

#[test]
fn the_list_counts_at_once_and_outlives_a_damaged_setting() {
    let dir = std::env::temp_dir().join(format!("openpa-never-touch-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let bank = || is_never_touch("C:\\x\\FixtureBank.exe", "");
    let store = SettingsStore::open(&dir);
    assert!(!bank());
    store.update(|s| s.never_touch = vec!["FixtureBank".into()]).unwrap();
    assert!(bank(), "it counts at once");
    assert!(store.update(|s| s.never_touch = vec!["a\nb".into()]).is_err());
    assert!(bank(), "a refused change changes nothing");

    let file = dir.join("settings.json");
    let text = std::fs::read_to_string(&file).unwrap();
    std::fs::write(&file, text.replace("dry-run", "nonsense")).unwrap();
    let again = SettingsStore::open(&dir);
    assert_eq!(again.get().default_mode, "dry-run");
    assert_eq!(again.get().never_touch, ["FixtureBank"]);
    assert!(bank());

    again.update(|s| s.never_touch.clear()).unwrap();
    assert!(!bank());
    assert!(
        is_never_touch("C:\\x\\KeePass.exe", ""),
        "a password manager can't be taken off"
    );

    // A file that can't be read is not an empty list: nothing is touched, and
    // it stays as it is until the user starts a new list.
    let mail = || is_never_touch("C:\\x\\Mail.exe", "");
    for (n, broken) in ["{\"never_touch\": [\"FixtureB", "{\"never_touch\": 5}", "[]"]
        .iter()
        .enumerate()
    {
        std::fs::write(&file, broken).unwrap();
        let store = SettingsStore::open(&dir);
        assert!(store.list_unread() && mail(), "{broken}");
        assert_eq!(store.get(), Settings::default());
        assert_eq!(never_touch_error(), "never_touch_unread");
        store.update(|s| s.onboarded = true).unwrap();
        assert!(store.get().onboarded, "a change still counts");
        assert_eq!(&std::fs::read_to_string(&file).unwrap(), broken);
        store.start_new_list().unwrap();
        assert!(!store.list_unread() && !mail() && never_touch_error() == "never_touch");
        assert!(SettingsStore::open(&dir).get().onboarded);
        let aside = dir.join(format!("settings-unread-{}.json", n + 1));
        assert_eq!(&std::fs::read_to_string(aside).unwrap(), broken);
    }
    // Another setting that is damaged takes no app off the list.
    std::fs::write(&file, "{\"voice_rate\": \"x\", \"never_touch\": [\"FixtureBank\"]}").unwrap();
    assert!(!SettingsStore::open(&dir).list_unread() && bank() && !mail());
    std::fs::write(&file, r#"{"stt":"--evil flag"}"#).unwrap();
    assert_eq!(SettingsStore::open(&dir).get(), Settings::default());
    std::fs::remove_dir_all(&dir).unwrap();
}
