<p align="center"><img src="assets/hero.svg" alt="Open PA, the voice assistant that can take it back. A receipt lists 47 files tidied and none gone for good, then every line is crossed out and stamped UNDONE." width="100%"></p>

> [!IMPORTANT]
> **Open PA is being built right now. There is nothing to download yet.**
> This page describes the design for v0.1. Watch the repo to hear when it is ready.

AI assistants can already click and type for you. The scary part is what happens when they get it wrong.

Open PA is a voice assistant for your Mac or Windows PC that **works out how to reverse a step before taking it**. When it can't reverse something, it stops and asks you first.

## One request, start to finish

```text
 YOU       "Tidy my Downloads folder."

 OPEN PA   47 files, 3 folders. Every move can be undone.
           Done. Here is your receipt.

 YOU       "Undo everything."

 OPEN PA   47 of 47 files are back where they were.
```

## When it acts, and when it asks

| You ask it to | It will | Why |
|---|---|---|
| Move, rename or tidy files | **Just do it** | Every file can go back |
| Put a file in the Trash or Recycle Bin | **Just do it** | It can be restored |
| Type in a text box | **Just do it** | The old text is saved first |
| Send a message or an email | **Ask you** | Nobody can unsend it |
| Buy or pay for something | **Ask you** | It costs you money |
| Press a button it doesn't recognise | **Ask you** | Unsure means ask |

A yes covers one exact action. If the recipient, the text or the screen changes, the yes no longer counts.

The AI never decides what is safe. Fixed rules in the app do.

## Bring whichever AI you have

| Option | What it costs you | Where your request goes |
|---|---|---|
| **Free API key** (default) | $0, with daily limits | The AI provider you pick |
| **Codex** | Uses your ChatGPT plan | OpenAI |
| **Claude Code**, with Open PA [added as a tool](docs/claude-code.md) | Uses your Claude plan | Anthropic |
| **Ollama** | $0 | **Nowhere. It stays on your computer** |
| **Your own paid key** | Pay as you go, with a limit you set | The AI provider you pick |

Your key goes in Mac Keychain or Windows Credential Manager. Your voice is turned into text on your own computer.

## What it can't promise

- **Some things can't be undone.** A sent email is sent. That is why it asks.
- **It won't overwrite newer work.** If you changed a file after Open PA did, undo stops and shows you both versions.
- **On Windows it can't open apps yet.** Open the app yourself and choose it in Open PA. It works inside that app.
- **AI makes mistakes.** Web pages and emails can also try to trick it. Limits on each task reduce the damage, but no assistant can rule it out.

And by choice: no phone app, no remote control, no tracking, no Open PA account.

## Progress

- [ ] **Base:** Mac app, Windows app and AI brain running under one roof
- [ ] **Undo:** journal, receipts and approvals
- [ ] **Pilot:** app control, file tidying and AI options
- [ ] **Voice:** push-to-talk, spoken replies and instant commands
- [ ] **Attack tests:** hostile pages and emails, with results published
- [ ] **v0.1:** installers for Mac and Windows

## Standing on good work

Open PA builds on [Freefall](https://github.com/walidboulanouar/freefall) (MIT). It also plans to adapt parts of [NOCA](https://github.com/NVIDIA/NOCA), [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) and [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) (all Apache-2.0). Credit and licence notices stay with every piece we reuse. None of these projects is affiliated with Open PA.

## Get involved

Have you ever wanted to undo something an AI did? [Tell us what happened](https://github.com/ashokram-si/open-pa/issues/new). Real stories decide what gets built first.

Licensed under [Apache 2.0](LICENSE).
