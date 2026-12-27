//! The microphone behind one trait: a fake for tests and cpal (WASAPI) on
//! Windows. The voice controller owns the recording lifetime
//! for both single requests and timed live conversations.

use std::sync::{Arc, Mutex};
use std::thread::JoinHandle;

/// Receives 24 kHz mono PCM16 samples from the microphone's thread.
pub type SampleSink = Box<dyn FnMut(&[i16]) + Send>;

pub trait Microphone: Send {
    /// Open the device and start delivering 24 kHz mono samples to `sink`.
    fn start(&mut self, sink: SampleSink) -> Result<(), String>;
    /// Close the device. Safe to repeat.
    fn stop(&mut self);
    fn running(&self) -> bool;
    /// The device failed or went away while it was open.
    fn lost(&self) -> bool {
        false
    }
    /// A short label for the UI ("cpal", "tone", "fake").
    fn label(&self) -> &'static str;
    /// Use this input device from the next start ("" = the system default).
    /// Microphones that cannot choose ignore it.
    fn set_device(&mut self, _name: &str) {}
}

/// The input devices the user can choose from, by name. Empty where the
/// microphone cannot choose.
pub fn input_devices() -> Vec<String> {
    #[cfg(windows)]
    {
        use cpal::traits::{DeviceTrait, HostTrait};
        if let Ok(devices) = cpal::default_host().input_devices() {
            return devices
                .filter_map(|d| d.description().ok().map(|x| x.name().to_string()))
                .collect();
        }
    }
    Vec::new()
}

/// A microphone that plays what a test feeds it.
#[derive(Clone, Default)]
pub struct FakeMic {
    inner: Arc<Mutex<FakeState>>,
}

#[derive(Default)]
struct FakeState {
    sink: Option<SampleSink>,
    opened: usize,
    closed: usize,
    fail: Option<String>,
    lost: bool,
}

impl FakeMic {
    pub fn failing(why: &str) -> Self {
        let m = FakeMic::default();
        m.inner.lock().unwrap().fail = Some(why.into());
        m
    }
    /// Deliver samples as if the device produced them (only while open).
    pub fn feed(&self, samples: &[i16]) {
        if let Some(s) = self.inner.lock().unwrap().sink.as_mut() {
            s(samples);
        }
    }
    /// The device is unplugged.
    pub fn unplug(&self) {
        self.inner.lock().unwrap().lost = true;
    }
    pub fn running_now(&self) -> bool {
        self.inner.lock().unwrap().sink.is_some()
    }
    pub fn opened(&self) -> usize {
        self.inner.lock().unwrap().opened
    }
    pub fn closed(&self) -> usize {
        self.inner.lock().unwrap().closed
    }
}

impl Microphone for FakeMic {
    fn start(&mut self, sink: SampleSink) -> Result<(), String> {
        let mut s = self.inner.lock().unwrap();
        if let Some(why) = &s.fail {
            return Err(why.clone());
        }
        s.sink = Some(sink);
        s.lost = false;
        s.opened += 1;
        Ok(())
    }
    fn stop(&mut self) {
        let mut s = self.inner.lock().unwrap();
        if s.sink.take().is_some() {
            s.closed += 1;
        }
    }
    fn running(&self) -> bool {
        self.inner.lock().unwrap().sink.is_some()
    }
    fn lost(&self) -> bool {
        self.inner.lock().unwrap().lost
    }
    fn label(&self) -> &'static str {
        "fake"
    }
}

/// A synthetic microphone for `--fake` runs: a 300 Hz tone at real-time speed
/// while open. It never touches a real device.
#[derive(Default)]
pub struct ToneMic {
    stop: Option<std::sync::mpsc::Sender<()>>,
    thread: Option<JoinHandle<()>>,
}

impl Microphone for ToneMic {
    fn start(&mut self, mut sink: SampleSink) -> Result<(), String> {
        if self.thread.is_some() {
            return Ok(());
        }
        let (tx, rx) = std::sync::mpsc::channel::<()>();
        self.stop = Some(tx);
        self.thread = Some(std::thread::spawn(move || {
            let mut n = 0usize;
            while matches!(
                rx.recv_timeout(std::time::Duration::from_millis(40)),
                Err(std::sync::mpsc::RecvTimeoutError::Timeout)
            ) {
                // Simulate a short request followed by a pause. The demo
                // exercises automatic end-of-speech detection as well.
                if n % 72_000 >= 24_000 {
                    sink(&[0; 960]);
                    n += 960;
                    continue;
                }
                let block: Vec<i16> = (0..960)
                    .map(|i| (((n + i) as f64 * 2.0 * std::f64::consts::PI * 300.0 / 24_000.0).sin() * 12_000.0) as i16)
                    .collect();
                n += 960;
                sink(&block);
            }
        }));
        Ok(())
    }
    fn stop(&mut self) {
        self.stop.take();
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
    }
    fn running(&self) -> bool {
        self.thread.is_some()
    }
    fn label(&self) -> &'static str {
        "tone"
    }
}

/// Where the app cannot record (macOS development builds).
#[cfg(not(windows))]
struct NoMic;

#[cfg(not(windows))]
impl Microphone for NoMic {
    fn start(&mut self, _sink: SampleSink) -> Result<(), String> {
        Err("the microphone works on Windows only".into())
    }
    fn stop(&mut self) {}
    fn running(&self) -> bool {
        false
    }
    fn label(&self) -> &'static str {
        "none"
    }
}

/// The platform's microphone: cpal on Windows.
pub fn system_mic() -> Box<dyn Microphone> {
    #[cfg(windows)]
    {
        Box::new(cpal_mic::CpalMic::new())
    }
    #[cfg(not(windows))]
    {
        Box::new(NoMic)
    }
}

