//! One running app per user session (Windows). A second one would start a
//! second brain and a second tray icon, and Quit in one would leave the other.

/// Held while the app runs.
#[derive(Default)]
pub struct Held {
    #[cfg(windows)]
    inner: Option<openpa_windows::win::single::Instance>,
}

pub enum Start {
    First(Held),
    /// The app runs already and was asked to show its window.
    Second,
}

/// `--fake` runs beside a real one: it touches nothing on this machine.
pub fn first(fake: bool) -> Start {
    #[cfg(windows)]
    {
        let name = if fake { "OpenPA.fake" } else { "OpenPA.app" };
        match openpa_windows::win::single::Instance::first(name) {
            Ok(Some(i)) => Start::First(Held { inner: Some(i) }),
            Ok(None) => Start::Second,
            Err(e) => {
                // Two apps are better than none.
                eprintln!("{e}");
                Start::First(Held::default())
            }
        }
    }
    #[cfg(not(windows))]
    {
        let _ = fake;
        Start::First(Held::default())
    }
}

impl Held {
    /// Runs `show` each time another start asks for it, on a thread of its own.
    pub fn on_second_start(self, show: impl Fn() + Send + 'static) {
        #[cfg(windows)]
        std::thread::spawn(move || {
            while let Some(i) = &self.inner {
                if !i.asked() {
                    std::thread::park(); // keep holding the name
                }
                show();
            }
        });
        #[cfg(not(windows))]
        drop(show);
    }
}
