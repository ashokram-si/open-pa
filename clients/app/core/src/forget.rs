//! `--forget keys` and `--forget history`: what the uninstaller runs after the
//! user said yes to each (`packaging/uninstall.nsh`). Nothing else calls it,
//! and it starts no window and no brain.

use std::path::{Path, PathBuf};

use crate::keys::{KEY_NAMES, KeyStore};

#[derive(Debug, PartialEq)]
pub enum What {
    Keys,
    History,
}

/// None: an ordinary start. An unknown word deletes nothing and is an error.
pub fn asked(mut args: impl Iterator<Item = String>) -> Option<Result<What, String>> {
    args.find(|a| a == "--forget")?;
    Some(match args.next().as_deref() {
        Some("keys") => Ok(What::Keys),
        Some("history") => Ok(What::History),
        _ => Err("--forget takes keys or history".into()),
    })
}

/// Every key Open PA saved. One that can't be removed does not stop the rest.
pub fn keys(store: &KeyStore) -> Result<(), String> {
    let failed: Vec<&str> = KEY_NAMES.iter().copied().filter(|n| store.remove(n).is_err()).collect();
    if failed.is_empty() {
        Ok(())
    } else {
        Err(format!("not removed: {}", failed.join(", ")))
    }
}

/// `~/.openpa`: tasks, undo history, notes, consent and speech models.
pub fn data_folder() -> Option<PathBuf> {
    crate::client_core::consent::default_path()?
        .parent()
        .map(Path::to_path_buf)
}

/// Delete a folder of ours. A link in its place is left alone: what it points
/// to was not made by us.
pub fn folder(dir: &Path) -> Result<(), String> {
    match std::fs::symlink_metadata(dir) {
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(e.to_string()),
        Ok(m) if !m.is_dir() || m.file_type().is_symlink() => Err("it is a link, not a folder".into()),
        Ok(_) => std::fs::remove_dir_all(dir).map_err(|e| e.to_string()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn args(s: &str) -> Option<Result<What, String>> {
        asked(s.split(' ').map(String::from))
    }

    #[test]
    fn only_the_exact_words_forget_anything() {
        assert_eq!(args("app"), None);
        assert_eq!(args("app --fake"), None);
        assert_eq!(args("app --forget keys"), Some(Ok(What::Keys)));
        assert_eq!(args("app --forget history"), Some(Ok(What::History)));
        for bad in ["app --forget", "app --forget all", "app --forget key"] {
            assert!(args(bad).unwrap().is_err(), "{bad}");
        }
    }

    #[test]
    fn every_saved_key_goes() {
        let store = KeyStore::memory();
        for name in KEY_NAMES {
            store.set(name, "test-value").unwrap();
        }
        keys(&store).unwrap();
        assert!(store.saved().unwrap().is_empty());
        keys(&store).unwrap(); // nothing saved is fine too
    }

    #[test]
    fn the_folder_goes_but_never_what_a_link_points_to() {
        let base = std::env::temp_dir().join(format!("openpa-forget-{}", std::process::id()));
        let (ours, theirs) = (base.join("ours"), base.join("theirs"));
        std::fs::create_dir_all(ours.join("models/x")).unwrap();
        std::fs::create_dir_all(&theirs).unwrap();
        std::fs::write(theirs.join("keep.txt"), "x").unwrap();
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink(&theirs, ours.join("inside")).unwrap();
            let link = base.join("link");
            std::os::unix::fs::symlink(&theirs, &link).unwrap();
            assert!(folder(&link).is_err());
        }
        folder(&ours).unwrap();
        folder(&ours).unwrap(); // gone already
        assert!(!ours.exists() && theirs.join("keep.txt").exists());
        std::fs::remove_dir_all(&base).unwrap();
    }
}
