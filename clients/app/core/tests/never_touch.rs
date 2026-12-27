//! OPA-oth-8: the user's list of apps never touched. The list belongs to the
//! whole program, so this test has a program of its own.

use openpa_app_core::settings::SettingsStore;
use openpa_client_core::privacy::is_never_touch;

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
    std::fs::remove_dir_all(&dir).unwrap();
}