/// Windows (WASAPI through cpal). Unverified: type-checked only.
#[cfg(windows)]
mod cpal_mic {
    use super::{Microphone, SampleSink};
    use crate::audio::Resampler;
    use cpal::traits::{DeviceTrait, HostTrait, StreamTrait};
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::mpsc::{Sender, channel};
    use std::thread::JoinHandle;

    pub struct CpalMic {
        stop: Option<Sender<()>>,
        thread: Option<JoinHandle<()>>,
        device: String,
        lost: Arc<AtomicBool>,
    }

    impl CpalMic {
        pub fn new() -> Self {
            CpalMic {
                stop: None,
                thread: None,
                device: String::new(),
                lost: Arc::default(),
            }
        }
    }

    impl Microphone for CpalMic {
        fn start(&mut self, sink: SampleSink) -> Result<(), String> {
            if self.thread.is_some() {
                return Ok(());
            }
            let wanted = self.device.clone();
            self.lost.store(false, Ordering::Relaxed);
            let lost = self.lost.clone();
            let (stop_tx, stop_rx) = channel::<()>();
            let (ready_tx, ready_rx) = channel::<Result<(), String>>();
            // The stream lives on its own thread: it is not Send on every host.
            self.thread = Some(std::thread::spawn(move || {
                let built = (|| -> Result<cpal::Stream, String> {
                    let host = cpal::default_host();
                    // The chosen device by name, else (unplugged, or none chosen) the default.
                    let named = (!wanted.is_empty())
                        .then(|| host.input_devices().ok())
                        .flatten()
                        .and_then(|mut all| all.find(|d| d.description().is_ok_and(|x| x.name() == wanted)));
                    let dev = named
                        .or_else(|| host.default_input_device())
                        .ok_or("no microphone found")?;
                    let cfg = dev.default_input_config().map_err(|e| e.to_string())?;
                    let mut rs = Resampler::new(cfg.sample_rate(), cfg.channels());
                    let mut sink = sink;
                    let format = cfg.sample_format();
                    let config = cfg.config();
                    let err = move |e: cpal::Error| {
                        // The rest may be missing: the words are asked about, not run.
                        if e.kind() != cpal::ErrorKind::RealtimeDenied {
                            lost.store(true, Ordering::Relaxed); // that one loses nothing
                        }
                        eprintln!("microphone: {e}");
                    };
                    let stream = match format {
                        cpal::SampleFormat::F32 => {
                            dev.build_input_stream(config, move |d: &[f32], _: &_| sink(&rs.push_f32(d)), err, None)
                        }
                        cpal::SampleFormat::I16 => {
                            dev.build_input_stream(config, move |d: &[i16], _: &_| sink(&rs.push_i16(d)), err, None)
                        }
                        other => return Err(format!("unsupported microphone format {other}")),
                    }
                    .map_err(|e| e.to_string())?;
                    stream.play().map_err(|e| e.to_string())?;
                    Ok(stream)
                })();
                match built {
                    Ok(stream) => {
                        let _ = ready_tx.send(Ok(()));
                        let _ = stop_rx.recv();
                        drop(stream);
                    }
                    Err(e) => {
                        let _ = ready_tx.send(Err(e));
                    }
                }
            }));
            self.stop = Some(stop_tx);
            match ready_rx.recv() {
                Ok(Ok(())) => Ok(()),
                Ok(Err(e)) => {
                    self.stop();
                    Err(e)
                }
                Err(_) => {
                    self.stop();
                    Err("the microphone thread ended".into())
                }
            }
        }

        fn stop(&mut self) {
            if let Some(tx) = self.stop.take() {
                let _ = tx.send(());
            }
            if let Some(t) = self.thread.take() {
                let _ = t.join();
            }
        }

        fn running(&self) -> bool {
            self.thread.is_some()
        }

        fn lost(&self) -> bool {
            self.lost.load(Ordering::Relaxed)
        }

        fn label(&self) -> &'static str {
            "cpal"
        }

        fn set_device(&mut self, name: &str) {
            self.device = name.to_string();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::time::Duration;

    #[test]
    fn the_tone_mic_makes_real_time_audio_and_stops() {
        let mut m = ToneMic::default();
        let n = Arc::new(AtomicUsize::new(0));
        let c = n.clone();
        m.start(Box::new(move |s| {
            c.fetch_add(s.len(), Ordering::SeqCst);
        }))
        .unwrap();
        std::thread::sleep(Duration::from_millis(200));
        m.stop();
        let got = n.load(Ordering::SeqCst);
        assert!((2000..=8000).contains(&got), "{got}");
        std::thread::sleep(Duration::from_millis(100));
        assert_eq!(n.load(Ordering::SeqCst), got, "nothing after stop");
        assert!(!m.running());
    }

    #[test]
    fn the_fake_mic_delivers_only_while_open() {
        let mut m = FakeMic::default();
        let got = Arc::new(AtomicUsize::new(0));
        let g = got.clone();
        m.feed(&[1, 2, 3]);
        m.start(Box::new(move |s| {
            g.fetch_add(s.len(), Ordering::SeqCst);
        }))
        .unwrap();
        m.feed(&[1, 2, 3]);
        assert!(m.running());
        m.stop();
        m.feed(&[1, 2, 3]);
        assert_eq!(got.load(Ordering::SeqCst), 3);
        assert_eq!((m.opened(), m.closed()), (1, 1));
        m.stop();
        assert_eq!(m.closed(), 1, "stop is safe to repeat");
    }
}
