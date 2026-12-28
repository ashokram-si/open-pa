import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp
@testable import OpenPAClient

/// Push to talk through the app, with a fake microphone, dictation and brain.
@MainActor @Suite struct TalkTests {
    final class Mic: MicrophoneStreaming {
        var onChunk: ((Data) -> Void)?
        var onLevel: ((Double) -> Void)?
        var deviceID: UInt32?
        var chooseDevice: (() -> UInt32?)?
        var onInterrupt: ((MicInterruption) -> Void)?
        var startError: Error?
        var isOpen = false
        var reopens = 0
        var atStart: () -> Void = {}
        func start() throws {
            atStart()
            if let startError { throw startError }
            isOpen = true
        }
        func stop() { isOpen = false }
        func reopen() { reopens += 1 }
        /// 40 ms chunks of a tone, then a falling end, as finished speech.
        func speak(_ ms: Int = 400, finished: Bool = true) {
            let loud = (0..<(24 * ms)).map { Int16(9000 * sin(2 * .pi * 220 * Double($0) / 24_000)) }
            var c = PCMChunker()
            (c.push(loud) + (finished ? c.push([Int16](repeating: 0, count: 2880)) : [])).forEach { onChunk?($0) }
        }
    }

    final class Run: DictationRun {
        let answer: Result<Heard, Error>
        var bytes = 0
        init(_ a: Result<Heard, Error>) { answer = a }
        func append(_ pcm: Data) { bytes += pcm.count }
        func finish() async throws -> Heard { try answer.get() }
        func cancel() {}
    }

    final class FakeDictation: Dictation {
        var answer: Result<Heard, Error> = .success(Heard("Open Safari", confidence: 0.9))
        var runs: [Run] = []
        var ready = true
        func prepare(_ locale: Locale) async -> Bool { ready }
        func begin(_ locale: Locale) -> DictationRun? {
            guard ready else { return nil }
            runs.append(Run(answer))
            return runs.last
        }
    }

    final class World {
        let mic = Mic()
        let dictation = FakeDictation()
        var sent: [Envelope] = []
        var opened = 0
        var state: AppState!
        var texts: [Envelope] { sent.filter { $0.type == EventType.inputTextAppend } }
        var frames: UInt64 { UInt64(state.session!.connection.sentFrames) }
    }

