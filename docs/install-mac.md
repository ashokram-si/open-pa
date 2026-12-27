# Install Open PA on a Mac

For a Mac with an Apple chip (M1 or newer) and macOS 14 or later. Written for macOS 27.

There is nothing to download yet. This page is for the first release.

## Install

1. Open `OpenPA.dmg`.
2. Drag **Open PA** onto **Applications**.
3. Open **Open PA** from your Applications folder.

## The first time: "Apple cannot check it"

Your Mac will not open it straight away. It says that Apple cannot check Open PA for malicious software.

**Why.** Apple checks apps for developers who pay for its developer programme. Open PA is free and does not have that check yet. The message does not mean something was found. It means that nobody at Apple looked. If you would rather wait for a version that Apple has checked, that is a good choice.

**Only go on if** you got the file from the Open PA page on GitHub. Apple says that opening apps this way is the most common way a Mac gets infected.

1. In the message, click **Done**. Do not click Move to Trash.
2. Open the **Apple menu**, then **System Settings**, then **Privacy & Security**.
3. Scroll down to **Security**. Next to the line about Open PA, click **Open Anyway**. The button is there for about an hour after you tried to open the app. If it is gone, open Open PA again first.
4. Type the password you use to log in to your Mac.
5. If your Mac asks once more, click **Open**.

You do this once. After that, Open PA opens like any other app. A new version asks again.

Nothing else is needed. Do not turn off your Mac's protection, and do not paste a command into Terminal to get past this message, whoever tells you to. We will never ask for that.

**If it says the app is damaged or will harm your computer,** stop. Move it to the Trash and tell us. Those are different messages, and there is no safe way around them.

Apple's own pages: [Open a Mac app from an unknown developer](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unknown-developer-mh40616/mac) and [Safely open apps on your Mac](https://support.apple.com/en-us/102445).

## After an update

Expect to allow Open PA again under **Screen & System Audio Recording**, **Accessibility** and **Microphone**. Your Mac remembers a permission together with the app's signature, and a version without Apple's certificate gets a new one each time. It may also ask for your login password before Open PA can read your saved AI keys.

If a switch is already on but Open PA says it has no access, select Open PA in that list, remove it with the minus button, then open Open PA and allow it again.

## Check your download

The release page shows a long code for `OpenPA.dmg` in the file `SHA256SUMS`. If you like, compare it: open Terminal, type `shasum -a 256 ` with a space after it, drag the file into the window and press Return. The two codes must be the same.

## Remove it

Quit Open PA, then drag it from Applications to the Trash.
