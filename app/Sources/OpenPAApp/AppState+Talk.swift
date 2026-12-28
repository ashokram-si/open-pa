import AppKit
import OpenPAClient
import OpenPACore

/// Push to talk: the microphone is open from key down to key up and never
/// otherwise. The words are made on this Mac unless the user picked a company
/// for it by name (`SpeechChoice`); then the audio goes to the brain.
extension AppState {
    static let openingMic = "Starting the microphone"
    static let talkTooLong = "Over 120 s. Say it in parts."
    static let micGone = "Microphone disconnected"
    static let nothingHeard = "No speech heard"

    var speechLocale: Locale { SpeechFallback.locale(voiceLanguage: voiceLanguage) }

    /// The brain in Settings > Models is a program on this Mac.
    var brainIsOnThisMac: Bool { BrainLaunch.localEndpoint(brainURL) != nil }

    /// macOS makes the words in this app. A brain on this Mac that reports
    /// another speech-to-text has one named in the user's own config file:
    /// that one is used. A brain on another computer never gets audio while
    /// the voice is set to stay on this Mac.
    var transcribesHere: Bool {
        if !brainIsOnThisMac { return voiceKeptLocal }
        return speechModel == SpeechChoice.thisMac && !voiceLocal && brainReportsVoiceLocal != false
    }

    /// Finds out whether macOS has the language ready. Downloads nothing.
    func prepareDictation() {
        guard let dictation else { return }
        (dictation as? AppleDictation)?.words = BrainLaunch.Voice.words(speechWords)
        let locale = speechLocale
        Task { _ = await dictation.prepare(locale) }
    }

    static func micProblem(_ error: Error) -> String {
        error as? MicError == .noMicrophone ? "No microphone connected" : "Microphone unavailable"
    }

    // MARK: - Key down

    /// `byKey`: the talk shortcut is held. In Live mode the mic is already open.
    /// `dictate`: the words are typed into the field in use, and never run.
    func startListening(byKey: Bool = false, dictate: Bool = false) {
        session?.stopSpeaking()  // the talk shortcut silences Open PA at once
        testVoice?.stop()
        guard !listening, !live else { return }
        guard disclosureAccepted else { needsDisclosure = true; showDisclosure(); return }
        // A company turns speech into text only when it is picked and allowed.
        if let service = speechService, !service.accepted, !transcribesHere {
            notify(CompanionNotice(short: "Allow this voice service in Settings",
                                   full: "Your voice would go to \(service.receiver). You haven't allowed that yet, so nothing was recorded. Allow it in Settings > Voice, or pick On this Mac there."),
                   state: .error)
            return
        }
        if dictate, !transcribesHere {
            notify(CompanionNotice(short: "Dictation needs speech on this Mac",
                                   full: "Typing what you say works with macOS dictation only. Pick On this Mac in Settings > Voice. Nothing was recorded."),
                   state: .error)
            return
        }
        // A denied microphone records silence: say so instead of showing Listening.
        if let problem = checkReadiness(for: .spoken) {
            notify(CompanionNotice(short: problem.short, full: problem.full), state: .error)
            return
        }
        talkWork?.cancel()
        heardWaiting = nil
        heard = nil
        if correcting { draft = ""; correcting = false }
        talkByKey = byKey
        dictating = dictate
        sawTalkKeyDown = false
        // The microphone first: everything after it can take a moment (a
        // brain that starts, a session that connects), and the user talks now.
        mic.deviceID = chosenMicrophone
        let here = transcribesHere
        talk.begin(here ? dictation?.begin(speechLocale) : nil, route: here ? .here : .brain)
        beginAudioCapture(requiresLive: false)
        do {
            try mic.start()
        } catch {
            endAudioCapture()
            dropTalk()
            overlay.model.showError(Self.micProblem(error))
            return
        }
        listening = true
        overlay.model.set(state: .listening, text: microphoneHasSound ? nil : Self.openingMic)
        if status != .connecting, session == nil || status != .connected { connect() }
        session?.resumeInput()
        if let session, status == .connected { attachTalk(to: session) }
        prepareDictation()  // for the next one, if the language was not ready
    }

    /// The first sound came in: from here on nothing said is lost.
    func microphoneHears() {
        guard listening || live, overlay.model.labelText == Self.openingMic else { return }
        overlay.model.set(state: .listening, text: BuddyState.listening.word)
    }

    /// The keys are up but their event never came (another app took it, the
    /// Mac was locked): the microphone must not stay open. Trusted only after
    /// the key was seen down in this recording.
    func keyUpWasMissed() -> Bool {
        guard talkByKey else { return false }
        if talkKeyIsDown() { sawTalkKeyDown = true; return false }
        return sawTalkKeyDown
    }

    // MARK: - While it is open