    func world(speech: String = SpeechChoice.thisMac, brain: String = OpenPA.defaultBrainURL, voiceLocal: Bool? = true,
               microphones: AudioInputListing = CoreAudioInputs()) -> World {
        let w = World()
        KeychainStore.service = "io.github.ashokram-si.openpa.talk-tests"
        let suite = "io.github.ashokram-si.openpa.talk-tests"
        let store = UserDefaults(suiteName: suite)!
        store.removePersistentDomain(forName: suite)
        let s = AppState(store: store, microphones: microphones, mic: w.mic)
        w.state = s
        s.keyIsSaved = { _ in false }
        s.chatgptSignIn = .chatgpt
        s.dictation = w.dictation
        s.brainURL = brain
        s.speechModel = speech
        s.ai.received(Shots.aiList(accepted: ["openai"], keys: ["openai"], on: ["openai"], voice: speech != SpeechChoice.thisMac))
        s.ai.transport = { _ in }
        s.captureMode = .screen
        s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: true)))
        s.startAudioWatch = { _ in { } }
        s.readPermissions = { .init(screenRecording: true, accessibility: true, microphone: .allowed) }
        s.recordReadiness = { _ in }
        s.talkKeyIsDown = { true }
        s.openCommandBox = { w.opened += 1 }
        let session = ClientSession(config: SessionConfig(), overlay: s.overlay)
        session.connection.sentTap = { w.sent.append($0) }
        s.session = session
        s.wire(session)
        s.status = .connected
        s.brainReportsVoiceLocal = voiceLocal
        return w
    }

    func waitFor(_ done: () -> Bool) async {
        for _ in 0..<400 where !done() { try? await Task.sleep(nanoseconds: 5_000_000) }
    }

    // MARK: - On this Mac

    @Test func theDefaultSendsTextAndNoAudio() async throws {
        let w = world()
        w.state.startListening()
        w.mic.speak()
        let frames = w.frames
        #expect(frames <= 1, "only the empty frame that says the user is talking")
        w.state.stopListening()
        await waitFor { !w.texts.isEmpty }
        let t = try #require(w.texts.first).data
        #expect(t["text"]?.string == "Open Safari" && t["spoken"]?.bool == true && t["confidence"]?.double == 0.9)
        #expect(t["pointer"] != nil && t["clipped"] == nil)
        #expect(w.frames == frames && !w.sent.contains { $0.type == EventType.inputAudioEnd })
        #expect(w.state.talk.audio.isEmpty, "the recording is gone once its text is made")
        #expect(w.dictation.runs.map(\.bytes) == [(24 * 400 + 2880) * 2])
    }

    @Test func aPickedCompanyGetsTheAudioThroughTheBrain() {
        let w = world(speech: "openai:gpt-4o-mini-transcribe", voiceLocal: false)
        w.state.startListening()
        w.mic.speak()
        w.state.stopListening()
        #expect(w.dictation.runs.isEmpty && w.frames == 13)
        #expect(w.sent.contains { $0.type == EventType.inputAudioEnd })
    }

    /// A speech-to-text named in the user's own config file wins over the app's default.
    @Test func theBrainsOwnConfiguredSpeechIsUsed() {
        let w = world(voiceLocal: false)
        w.state.startListening()
        w.mic.speak()
        w.state.stopListening()
        #expect(w.dictation.runs.isEmpty && w.sent.contains { $0.type == EventType.inputAudioEnd })
    }

    @Test(arguments: ["", "parakeet:v3"])
    func aBrainOnAnotherComputerNeverGetsTheAudio(speech: String) async {
        for works in [true, false] {
            let w = world(speech: speech, brain: "wss://gpu-box.lan:8765/v1/session")
            if !works { w.dictation.answer = .failure(OnDeviceSpeechError.notOnDevice) }
            w.state.startListening()
            w.mic.speak()
            w.state.stopListening()
            await waitFor { works ? !w.texts.isEmpty : w.state.overlay.model.state == .error }
            #expect(w.frames <= 1 && !w.sent.contains { $0.type == EventType.inputAudioEnd })
            #expect(works == !w.texts.isEmpty)
            if !works { #expect(w.state.answer?.contains("Nothing was sent") == true) }
        }
    }

    @Test func dictationThatFailsFallsBackToTheBrainOnThisMac() async {
        let w = world()
        w.dictation.answer = .failure(OnDeviceSpeechError.notOnDevice)
        w.state.startListening()
        w.mic.speak()
        w.state.stopListening()
        await waitFor { w.sent.contains { $0.type == EventType.inputAudioEnd } }
        #expect(w.sent.contains { $0.type == EventType.inputAudioEnd } && w.texts.isEmpty && w.frames >= 13)
    }

    @Test func anEmptyResultRunsNothing() async {
        for heard in ["", "  \n"] {
            let w = world()
            w.dictation.answer = .success(Heard(heard, confidence: 1))
            w.state.startListening()
            w.mic.speak()
            w.state.stopListening()
            await waitFor { w.state.overlay.model.state == .error }
            #expect(w.state.overlay.model.labelText == AppState.nothingHeard && w.texts.isEmpty)
        }
    }

    final class Inputs: AudioInputListing {
        func inputDevices() -> [AudioInputDevice] {
            [.init(id: 1, uid: "a", name: "Studio Display Microphone"), .init(id: 2, uid: "b", name: "MacBook Pro Microphone")]
        }
        func defaultInput() -> UInt32? { 2 }
    }

    /// A muted or wrong microphone is named, not reported as "No speech heard".
    @Test(arguments: [(nil, "MacBook Pro Microphone"), ("a", "Studio Display Microphone")] as [(String?, String)])
    func anAlmostSilentMicrophoneIsNamed(uid: String?, name: String) async {
        for brain in [false, true] {
            let w = world(microphones: Inputs())
            w.state.companion.microphoneUID = uid
            w.dictation.answer = .success(Heard("", confidence: 1))
            w.state.startListening()
            w.mic.onLevel?(0)
            w.mic.speak()
            w.state.stopListening()
            await waitFor { w.state.overlay.model.state == .error }
            if brain {
                w.state.overlay.model.set(state: .thinking)
                w.state.session!.events.error(ErrorEvent(code: "audio", message: AppState.nothingHeard))
            }
            #expect(w.state.overlay.model.labelText == "Your microphone is almost silent")
            #expect(w.state.answer?.contains(name) == true && w.texts.isEmpty)
        }
    }

    @Test func aMicrophoneWithSoundIsNotBlamed() async {
        let w = world()
        w.dictation.answer = .success(Heard("", confidence: 1))
        w.state.startListening()
        [0, 0.4, 0].forEach { w.mic.onLevel?($0) }
        w.mic.speak()
        w.state.stopListening()
        await waitFor { w.state.overlay.model.state == .error }
        #expect(w.state.overlay.model.labelText == AppState.nothingHeard)
        w.state.startListening()  // the last recording's level doesn't count for this one
        w.state.stopListening()
        #expect(w.state.quietMicrophone == nil)
    }

    // MARK: - The microphone

    @Test func theMicrophoneIsOpenOnlyWhileTheKeysAreDown() {
        let w = world()
        #expect(!w.mic.isOpen)
        w.state.startListening(byKey: true)
        #expect(w.mic.isOpen && w.state.menuBarActivity.displayLabel == .listening)
        w.state.stopListening()
        #expect(!w.mic.isOpen)
        w.mic.speak()  // a late callback
        #expect(w.state.talk.audio.isEmpty)
    }

    @Test func listeningIsShownOnceSoundArrives() {
        let w = world()
        w.state.startListening()
        #expect(w.state.overlay.model.state == .listening && w.state.overlay.model.labelText == AppState.openingMic)
        w.mic.speak(40)
        #expect(w.state.overlay.model.labelText == BuddyState.listening.word)
        w.state.stopListening()
    }

    /// The first words, said while there is no session yet, are not lost.
    @Test func wordsSaidBeforeTheBrainIsThereAreSentWhenItIs() async {
        let w = world()
        w.state.status = .connecting
        w.mic.atStart = { #expect(w.sent.isEmpty, "the microphone opens before anything else") }
        w.state.startListening()
        w.mic.speak()
        w.state.stopListening()
        await waitFor { w.state.heardWaiting != nil }
        #expect(w.texts.isEmpty)
        let session = ClientSession(config: SessionConfig(), overlay: w.state.overlay)
        session.connection.sentTap = { w.sent.append($0) }
        w.state.session = session
        w.state.status = .connected
        w.state.attachTalk(to: session)
        #expect(w.texts.map { $0.data["text"]?.string } == ["Open Safari"])
        #expect(w.state.heardWaiting == nil)
    }

    @Test func aMissedKeyUpClosesTheMicrophone() {
        let w = world()
        var down = false
        w.state.talkKeyIsDown = { down }
        w.state.startListening(byKey: true)
        w.state.checkMicrophoneAudio()
        #expect(w.mic.isOpen, "a key state that was never down proves nothing")
        down = true
        w.state.checkMicrophoneAudio()
        #expect(w.mic.isOpen)
        down = false
        w.state.checkMicrophoneAudio()
        #expect(!w.mic.isOpen && !w.state.listening)
        // The popover's button holds no key.
        w.state.startListening()
        w.state.checkMicrophoneAudio()
        #expect(w.mic.isOpen)
        w.state.stopListening()
    }

    @Test func aMicrophoneThatChangedMidSentenceMakesItAsk() async throws {
        let w = world()
        w.state.startListening()
        w.mic.speak(200)
        w.mic.onInterrupt?(.switched)
        #expect(w.state.listening && w.state.overlay.model.labelText == "Microphone changed")
        w.mic.speak(200)
        w.state.stopListening()
        await waitFor { !w.texts.isEmpty }
        #expect(try #require(w.texts.first).data["clipped"]?.bool == true)
        // The next one starts clean.
        w.state.startListening()
        w.mic.speak()
        w.state.stopListening()
        await waitFor { w.texts.count == 2 }
        #expect(w.texts.last?.data["clipped"] == nil)
    }

    @Test func anUnpluggedMicrophoneEndsTheRecording() async {
        let w = world()
        w.state.startListening()
        w.mic.speak()
        w.mic.onInterrupt?(.lost)
        #expect(!w.state.listening)
        await waitFor { !w.texts.isEmpty }
        #expect(w.texts.first?.data["clipped"]?.bool == true)
        // Nothing said before it went: say what happened.
        let quiet = world()
        quiet.state.startListening()
        quiet.mic.onInterrupt?(.lost)
        await waitFor { quiet.state.overlay.model.state == .error }
        #expect(quiet.state.overlay.model.labelText == AppState.micGone && quiet.texts.isEmpty)
    }

    @Test func aRefusedOrMissingMicrophoneSaysSo() {
        let w = world()
        w.state.readPermissions = { .init(screenRecording: true, accessibility: true, microphone: .denied) }
        w.state.startListening()
        #expect(!w.mic.isOpen && !w.state.listening && w.state.overlay.model.state == .error)
        let none = world()
        none.mic.startError = MicError.noMicrophone
        none.state.startListening()
        #expect(!none.state.listening && none.state.overlay.model.labelText == "No microphone connected")
    }

    // MARK: - Fix a misheard request

    func heard(_ w: World, _ text: String, _ status: String) {
        w.state.session!.handle(Envelope(type: EventType.speechHeard, ts: 0, data: ["text": .string(text), "status": .string(status)]))
    }

    @Test func aCutShortOrUnsureRequestWaitsInTheBoxAndReturnRunsIt() {
        for status in ["cut", "unsure"] {
            let w = world()
            heard(w, "Send an email to", status)
            #expect(w.state.draft == "Send an email to" && w.opened == 1 && w.texts.isEmpty)
            #expect(w.state.overlay.model.state == .error)
            w.state.draft += " Sam"
            w.state.ask(w.state.draft)
            #expect(w.texts.map { $0.data["text"]?.string } == ["Send an email to Sam"])
            #expect(w.texts[0].data["corrects"]?.bool == true && w.texts[0].data["spoken"] == nil)
            #expect(w.state.heard == nil && !w.state.correcting && w.state.draft.isEmpty)
        }
    }

    @Test func aRunningRequestIsShownAndCanBeFixedInOneStep() {
        let w = world()
        heard(w, "Open Sopari", "run")
        #expect(w.state.heard?.text == "Open Sopari" && w.state.draft.isEmpty && w.opened == 0)
        w.state.editHeard()
        #expect(w.state.draft == "Open Sopari")
        w.state.ask("Open Safari")
        #expect(w.texts.last?.data["corrects"]?.bool == true)
        w.state.ask("Scroll down")
        #expect(w.texts.last?.data["corrects"] == nil, "an ordinary request after that")
    }

    @Test func textTheUserIsTypingIsNotReplaced() {
        let w = world()
        w.state.draft = "my own words"
        heard(w, "Open the", "cut")
        #expect(w.state.draft == "my own words" && w.state.heard?.text == "Open the")
    }

    private func question(_ w: World, _ heard: String = "I'll do that", _ text: String = "undo that") {
        w.state.session!.handle(Envelope(type: EventType.speechHeard, ts: 0, data: [
            "text": .string(text), "status": .string("unsure"), "heard": .string(heard),
        ]))
    }

    /// Most of what sounds like an undo is not one: the question must not get in the way.
    @Test func anUnclearUndoIsAskedWithoutTakingTheKeyboard() {
        let w = world()
        var end: [() -> Void] = []
        w.state.questionTimer = { s, run in #expect(s <= 10); end.append(run) }
        w.state.draft = "my own words"
        question(w)
        #expect(w.texts.isEmpty && w.opened == 0 && w.state.draft == "my own words" && !w.state.correcting)
        #expect(w.state.overlay.model.labelText == "Undo that? ⌃⇧⌘Z shows it")
        #expect(AppState.heardNote(w.state.heard!).contains("I'll do that"))
        w.state.ask("my own words")  // Return in the box sends what is in the box, never the answer
        #expect(w.texts.map { $0.data["text"]?.string } == ["my own words"] && w.texts[0].data["corrects"] == nil)
        question(w)
        end.forEach { $0() }
        #expect(w.state.heard == nil && w.state.overlay.model.labelText != "Undo that? ⌃⇧⌘Z shows it", "it goes away by itself")
        #expect(w.texts.count == 1)
    }

    /// "Tight hello world": nothing ran, and Return runs what was probably meant.
    @Test func aMisheardCommandWaitsInTheBoxWithTheWordsItWasMeantToBe() {
        let w = world()
        question(w, "Tight hello world", "type hello world")
        #expect(w.texts.isEmpty && w.opened == 1 && w.state.draft == "type hello world")
        #expect(AppState.heardNote(w.state.heard!) == "Type hello world? Heard: \u{201C}Tight hello world\u{201D}. Nothing ran.")
        w.state.ask(w.state.draft)
        #expect(w.texts.map { $0.data["text"]?.string } == ["type hello world"] && w.texts[0].data["corrects"]?.bool == true)
        question(w, "Tight hello world", "type hello world")
        w.state.editHeard()
        #expect(w.state.draft == "Tight hello world", "Edit gives the words that were heard")
        question(w, "Tight hello world", "type hello world")
        w.state.answerHeard()
        #expect(w.texts.count == 2 && w.state.draft != "type hello world")
        // Words being typed stay.
        w.state.draft = "my own words"
        question(w, "Tight hello world", "type hello world")
        #expect(w.state.draft == "my own words")
    }

    @Test func anOlderQuestionsTimerDoesNotEndANewerOne() {
        let w = world()
        var end: [() -> Void] = []
        w.state.questionTimer = { _, run in end.append(run) }
        question(w)
        question(w, "I do", "undo")
        end[0]()
        #expect(w.state.heard?.heard == "I do")
        end[1]()
        #expect(w.state.heard == nil)
    }

    @Test func theButtonAnswersTheUndoQuestionAndKeepsTheDraft() {
        let w = world()
        w.state.questionTimer = { _, _ in }
        w.state.draft = "my own words"
        question(w)
        w.state.answerHeard()
        #expect(w.texts.map { $0.data["text"]?.string } == ["undo that"])
        #expect(w.state.draft == "my own words" && !w.state.correcting && w.state.heard == nil)
        question(w)
        w.state.editHeard()
        #expect(w.state.draft == "I'll do that", "Edit gives the words that were heard")
    }

    @Test func talkingAgainDropsTheUndoQuestion() {
        let w = world()
        w.state.questionTimer = { _, _ in }
        w.state.draft = "my own words"
        question(w, "I do")
        w.state.startListening()
        #expect(w.state.heard == nil && w.state.draft == "my own words" && !w.state.correcting && w.texts.isEmpty)
    }

    /// The shortcut is the yes to look, not the yes to undo.
    @Test func theUndoShortcutAsksTheBrainOnlyToShow() {
        let w = world()
        w.state.questionTimer = { _, _ in }
        w.state.receipts.connected(undo: true)
        question(w)
        for _ in 0..<5 { w.state.undoShortcutPressed() }
        #expect(w.state.heard == nil && w.sent.filter { $0.type == EventType.undoPreview }.count == 1)
        #expect(!w.sent.contains { $0.type == EventType.undoRequest } && w.texts.isEmpty)
    }

    @Test func theYesNamesTheTaskAndLetsTheBrainAskAboutAnOldOne() {
        let w = world()
        w.state.receipts.connected(undo: true)
        var clock = 0.0
        w.state.receipts.now = { clock }
        w.state.undoShortcutPressed()
        w.state.receipts.received(Receipt(task: "t1", request: "Type hello", outcome: "finished", provider: "Gemini", local: false, sent: [:], started: 0,
                                          lines: [ReceiptLine(text: "Typed 5 characters", state: "done", canUndo: true, approved: false)]))
        clock = 1
        w.state.receipts.confirmAsked()
        let sent = w.sent.filter { $0.type == EventType.undoRequest }
        #expect(sent.count == 1 && sent.first?.data["task"] == .string("t1") && sent.first?.data["ask_old"] == .bool(true))
    }

    @Test func whatTheOtherRecognizerWroteGoesToTheBrain() async {
        let w = world()
        w.dictation.answer = .success(Heard("I'll do that", confidence: 0.6, alternatives: ["Undo that."]))
        w.state.startListening()
        w.mic.speak()
        w.state.stopListening()
        await waitFor { !w.texts.isEmpty }
        #expect(w.texts.first?.data["alternatives"] == .array([.string("Undo that.")]))
    }

    /// An empty list, not nothing: it says that nobody else heard an undo.
    @Test func theBrainIsToldThatThereWasOnlyOneRecognizer() async {
        let w = world()
        w.dictation.answer = .success(Heard("And do that", confidence: 0.9))
        w.state.startListening()
        w.mic.speak()
        w.state.stopListening()
        await waitFor { !w.texts.isEmpty }
        #expect(w.texts.first?.data["alternatives"] == .array([]))
    }

    // MARK: - Spoken replies

    final class Voice: SpeechEngine {
        let name = "fake"
        var stoppedAt: ContinuousClock.Instant?
        func speak(_ text: String) {}
        func stop() { stoppedAt = .now }
    }

    /// The stop is the first thing a key press does, before the microphone opens.
    @Test func theTalkKeySilencesTheReplyAtOnce() throws {
        var worst = Duration.zero
        for _ in 0..<20 {
            let w = world()
            let voice = Voice()
            w.state.session!.speaker = voice
            w.mic.atStart = { #expect(voice.stoppedAt != nil) }
            let pressed = ContinuousClock.now
            w.state.startListening(byKey: true)
            worst = max(worst, try #require(voice.stoppedAt) - pressed)
            w.state.stopListening()
        }
        #expect(worst < .milliseconds(200), "\(worst)")
    }
}
