//! The settings connection to the brain this app started (protocol/README.md,
//! "The settings connection"): the user's AI list, its consent and its limits.
//! It carries no screen, voice or task, so it may open before the user allowed
//! any company. As in a task session, both sides prove the owner token first;
//! a program that cannot is told nothing and believed nothing.

use std::sync::mpsc::{Receiver, Sender, TryRecvError, channel};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde_json::{Value, json};

use crate::owner::{self, Role};
use crate::protocol::providers::{OllamaProgress, ProvidersChecked, ProvidersState};
use crate::protocol::{BrainEvent, PROVIDERS_CAPABILITY, encode, ev};
use crate::transport::{Incoming, Transport, WsTransport};

/// How long the brain has to answer the handshake.
const ANSWER_WAIT: Duration = Duration::from_secs(10);
/// How long one read waits before the outgoing messages are looked at.
const READ_WAIT: Duration = Duration::from_millis(50);

#[derive(Debug, Clone, PartialEq)]
pub enum LinkEvent {
    State(ProvidersState),
    Checked(ProvidersChecked),
    Progress(OllamaProgress),
    /// What the brain refused, in plain words.
    Refused(String),
    /// The connection ended by itself: the brain stopped, or it was not ours.
    Closed(String),
}

/// An open (or opening) settings connection. Dropping it closes it, without a
/// [`LinkEvent::Closed`].
pub struct SettingsLink {
    out: Sender<(&'static str, Value)>,
}

impl SettingsLink {
    /// Connect in the background. `on` runs on the connection's own thread.
    pub fn open(client: &str, url: &str, token: &str, mut on: impl FnMut(LinkEvent) + Send + 'static) -> Self {
        let (out, queue) = channel();
        let (client, url, token) = (client.to_string(), url.to_string(), token.to_string());
        std::thread::spawn(move || {
            let ended = WsTransport::connect(&url, Duration::from_secs(5))
                .and_then(|mut t| serve(&mut t, &client, &token, &queue, &mut on));
            if let Err(why) = ended {
                on(LinkEvent::Closed(why));
            }
        });
        SettingsLink { out }
    }