    /// The connected brain: it gets the audio when it is the one to
    /// transcribe, or only the news that the user is talking.
    func attachTalk(to s: ClientSession) {
        guard listening || talk.release != nil else { return }
        if dictating {  // the brain hears of it only when there is something to type
            if let waiting = heardWaiting { type(waiting.heard, in: s) }
            return
        }
        if talk.route == .here, brainIsOnThisMac, !transcribesHere {
            talkWork?.cancel()
            talk.useBrain()  // the user's config file names another speech-to-text
        }
        if talk.route == .here {
            if let waiting = heardWaiting {
                heardWaiting = nil
                s.sendHeard(waiting.heard, waiting.release)
                talk.clear()
            } else {
                s.talkStarted()
            }
            return
        }
        s.beginTalk()
        talk.attach { [weak self] in self?.sendToBrain($0) }
        if let release = talk.release {
            s.endAudio(release)
            dropTalk()
        }
    }

    func microphoneInterrupted(_ what: MicInterruption) {
        switch what {
        case .switched:
            talkInterrupted = true  // a moment is missing: asked about, not run
            guard listening || live, overlay.model.state == .listening else { return }
            overlay.model.set(state: .listening, text: "Microphone changed")
        case .lost:
            if live {
                endLive(notify: true)
                overlay.model.showError(Self.micGone)
                return
            }
            guard listening else { return }
            talkInterrupted = true
            stopListening()
        }
    }

    // MARK: - Key up

    func stopListening() {
        guard listening, !live else { return }
        mic.stop()
        endAudioCapture()
        listening = false
        talk.end(pointer: Displays.pointer, lost: talkInterrupted)
        let interrupted = talkInterrupted
        talkInterrupted = false
        overlay.model.set(state: .thinking)
        if talk.route == .brain {
            if let session, status == .connected, let release = talk.release {
                session.endAudio(release)
                dropTalk()
            }  // else attachTalk sends it all once the brain is there
            return
        }
        talkWork = Task { @MainActor [weak self] in
            guard let self else { return }
            let outcome = await self.talk.finish()
            guard !Task.isCancelled, self.talk.route == .here, let release = self.talk.release else { return }
            switch outcome {
            case .heard where self.dictating && interrupted:
                self.dropTalk()
                self.overlay.model.showError(Self.micGone)  // a word may be missing
            case .heard(let h) where !h.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty:
                self.deliver(h, release)
            case .heard, .nothing:
                self.dropTalk()
                if !interrupted, let quiet = self.quietMicrophone {
                    self.notify(quiet, state: .error)
                } else {
                    self.overlay.model.showError(interrupted ? Self.micGone : Self.nothingHeard)
                }
            case .failed:
                await self.transcribeAnotherWay(release)
            }
        }
    }

    /// Hands-free words go the way of push to talk: as spoken words, so a
    /// step that can't be undone asks.
    func sendWoken(_ h: Heard) {
        session?.stopSpeaking()
        heard = nil
        if correcting { draft = ""; correcting = false }
        dictating = false
        talk.begin(nil, route: .here)
        talk.end(pointer: Displays.pointer)
        guard let release = talk.release else { return }
        overlay.model.set(state: .thinking)
        deliver(h, release)
        if heardWaiting != nil, status != .connecting { connect() }
    }

    private func deliver(_ h: Heard, _ release: PushToTalk.Release) {
        if !dictating, LoginWords.asks(h.text) {  // opens the list; a voice never fills anything in
            dropTalk()
            overlay.model.set(state: .idle)
            openLogins()
            openCommandBox()
            return
        }
        if dictating, let session, status == .connected {
            type(h, in: session)
        } else if let session, status == .connected {
            session.sendHeard(h, release)
            dropTalk()
        } else {
            heardWaiting = (h, release)
        }
    }

    /// Dictation could not do it. On this Mac still: the brain here tries the
    /// speech model downloaded in Settings, then asks this app for Apple's
    /// older recognizer. With a brain elsewhere, that recognizer right away.
    private func transcribeAnotherWay(_ release: PushToTalk.Release) async {
        if dictating {  // the brain would run the words
            dropTalk()
            notify(CompanionNotice(short: "Dictation is not ready",
                                   full: "This Mac could not turn your voice into text. Settings > Voice shows what is missing. Nothing was typed."),
                   state: .error)
            return
        }
        if brainIsOnThisMac {
            talk.useBrain()
            if let session, status == .connected { attachTalk(to: session) }
            return
        }
        let pcm = talk.audio
        let recognizer = session?.config.onDeviceSpeech
        var text = ""
        if let recognizer, await SpeechFallback.choose(brainAsked: true, recognizer: recognizer, locale: speechLocale,
                                                       hasAudio: !pcm.isEmpty) == .appleOnDevice {
            text = (try? await recognizer.transcribe(pcm, locale: speechLocale)) ?? ""
        }
        guard !Task.isCancelled else { return }
        if text.isEmpty {
            dropTalk()
            notify(CompanionNotice(short: "Speech to text is not ready",
                                   full: "This Mac could not turn your voice into text. Settings > Voice shows what is missing. Nothing was sent. You can type instead."),
                   state: .error)
        } else {
            deliver(Heard(text), release)
        }
    }

