<p align="center"><img src="assets/hero.svg" alt="Open PA. Say it. See it. Undo it. A receipt of the built-in demo: 12 files moved, then every line is crossed out and stamped UNDONE." width="100%"></p>

**Open PA is a voice assistant for your Mac or Windows PC.** You say or type what you want. It does it in your own apps and files, gives you a receipt of what it changed, and can take back what can be taken back. Before a step it can't take back, it asks.

> [!IMPORTANT]
> **Nothing is released yet.** There is no download. You can build it yourself and help us test. The Windows app has never run on a real Windows PC.

<p align="center"><img src="assets/demo.gif" alt="The built-in demo in three pictures. A folder with 12 mixed files. A receipt: 7 folders made and 12 files moved, 19 changes in all. The same receipt, every line crossed out and stamped UNDONE: every file is back exactly as it was." width="720"></p>

This is the built-in demo with sample files, drawn by the app's own receipt. It needs no AI and no login.

## What it does by itself, and what it asks

| You ask for | Open PA | Why |
|---|---|---|
| Moving, renaming or tidying files in a folder you named | Does it | The files can go back |
| Putting such a file in the Trash or Recycle Bin | Does it | It can be restored |
| Typing in a plain text field | Does it | It saves the old text first |
| Sending, buying, deleting for good | **Asks** | There is no way back |
| Pressing a button it doesn't know | **Asks** | Not sure means ask |

- **You see what happened.** The receipt lists every change, and which AI got what.
- **Your own work wins.** If you changed something afterwards, undo leaves it alone and says so.
- **A yes is for one action.** If the target changes while you decide, the yes no longer counts.
- **The AI can't decide that something is safe.** Fixed rules do. The AI can only make them stricter.
- **You can stop it.** Press Esc twice.
- **Some apps are off limits.** The password managers it knows, and any app you add to the list.

## Try it

**The demo, on a Mac.** You need macOS 14 or later, Python 3.11 or later, and a few minutes. The demo changes only its own sample folder. `make` also notes where you put Open PA, in `~/Library/Application Support/Open PA`.

```bash
git clone https://github.com/ashokram-si/open-pa
cd open-pa
make brain-only
.venv/bin/python -m openpa.cli demo-undo
```

**The Mac app.** Run `make app`, then `make open`. This also needs Apple's Command Line Tools with Swift 6. The app helps you choose an AI and give the permissions.

**The Windows app.** You make the installer yourself. The steps are in [Test on a real Windows PC](docs/windows-test.md).

When there is a release, installing on a Mac works [like this](docs/install-mac.md).

## Choose your AI

Open PA needs an AI to plan a task. You choose which one, and nothing is sent to a company before you allow it.

| Option | Cost | Who gets your request |
|---|---|---|
| Free models at OpenRouter, with your own key | $0, with a daily limit | OpenRouter and the company that runs the model |
| Your own paid key | You pay per use, up to a daily limit you set | The company you pick |
| Codex, with your ChatGPT plan | Part of your plan | OpenAI |
| [Claude Code](docs/claude-code.md), with Open PA as its tool | Part of your plan | Anthropic |
| Ollama | $0 | Nobody. It runs on your computer |

**The free models are a compromise.** The one that worked best in our test on 27 December 2026 belongs to a company that may keep what you send, including pictures of your screen, and train AI on it. Open PA asks for your yes first, and you can turn such models off ([privacy policy](PRIVACY.md)). Free models are also often busy: the next day the same model turned down 23 of our 30 requests ([results](benchmarks/models/FREE-MODELS.md)). It got 4 of 6 sample tasks right and guessed when it should have asked. The free models that don't train on it were too busy to answer or too weak: [what we saw](benchmarks/models/FREE-MODELS.md). It was a small test.

**Save a task and run it again** (Mac only so far). Open PA keeps the steps, not a recording: say "run weekly report", or give it a time. At its time it runs only in the background with the screen unlocked, and it stops at the first question.

**Talk without your hands** (Mac only so far, off until you turn it on). Say "Open PA, scroll down". Your Mac listens for the name by itself, and nothing is kept or sent before it. It never takes a spoken yes this way, and it works only while Open PA asks before risky steps.

**Fill in a login** (Mac only so far). Save it in Settings, then say "Fill in my login" and pick it. It needs your Touch ID or Mac password every time and works only on that exact site in Safari, Chrome or Firefox. The password stays out of the AI, the logs and the receipts, and you press Sign in yourself.

**Let it watch for you.** "Tell me when “Export finished” appears" checks the screen on your computer, without AI, for 30 minutes or as long as you say (up to 4 hours). It never clicks anything, and a new request ends it.

**Some requests need no AI at all.** "Open Safari", "volume up", "Remind me at 5 pm to call Ana" (Mac only so far) or "Rename scan.jpg in Downloads to Passport.jpg" run straight away, when a file with exactly that name is there. So do "copy that", "save", "close this tab" (in a browser), "Search YouTube for lofi", "What time is it?" and "What's 15% of 240?".

**A small model on your own computer works for simple requests.** With a 3.3 GB Ollama model and the network blocked, 19 of 20 spoken requests such as "Bring up the calculator" did the right thing in our simulated apps. It got only 6 of 13 longer tasks right: [all results](benchmarks/models/LOCAL-MODELS.md).

## What it can't do yet

- **Windows:** it can't open apps, folders or links. Open the app yourself and choose it in Open PA. Taking over your mouse and keyboard (Drive mode) is locked there.
- **Undo has limits.** A sent message, a payment or an emptied Trash can't come back. On a Mac, words it typed into formatted text can be taken out again when the app lets it read the formatting. We have only tried that in a test window of our own. Replacing or deleting formatted text can't be undone, and on Windows no change to it can, so Open PA asks first.
- **It gets things wrong.** So does speech recognition: "undo" said alone is often misheard. There is a button and a key for it too.
- **Web pages and emails can try to trick the AI.** We test with hostile ones, but no test covers everything. Watch what it does.
- **No Apple or Microsoft signature.** Expect a warning when you open it.

## Your data

- Open PA has no server, no account and no usage statistics. [Every address it can contact is in one list](docs/network.md), and a test checks that list against the code.
- During a task, the AI you chose gets your request and usually a picture of the screen, with the names of buttons and the text in fields. Password managers are blacked out.
- By default, speech becomes text on your own computer.
- Keys you save go in the Mac Keychain or Windows Credential Manager.

## Built on

Open PA started from [Freefall](https://github.com/walidboulanouar/freefall) (MIT). Voice, screen control and the stop keys come from there. The Windows app is based on two Freefall pull requests, by [sathvik3115](https://github.com/walidboulanouar/freefall/pull/1706) and [sricharan1710](https://github.com/walidboulanouar/freefall/pull/1979). We also read and learned from [NOCA](https://github.com/NVIDIA/NOCA), [OpenUltron](https://github.com/codeWithNitish01/OpenUltron) and [OpenJarvis](https://github.com/open-jarvis/OpenJarvis). Everything we reuse is named in [NOTICE](NOTICE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). None of these projects is affiliated with Open PA. [How they compare](docs/comparison.md).

## Help

Have you ever wanted to undo something an AI did? [Tell us what happened](https://github.com/ashokram-si/open-pa/issues/new). If you have a Mac or a Windows PC, the [test list](docs/test-sessions.md) starts with 15 minutes on each. [How to contribute](CONTRIBUTING.md). [Report a security problem](SECURITY.md).

Licence: [Apache 2.0](LICENSE). [Privacy policy](PRIVACY.md). [Conditions of use](TERMS.md).
