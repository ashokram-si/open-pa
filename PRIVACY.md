# Privacy policy

Last changed: 27 December 2026. It covers the Open PA app and the brain that runs on your computer.

**Open PA has no server, no account, no ads and no usage statistics.** We, the people who make Open PA, get nothing from your computer. What you do with it goes only to the companies you allow.

## What leaves your computer

While Open PA works on a request with an online AI, that AI gets:

- your request, in text, or your voice if you chose an online voice service
- pictures of your screen
- the names of the buttons and what is in the fields you can see in the app in front
- on a Mac, if the model can't see pictures and the app doesn't describe its buttons: the words on your screen instead of the picture. Your Mac reads them itself

A password field goes as "a password field is here" and nothing more. Keys with a known form are hidden. A picture can still show private things, so close what an AI should not see.

Nothing goes to an AI company before you press **Allow** next to its name. **Stop allowing** in Settings ends it. If you use only a model on your own computer, your requests and your screen stay there.

After each task the receipt says who got something and how much. [Who Open PA talks to](docs/network.md) lists every address.

## Free models that may train on what you send

Open PA's free start uses OpenRouter. Some companies offer a model for free there **because they may keep what you send and train their AI on it**. That includes your request and the pictures of your screen.

- You are asked first, in those words. Without your yes nothing is sent.
- **You can't take back what was sent.** We can't delete it for you. People at that company may see it.
- Don't use these models with private things on screen: messages, health, money, work secrets, or other people's data.
- You can turn them off in Settings > Models > OpenRouter. Then Open PA asks OpenRouter to use only companies that don't keep or train on it, and asks for your yes again. Those models are often busy.
- Open PA never gives this permission for a paid model.

Which models these are is in [free_models.json](src/openpa/free_models.json), marked `training`. OpenRouter and each company have their own privacy policy, and those apply to what they get.

## What stays on your computer

- **Undo history and receipts:** up to 30 days. Passwords and keys that Open PA recognises are not written down.
- **Your AI keys:** in the Mac Keychain or Windows Credential Manager.
- **Routines you save (Mac):** the name, your request, the app and the steps. A step has the name of a button, never typed text.
- **Your settings, the companies you allowed, and how many requests you used.** No request text is in these.

You can delete them at any time.

## Without a task

**Saved logins are optional** (Mac, Settings > Logins). They are kept in your Mac's Keychain, and Open PA does not sync them. The app fills one in only after you pick it and use Touch ID or your Mac password. No AI gets the password from Open PA, and no log or receipt has it. The user name stays readable on the page, so an AI can see it there in a later task. So can a password, if the page shows it in plain text. Open PA asks before it presses a button named Show or Reveal next to a password field, but it can't recognize a button that has no name. Touch ID is asked for by the app, not by the Keychain itself: if another program tries to read a login, macOS asks you with its own message. Another program you connected can still look at the page while you fill in a login. It sees the password field covered.

**Hands-free is off until you turn it on** (Mac, Settings > Voice). While it is on, the microphone stays open and macOS turns speech into words on your Mac. Whatever does not start with "Open PA" is dropped at once: it is not kept, shown or sent. The sound itself never leaves your Mac. The microphone closes when the screen locks, and what it hears while Open PA itself is speaking is thrown away. It works only while Open PA asks before risky steps, and it never answers a question for you.

A few connections happen without a task, such as checking a key or downloading a speech model you asked for. The check for a new version is off until you turn it on. A saved routine runs by itself only if you give it a time; an AI you allowed may then see its app, as in any task. [The full list](docs/network.md) says what starts each one.

## Changes and questions

Changes to this page are public in the project's history. If a change means that a company gets more, or may do more with it, the app asks for your yes again. Questions: [open an issue](https://github.com/ashokram-si/open-pa/issues). Don't put private data in it. For a security problem, see [SECURITY.md](SECURITY.md).