    /// Send a message once the brain proved itself. False: the connection ended.
    pub fn send(&self, kind: &'static str, data: Value) -> bool {
        self.out.send((kind, data)).is_ok()
    }
}

/// Runs until the user's side is dropped (Ok) or the connection ends (Err).
fn serve(
    t: &mut impl Transport,
    client: &str,
    token: &str,
    queue: &Receiver<(&'static str, Value)>,
    on: &mut dyn FnMut(LinkEvent),
) -> Result<(), String> {
    let mut serial = 0;
    let mut frame = |kind: &str, data: &Value| {
        serial += 1;
        let ts = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_or(0.0, |d| d.as_secs_f64());
        encode(kind, None, ts, serial, data)
    };
    let nonce = owner::random_hex()?;
    let create = json!({
        "client": client,
        "displays": [],
        "modes": ["dry-run"],
        "mode": "dry-run",
        "input_backend": "none",
        "capabilities": [PROVIDERS_CAPABILITY],
        "purpose": "settings",
        "owner_nonce": nonce,
        "owner_proof": owner::proof(token, Role::App, &nonce),
    });
    t.send_text(frame(ev::SESSION_CREATE, &create))?;
    let expected = owner::proof(token, Role::Brain, &nonce);
    let end = Instant::now() + ANSWER_WAIT;
    loop {
        let left = end.saturating_duration_since(Instant::now());
        if left.is_zero() {
            return Err("the brain did not answer".into());
        }
        match t.recv(left)? {
            Some(Incoming::Text(text)) => match BrainEvent::parse(&text) {
                Ok(BrainEvent::SessionCreated(c))
                    if c.owner_proof.as_deref().is_some_and(|p| owner::matches(p, &expected)) =>
                {
                    break;
                }
                // Nothing counts before the proof.
                _ => return Err("this is not the brain Open PA started".into()),
            },
            Some(Incoming::Closed) => return Err(t.close_reason().unwrap_or_else(|| "the brain closed it".into())),
            _ => {}
        }
    }
    t.send_text(frame(ev::PROVIDERS_LIST, &json!({})))?;
    loop {
        loop {
            match queue.try_recv() {
                Ok((kind, data)) => t.send_text(frame(kind, &data))?,
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => return Ok(()),
            }
        }
        match t.recv(READ_WAIT)? {
            Some(Incoming::Text(text)) => match BrainEvent::parse(&text) {
                Ok(BrainEvent::Providers(s)) => on(LinkEvent::State(s)),
                Ok(BrainEvent::ProvidersChecked(c)) => on(LinkEvent::Checked(c)),
                Ok(BrainEvent::OllamaProgress(p)) => on(LinkEvent::Progress(p)),
                Ok(BrainEvent::Error(e)) => on(LinkEvent::Refused(e.message)),
                _ => {}
            },
            Some(Incoming::Closed) => return Err("the brain closed it".into()),
            _ => {}
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::transport::{MemTransport, mem_pair};

    const TOKEN: &str = "0123456789abcdef0123456789abcdef";

    fn said(t: &mut MemTransport) -> Value {
        match t.recv(Duration::from_secs(5)).unwrap() {
            Some(Incoming::Text(s)) => serde_json::from_str(&s).unwrap(),
            other => panic!("{other:?}"),
        }
    }

    fn answer(t: &mut MemTransport, kind: &str, data: Value) {
        // The link may have hung up already, which is what some tests are about.
        let _ = t.send_text(encode(kind, Some("s"), 0.0, 1, &data));
    }

    /// The brain's side of a connection whose other end runs `serve`.
    fn start() -> (
        MemTransport,
        SettingsLink,
        Receiver<LinkEvent>,
        std::thread::JoinHandle<Result<(), String>>,
    ) {
        let (mut ours, brain) = mem_pair();
        let (out, queue) = channel();
        let (tx, rx) = channel();
        let run = std::thread::spawn(move || {
            serve(&mut ours, "test", TOKEN, &queue, &mut |e| {
                let _ = tx.send(e);
            })
        });
        (brain, SettingsLink { out }, rx, run)
    }

    fn created(first: &Value, token: &str) -> Value {
        let nonce = first["data"]["owner_nonce"].as_str().unwrap();
        json!({"session": "s", "brain": "b", "provider": "routes:",
               "owner_proof": owner::proof(token, Role::Brain, nonce)})
    }

    #[test]
    fn it_opens_for_settings_only_and_asks_for_the_list_after_the_proof() {
        let (mut brain, link, events, run) = start();
        let kept = json!({"id": "openai", "enabled": true});
        assert!(link.send(ev::PROVIDERS_SET, kept.clone()));
        let first = said(&mut brain);
        assert_eq!(first["type"], "session.create");
        assert_eq!(first["data"]["purpose"], "settings");
        assert_eq!(first["data"]["displays"], json!([]));
        assert!(!first.to_string().contains(TOKEN), "the token never crosses the socket");
        answer(&mut brain, ev::SESSION_CREATED, created(&first, TOKEN));
        assert_eq!(said(&mut brain)["type"], "providers.list");
        let set = said(&mut brain);
        assert_eq!((set["type"].as_str(), &set["data"]), (Some("providers.set"), &kept));
        let list = json!({"active": true, "routes": [], "voice": [], "usual_requests": 6, "spending_unknown": false});
        answer(&mut brain, ev::PROVIDERS_STATE, list);
        answer(&mut brain, ev::ERROR, json!({"code": "providers", "message": "no"}));
        let wait = Duration::from_secs(5);
        assert!(matches!(events.recv_timeout(wait).unwrap(), LinkEvent::State(s) if s.active));
        assert_eq!(events.recv_timeout(wait).unwrap(), LinkEvent::Refused("no".into()));
        drop(link);
        assert_eq!(run.join().unwrap(), Ok(()));
    }

    #[test]
    fn a_program_without_the_token_is_told_nothing() {
        let (mut brain, link, events, run) = start();
        link.send(ev::PROVIDERS_SET, json!({"id": "openai", "base_url": "http://secret"}));
        let first = said(&mut brain);
        answer(
            &mut brain,
            ev::PROVIDERS_STATE,
            json!({"active": true, "routes": [], "voice": [], "usual_requests": 6, "spending_unknown": false}),
        );
        answer(
            &mut brain,
            ev::SESSION_CREATED,
            created(&first, "another token of another program"),
        );
        assert!(run.join().unwrap().is_err());
        assert!(events.try_recv().is_err(), "and nothing it said counted");
        let more = brain.recv(Duration::from_millis(50));
        assert!(!matches!(more, Ok(Some(Incoming::Text(_)))), "{more:?}");
    }
}
