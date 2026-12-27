//! Shared core of the Open PA Windows client.
//!
//! Everything here is OS-neutral and runs on any machine: the wire protocol,
//! the session, the command grammar and event planning, the safety and
//! privacy rules, and fake OS backends. The `openpa-windows`
//! crate adds the real capture, accessibility and input backends behind the traits in [`backend`].

pub mod backend;
pub mod consent;
pub mod disclosure;
pub mod fakes;
pub mod lines;
pub mod media;
pub mod owner;
pub mod plan;
pub mod privacy;
pub use openpa_protocol as protocol;
pub mod runner;
pub mod safety;
pub mod session;
pub mod settings_link;
pub mod transport;
pub mod typed;
pub mod ui;
pub mod undo;

pub use session::{Client, ClientConfig};
