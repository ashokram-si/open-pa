import AVFoundation
import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp
@testable import OpenPAClient

/// Hands-free (freefall 145): what counts as the name, what is dropped, and
/// that nothing goes out before it. No microphone is opened.
@MainActor @Suite(.serialized) struct WakeTests {
    typealias Mic = TalkTests.Mic

    @Test func onlyWordsAfterTheNameAreForOpenPA() {
        let yes = ["Open PA, scroll down": "scroll down", "Hey Open PA scroll down.": "scroll down.", "OpenPA": "", "Open P.A.": "",
                   "open P A. What time is it?": "What time is it?", "Okay, open pa: stop": "stop", "open-pa undo that": "undo that"]
        for (said, want) in yes { #expect(WakeWords.command(said) == want, "\(said)") }
        for said in ["", "Open Pages", "Open the PA system", "open past invoices", "Open Safari", "I told Open PA to stop",
                     "Please open pa", "Reopen PA", "open paint"] {
            #expect(WakeWords.command(said) == nil, "\(said)")
        }
        let h = WakeWords.heard(Heard("Open PA undo that", confidence: 0.7, alternatives: ["Open PA and do that", "Open bar undo that"]))
        #expect(h == Heard("undo that", confidence: 0.7, alternatives: ["and do that"]))
        #expect(WakeWords.heard(Heard("Open bar", alternatives: ["Open PA delete it"])) == nil, "the name has to be in its own words")
    }

    @Test func onlyWordsThatStopAnswerAQuestion() {
        for s in ["no", "Stop.", "cancel that", "Don't send it"] { #expect(WakeWords.stops(s), "\(s)") }
        for s in ["yes", "yes, send it", "ok", "no problem, go ahead and send it", "send", ""] { #expect(!WakeWords.stops(s), "\(s)") }
    }

    static func tone(_ ms: Int, _ size: Double = 9000) -> Data {
        var d = Data()
        for i in 0..<(24 * ms) { withUnsafeBytes(of: Int16(size * sin(2 * .pi * 220 * Double(i) / 24_000)).littleEndian) { d.append(contentsOf: $0) } }
        return d
    }

    @Test func speechIsCutAtTheQuietAndLongTalkIsDropped() {
        var c = UtteranceCutter()
        #expect(c.push(Self.tone(2000, 0)).isEmpty)
        #expect(c.push(Self.tone(900)).isEmpty, "not over yet")
        let one = c.push(Self.tone(1000, 0))
        #expect(one.count == 1)
        let ms = (one.first?.count ?? 0) / 48
        #expect((1900...2100).contains(ms), "300 ms before, 900 of speech, 800 of quiet: \(ms)")
        #expect(c.push(Self.tone(90) + Self.tone(1000, 0)).isEmpty, "a click")
        #expect(c.push(Self.tone(14_000) + Self.tone(1000, 0)).isEmpty, "a film")
        #expect(c.push(Self.tone(500) + Self.tone(1000, 0)).count == 1, "and it works again after it")
    }

    func on(_ dictation: TalkTests.FakeDictation, wake: Bool = true) async -> (AppState, Mic, () -> [Envelope], TalkTests.World) {
        let w = TalkTests().world(), s = w.state!, mic = Mic()
        s.dictation = dictation
        s.isAway = { false }
        s.wakeMicrophone = { mic }
        if wake {
            s.setWake(true)
            await TalkTests().waitFor { s.wakeListening }
        }
        return (s, mic, { w.texts }, w)
    }

    /// Speech, then the quiet that ends it, and time to read it.
    func say(_ mic: Mic, _ words: String, _ d: TalkTests.FakeDictation, _ s: AppState) async {
        d.answer = .success(Heard(words, confidence: 0.9))
        let before = d.runs.count
        mic.onChunk?(Self.tone(600))
        mic.onChunk?(Self.tone(1000, 0))
        await TalkTests().waitFor { d.runs.count > before }
        try? await Task.sleep(nanoseconds: 30_000_000)
    }

    @Test func offMeansNoMicrophone() async {
        let (s, mic, _, _) = await on(TalkTests.FakeDictation(), wake: false)
        s.updateWake()
        #expect(!s.wakeOn && !mic.isOpen && s.wake == nil && !s.wakeListening)
    }

    @Test func theNameAndARequestGoOutAsSpokenWords() async throws {
        let d = TalkTests.FakeDictation()
        let (s, mic, texts, w) = await on(d)
        #expect(s.wakeListening && mic.isOpen)
        let frames = w.frames
        await say(mic, "Did you see the game yesterday?", d, s)
        #expect(texts().isEmpty && s.draft.isEmpty && s.heard == nil, "not for Open PA: nothing is sent or shown")
        await say(mic, "Open PA, scroll down", d, s)
        let ask = try #require(texts().first).payload(InputTextAppend.self)
        #expect(ask.text == "scroll down" && ask.spoken == true && texts().count == 1)
        #expect(w.frames == frames, "no sound goes to the brain")
        #expect(mic.isOpen && s.wakeListening, "and it goes on listening")
    }

    @Test func theNameAloneWaitsForTheRequest() async throws {
        let d = TalkTests.FakeDictation()
        let (s, mic, texts, _) = await on(d)
        var over: (() -> Void)?
        s.questionTimer = { _, run in over = run }
        await say(mic, "Open PA", d, s)
        #expect(s.overlay.model.labelText == AppState.wakeReply && texts().isEmpty)
        await say(mic, "scroll down", d, s)
        #expect(try texts().last?.payload(InputTextAppend.self).text == "scroll down")
        await say(mic, "scroll up", d, s)
        #expect(texts().count == 1, "only the first words after the name")
        await say(mic, "Open PA", d, s)
        over?()
        await say(mic, "scroll up", d, s)
        #expect(texts().count == 1, "after 8 seconds the name is needed again")
    }

    @Test func itNeverSaysYes() async throws {
        let d = TalkTests.FakeDictation()
        let (s, mic, texts, _) = await on(d)
        try #require(s.session).confirm(ConfirmRequest(confirmID: "c1", cmdID: nil, summary: "press Send", countdown: 30))
        #expect(s.overlay.model.confirm != nil)
        for words in ["Open PA, yes", "Open PA, send it", "Open PA yes, go ahead"] { await say(mic, words, d, s) }
        #expect(texts().isEmpty && s.overlay.model.confirm != nil)
        await say(mic, "Open PA, no", d, s)
        #expect(try texts().last?.payload(InputTextAppend.self).text == "no")
    }

    @Test func itNeverAnswersAnAIsQuestion() async throws {
        let d = TalkTests.FakeDictation()
        let (s, mic, texts, _) = await on(d)
        for words in ["Open PA, yes", "Open PA, okay", "Open PA, go ahead", "Open PA, do it please"] { await say(mic, words, d, s) }
        #expect(texts().isEmpty, "a bare yes is never a request")
        s.tasks = [TaskRecord(id: "1", run: "x/1", title: "write to Bob", state: "done", started: Date(), ended: Date(),
                              mode: "background", notes: ["Should I send it to Bob?"], needsAnswer: true)]
        try #require(s.tasks.first?.question != nil)
        await say(mic, "Open PA, send it to Bob", d, s)
        #expect(texts().isEmpty)
        await say(mic, "Open PA, stop", d, s)
        #expect(texts().count == 1)
    }

    @Test func itNeedsTheQuestionsBeforeRiskySteps() async {
        let d = TalkTests.FakeDictation()
        let (s, mic, _, _) = await on(d)
        s.confirmRisky = false
        #expect(!mic.isOpen && !s.wakeListening && s.wakeNote?.contains("risky") == true)
        s.confirmRisky = true
        await TalkTests().waitFor { s.wakeListening }
        #expect(mic.isOpen)
    }

    @Test func itsOwnVoiceNeverWakesIt() async throws {
        final class Flag: @unchecked Sendable { let lock = NSLock(); var on = false
            var value: Bool { get { lock.withLock { on } } set { lock.withLock { on = newValue } } } }
        let d = TalkTests.FakeDictation(), mic = Mic(), speaking = Flag()
        d.answer = .success(Heard("Open PA, restart the computer", confidence: 0.9))
        var got = 0
        let w = WakeListener(mic: mic, make: { d.begin(Locale(identifier: "en-US")) }, busy: { false }, deaf: { speaking.value })
        w.onWake = { _ in got += 1 }
        try w.start(device: nil)
        defer { w.stop() }
        speaking.value = true
        mic.onChunk?(Self.tone(900))
        speaking.value = false  // the line is over before the quiet that ends the recording
        mic.onChunk?(Self.tone(1000, 0))
        mic.onChunk?(Self.tone(400))
        speaking.value = true  // it starts to speak over the user
        mic.onChunk?(Self.tone(300))
        speaking.value = false
        mic.onChunk?(Self.tone(1000, 0))
        try await Task.sleep(nanoseconds: 60_000_000)
        #expect(d.runs.isEmpty && got == 0)
        mic.onChunk?(Self.tone(600))
        mic.onChunk?(Self.tone(1000, 0))
        await TalkTests().waitFor { got == 1 }
        #expect(got == 1, "and it listens again afterwards")

        let v = OwnVoice(), who = NSObject()
        #expect(!v.heard(at: 10))
        v.start(who)
        #expect(v.heard(at: 10))
        v.end(who, at: 20)
        #expect(v.heard(at: 20.3) && !v.heard(at: 20.6))
        v.end(who, at: 30)
        #expect(!v.heard(at: 30.1), "an end without a start changes nothing")
    }

    @Test func theLockClosesItEvenWhenMacOSIsSlowToSaySo() async {
        let (s, mic, _, _) = await on(TalkTests.FakeDictation())
        s.userLeft(true)  // isAway still answers false
        #expect(!mic.isOpen && !s.wakeListening)
    }

    @Test func theTalkKeysAndTheLockComeFirst() async {
        let d = TalkTests.FakeDictation()
        let (s, mic, texts, _) = await on(d)
        s.listening = true
        let runs = d.runs.count
        mic.onChunk?(Self.tone(600) + Self.tone(1000, 0))
        try? await Task.sleep(nanoseconds: 50_000_000)
        #expect(d.runs.count == runs && texts().isEmpty, "the keys are held: that recording is not read twice")
        s.listening = false
        s.isAway = { true }
        s.userLeft(true)
        #expect(!mic.isOpen && !s.wakeListening)
        s.isAway = { false }
        s.userLeft(false)
        await TalkTests().waitFor { s.wakeListening }
        #expect(mic.isOpen)
        s.setWake(false)
        #expect(!mic.isOpen && !s.wakeListening && !s.defaults.bool(forKey: "wakeWord"))
    }

    @Test func aCompanyNeverGetsTheOpenMicrophone() async {
        let d = TalkTests.FakeDictation()
        let (s, mic, _, _) = await on(d)
        s.speechModel = HostedSpeech.all[0].id
        #expect(!mic.isOpen && !s.wakeListening && s.wakeNote != nil)
    }

    @Test func aMissingMicrophoneOrLanguageIsSaid() async {
        let d = TalkTests.FakeDictation()
        d.ready = false
        let (s, mic, _, _) = await on(d, wake: false)
        s.setWake(true)
        await TalkTests().waitFor { s.wakeNote != nil }
        #expect(!mic.isOpen && s.wakeNote?.contains("speech file") == true)
        d.ready = true
        mic.startError = MicError.noMicrophone
        s.setWake(true)
        await TalkTests().waitFor { s.wakeNote == "No microphone connected" }
        #expect(s.wakeNote == "No microphone connected" && !s.wakeListening)
    }

    /// macOS's own dictation on files from `say`: nothing is played.
    @Test(.enabled { await AppleDictation.files(Locale(identifier: "en-US")) == .ready })
    func realSpeechIsReadOnThisMac() async throws {
        let en = Locale(identifier: "en-US"), dictation = AppleDictation()
        #expect(await dictation.prepare(en))
        let mic = Mic()
        var got: [String] = []
        let w = WakeListener(mic: mic, make: { dictation.begin(en) }, busy: { false })
        w.onWake = { got.append($0.text.lowercased()) }
        try w.start(device: nil)
        defer { w.stop() }
        for (voice, line) in [("Samantha", "Open P A, scroll down"), ("Samantha", "Did you open the window this morning?"),
                              ("Daniel", "Hey Open P A, what time is it?"), ("Samantha", "Please open Pages and then print it")] {
            let pcm = try #require(try Self.spoken(line, voice))
            let before = w.transcribed
            for at in stride(from: 0, to: pcm.count, by: 1920) { mic.onChunk?(pcm.subdata(in: at..<min(at + 1920, pcm.count))) }
            mic.onChunk?(Self.tone(1200, 0))
            for _ in 0..<2000 where w.transcribed == before || w.reading { try await Task.sleep(nanoseconds: 5_000_000) }
        }
        #expect(got.count == 2 && got.first?.contains("scroll down") == true && got.last?.contains("what time is it") == true, "\(got)")
    }

    static func spoken(_ text: String, _ voice: String) throws -> Data? {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("openpa-\(UUID().uuidString).wav")
        defer { try? FileManager.default.removeItem(at: file) }
        let say = Process()
        say.executableURL = URL(fileURLWithPath: "/usr/bin/say")
        say.arguments = ["-v", voice, "-o", file.path, "--data-format=LEI16@24000", text]
        try say.run()
        guard ToolRun.follow(say, [], until: Date().addingTimeInterval(30), chunk: { _, _ in }) else { say.terminate(); return nil }
        let audio = try AVAudioFile(forReading: file, commonFormat: .pcmFormatInt16, interleaved: true)
        guard let b = AVAudioPCMBuffer(pcmFormat: audio.processingFormat, frameCapacity: AVAudioFrameCount(audio.length)) else { return nil }
        try audio.read(into: b)
        return b.int16ChannelData.map { Data(bytes: $0[0], count: Int(b.frameLength) * 2) }
    }
}