    // MARK: - Dictation

    static let secretField = CompanionNotice(short: "Not typed: this may be a password field",
                                             full: "Open PA never dictates into a password field, and it could not tell that this is another kind. Nothing was typed.")

    /// The words go through the same checks as any typing, in the current
    /// mode, and undo takes them out again.
    private func type(_ h: Heard, in s: ClientSession) {
        dropTalk()
        guard !fieldMayBeSecure() else { return notify(Self.secretField, state: .error) }
        dictationPending = s.insertAnswer(h.text)
        if !dictationPending { overlay.model.showError(Self.nothingHeard) }
    }

    func dictationFinished(ok: Bool, dryRun: Bool) {
        if ok, !dryRun { return overlay.model.set(state: .idle) }
        // A refusal has already said why.
        guard dryRun || overlay.model.state != .error else { return }
        overlay.model.showError(dryRun ? "Dry run: nothing was typed" : "Nothing was typed")
    }

    func dropTalk() {
        talkWork?.cancel()
        talkWork = nil
        heardWaiting = nil
        talk.clear()
    }

    // MARK: - What was heard

    /// The command box shows the words. When they do not run, they are ready
    /// to fix: Return sends them.
    func showHeard(_ h: SpeechHeard) {
        heard = h
        guard h.status != .run else { return }
        if h.heard != nil, h.text.hasPrefix("undo") || h.text.hasPrefix("cancel") { return askQuietly(h) }
        if draft.isEmpty {
            // Return runs what was probably meant; Edit has the words as heard.
            draft = h.text
            correcting = true
        }
        let short = h.status == .cut ? "That was cut short: check it" : "Not sure I heard that: check it"
        if overlay.model.confirm == nil {
            overlay.model.set(state: .error, text: short)  // never over a question the user has to answer
        }
        openCommandBox()
    }

    func editHeard() {
        guard let h = heard else { return }
        draft = h.heard ?? h.text
        correcting = true
    }

    /// Words that only sound like an undo: a few words beside the pointer,
    /// which go away by themselves. Most of the time it was not one, so the
    /// box does not open, and the keyboard and what is being typed stay as
    /// they are. The undo shortcut, or Undo in the box, is the yes.
    private func askQuietly(_ h: SpeechHeard) {
        questionTurn += 1
        let mine = questionTurn
        let text = Self.question(h.text, keys: workingUndoShortcut?.display)
        if overlay.model.confirm == nil { overlay.model.set(state: .error, text: text) }
        questionTimer(Self.questionStays) { [weak self] in
            guard let self, self.questionTurn == mine, self.heard?.heard != nil, !self.correcting else { return }
            self.heard = nil
            if self.overlay.model.confirm == nil, self.overlay.model.labelText == text { self.overlay.model.set(state: .idle) }
        }
    }

    static let questionStays: Double = 8

    /// The button beside the question in the command box.
    func answerHeard() {
        guard let h = heard, h.heard != nil else { return }
        let typed = draft == h.text ? "" : draft
        correcting = true
        ask(h.text)
        if draft.isEmpty { draft = typed }  // half typed words are not part of the answer
    }

    /// The undo shortcut: shows what the last task changed. Undoes nothing.
    func undoShortcutPressed() {
        if heard?.heard != nil { heard = nil }
        receipts.askUndo()
    }

    /// "undo the last one" -> "Undo the last one? ⌃⇧⌘Z shows it"
    static func question(_ text: String, keys: String? = nil) -> String {
        let q = text.prefix(1).uppercased() + text.dropFirst() + "?"
        guard text.hasPrefix("undo"), let keys else { return q }
        return Words.say("heard.ask_keys", "\(q) \(keys) shows it", ["question": q, "keys": keys])
    }

    static func heardNote(_ h: SpeechHeard) -> String {
        if let words = h.heard { return Words.say("heard.nothing_ran", "\(question(h.text)) Heard: \u{201C}\(words)\u{201D}. Nothing ran.",
                                                      ["question": question(h.text) + " " + Words.say("heard.said", "", ["text": words]) + "."]) }
        switch h.status {
        case .run: return "Heard"
        case .cut: return Words.say("heard.cut", "This was cut short, so nothing ran. Finish it and press Return.")
        case .unsure: return Words.say("heard.unsure", "Not sure this is what you said, so nothing ran. Fix it, or press Return if it is right.")
        }
    }
}
