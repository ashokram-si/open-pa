import AVFoundation
import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// One made-up dictation: what it was given, and what it answers.
final class FakeRun: DictationRun, @unchecked Sendable {
    let lock = NSLock()
    private var got = Data()
    var heard: Data { lock.withLock { got } }
    var answer: Result<Heard, Error>
    var hangs = false
    private(set) var cancelled = false
    init(_ answer: Result<Heard, Error> = .success(Heard("open safari", confidence: 0.9))) { self.answer = answer }
    func append(_ pcm: Data) { lock.withLock { got.append(pcm) } }
    func finish() async throws -> Heard {
        if hangs { try? await Task.sleep(for: .seconds(60)) }
        return try answer.get()
    }
    func cancel() { cancelled = true }
}

/// `ms` of a 220 Hz tone at `level` (0...1), as push to talk's 40 ms chunks.
func tone(_ ms: Int, _ level: Double = 0.3) -> [Data] {
    var c = PCMChunker()
    var out = c.push((0..<(24 * ms)).map { Int16(level * 32767 * sin(2 * .pi * 220 * Double($0) / 24_000)) })
    if let tail = c.flush() { out.append(tail) }
    return out
}

@Suite struct PushToTalkTests {
    @Test func everythingFromTheFirstSoundReachesTheBrainAlsoWhenItConnectsLate() {
        let talk = PushToTalk()
        var sent = Data()
        talk.begin(nil, route: .brain)
        let first = tone(200), rest = tone(80, 0.1)
        first.forEach(talk.keep)
        #expect(sent.isEmpty)
        talk.attach { sent.append($0) }
        #expect(sent == first.reduce(Data(), +), "what was said before the brain was there goes first")
        rest.forEach(talk.keep)
        #expect(sent == (first + rest).reduce(Data(), +), "each chunk once, in order")
    }

    @Test func dictationHereSendsNoAudio() async {
        let talk = PushToTalk(), run = FakeRun()
        var sent = 0
        talk.begin(run, route: .here)
        talk.attach { _ in sent += 1 }
        tone(400).forEach(talk.keep)
        talk.end(pointer: .zero)
        #expect(await talk.finish() == .heard(Heard("open safari", confidence: 0.9)))
        #expect(sent == 0 && run.heard == talk.audio)
    }

    @Test func onlyAShortRecordingThatCouldBeAnUndoIsTriedAgain() {
        for said in ["I'll do that", "I\u{2019}ll do that.", "Don't do it", "I", "", "A new last one", "And do that"] {
            #expect(UndoCheck.worthwhile(said, bytes: 48_000), "\(said)")
        }
        #expect(!UndoCheck.worthwhile("Undo that", bytes: 48_000))
        #expect(!UndoCheck.worthwhile("Open Safari", bytes: 48_000))
        #expect(!UndoCheck.worthwhile("I'll do that", bytes: 4 * 48_000), "too long to be one")
        #expect(!UndoCheck.worthwhile("I want you to open the calendar", bytes: 48_000))
    }

    @Test func nothingIsKeptOutsideTheKeys() {
        let talk = PushToTalk()
        tone(100).forEach(talk.keep)  // before key down
        #expect(talk.audio.isEmpty)
        talk.begin(nil, route: .here)
        tone(100).forEach(talk.keep)
        talk.end(pointer: .zero)
        let kept = talk.audio
        tone(100).forEach(talk.keep)  // after key up
        #expect(talk.audio == kept && !kept.isEmpty)
        talk.clear()
        #expect(talk.audio.isEmpty)
    }

    @Test func silenceIsNothingHeardWhateverTheRecognizerSays() async {
        let talk = PushToTalk()
        talk.begin(FakeRun(.success(Heard("No."))), route: .here)
        tone(600, 0.0005).forEach(talk.keep)  // -69 dBFS
        talk.end(pointer: .zero)
        #expect(await talk.finish() == .nothing)
    }

    @Test func aDictationThatFailsOrHangsGivesTheAudioBack() async {
        for hangs in [false, true] {
            let talk = PushToTalk(), run = FakeRun(.failure(OnDeviceSpeechError.notOnDevice))
            run.hangs = hangs
            talk.begin(run, route: .here)
            let said = tone(400)
            said.forEach(talk.keep)
            talk.end(pointer: .zero)
            #expect(await talk.finish(timeout: 0.1) == .failed)
            var sent = Data()
            talk.attach { sent.append($0) }
            #expect(sent.isEmpty)
            talk.useBrain()
            #expect(sent == said.reduce(Data(), +))
        }
    }

    @Test func aVoiceStillLoudAtTheReleaseIsCutShort() {
        let talk = PushToTalk()
        func release(_ chunks: [Data], lost: Bool = false) -> Bool {
            talk.begin(nil, route: .here)
            chunks.forEach(talk.keep)
            talk.end(pointer: .zero, lost: lost)
            return talk.release!.clipped
        }
        #expect(release(tone(600)))
        #expect(!release(tone(600) + tone(120, 0.01)))
        #expect(!release(tone(600) + tone(120, 0)))
        #expect(release(tone(600) + tone(120, 0), lost: true), "the microphone went away")
        #expect(!release([]))
    }

    @Test func theRecordingEndsAtTheCap() {
        let talk = PushToTalk()
        talk.begin(nil, route: .here)
        let second = Data(count: 48_000)
        for _ in 0..<121 { talk.keep(second) }
        #expect(talk.tooLong && talk.audio.count == SpeechFallback.maxBytes)
    }

    @Test func pcmReachesTheRecognizersFormat() throws {
        let to = try #require(AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16_000, channels: 1, interleaved: true))
        let convert = try #require(SampleConverter(to: to))
        let frames = tone(1000).compactMap { convert($0)?.frameLength }.reduce(0, +)
        #expect((15_900...16_000).contains(frames), "\(frames)")
        #expect(convert(Data()) == nil)
    }

    /// The converter holds back the last samples until more come. The end of
    /// the last word went missing there, and with it sometimes the word.
    @Test(arguments: [1, UndoCheck.speed]) func theEndOfTheLastWordReachesTheRecognizer(speed: Double) async throws {
        let to = try #require(AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16_000, channels: 1, interleaved: true))
        let convert = try #require(SampleConverter(to: to, speed: speed))
        let (stream, keys) = AsyncStream<Data>.makeStream()
        tone(1000).forEach { keys.yield($0) }  // loud up to the last sample
        keys.finish()
        var out: [Int16] = []
        await convert.all(stream) { b in out += UnsafeBufferPointer(start: b.int16ChannelData![0], count: Int(b.frameLength)) }
        let end = Int(16_000 / speed)
        try #require(out.count >= end + 2_000, "\(out.count) of \(end), and then some quiet")
        #expect(out[(end - 80)..<end].contains { abs(Int($0)) > 1_000 }, "the last 5 ms are there")
        #expect(out.suffix(1_000).allSatisfy { abs(Int($0)) < 50 })
    }
}

/// macOS's own dictation on a file made by `say -o`: nothing is played, no
/// microphone. Skipped where macOS has no English dictation (before macOS 26).
@Suite struct AppleDictationTests {
    static let english = Locale(identifier: "en-US")

    @Test(.enabled { await AppleDictation.files(english) == .ready })
    func aSpokenUndoIsHeardOnThisMac() async throws {
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("openpa-\(UUID().uuidString).wav")
        defer { try? FileManager.default.removeItem(at: file) }
        let say = Process()
        say.executableURL = URL(fileURLWithPath: "/usr/bin/say")
        say.arguments = ["-v", "Samantha", "-o", file.path, "--data-format=LEI16@24000", "Undo that"]
        try say.run()
        // The voice service sometimes never answers (seen: 42 minutes). That is macOS, not dictation.
        guard ToolRun.follow(say, [], until: Date().addingTimeInterval(30), chunk: { _, _ in }) else {
            say.terminate()
            Issue.record("macOS `say` made no file in 30 s: run this test again")
            return
        }
        let audio = try AVAudioFile(forReading: file, commonFormat: .pcmFormatInt16, interleaved: true)
        let buffer = try #require(AVAudioPCMBuffer(pcmFormat: audio.processingFormat, frameCapacity: AVAudioFrameCount(audio.length)))
        try audio.read(into: buffer)
        let pcm = Data(bytes: try #require(buffer.int16ChannelData)[0], count: Int(buffer.frameLength) * 2)

        let dictation = AppleDictation(), talk = PushToTalk()
        #expect(dictation.begin(Self.english) == nil, "nothing runs before the language is known to be here")
        #expect(await dictation.prepare(Self.english))
        talk.begin(dictation.begin(Self.english), route: .here)
        for start in stride(from: 0, to: pcm.count, by: 1920) { talk.keep(pcm.subdata(in: start..<min(start + 1920, pcm.count))) }
        talk.end(pointer: .zero)
        guard case .heard(let heard) = await talk.finish(timeout: 30) else { Issue.record("not transcribed"); return }
        #expect(heard.text.lowercased().hasPrefix("undo that"), "\(heard.text)")
        #expect((heard.confidence ?? 0) > 0)
    }
}

/// The microphone changes or goes away while the keys are held.
@Suite struct MicReopenTests {
    final class Input: MicInput {
        var connected = true
        var running = false
        var onChange: (() -> Void)?
        var devices: [UInt32?] = []
        var taps: [(AVAudioPCMBuffer) -> Void] = []
        var removed = 0
        var fails = false
        func installTap(deviceID: UInt32?, _ onBuffer: @escaping (AVAudioPCMBuffer) -> Void) -> AVAudioFormat {
            #expect(connected, "a tap with no microphone raises in AVAudioEngine")
            #expect(taps.count == removed, "one tap at a time")
            devices.append(deviceID)
            taps.append(onBuffer)
            return AVAudioFormat(standardFormatWithSampleRate: 24_000, channels: 1)!
        }
        func start() throws {
            if fails { throw MicError.noMicrophone }
            running = true
        }
        func stop() { running = false }
        func removeTap() { removed += 1 }
        func hardwareChanges() { running = false; onChange?() }  // macOS stops the engine first
    }

    func buffer(_ n: Int) -> AVAudioPCMBuffer {
        let b = AVAudioPCMBuffer(pcmFormat: AVAudioFormat(standardFormatWithSampleRate: 24_000, channels: 1)!, frameCapacity: AVAudioFrameCount(n))!
        b.frameLength = AVAudioFrameCount(n)
        for i in 0..<n { b.floatChannelData![0][i] = 0.2 }
        return b
    }

    func streamer(_ i: Input) -> (MicStreamer, () -> [MicInterruption], () -> Int) {
        let m = MicStreamer(input: i)
        var news: [MicInterruption] = [], bytes = 0
        m.onInterrupt = { news.append($0) }
        m.onChunk = { bytes += $0.count }
        return (m, { news }, { bytes })
    }

    @Test func aHeadsetThatConnectsTakesOverInTheSameRecording() throws {
        let i = Input()
        let (m, news, bytes) = streamer(i)
        m.deviceID = 7
        m.chooseDevice = { nil }
        try m.start()
        i.taps[0](buffer(1500))
        i.hardwareChanges()
        #expect(m.running && news() == [.switched] && i.devices == [7, nil])
        i.taps[0](buffer(960))  // a late callback from the old device
        i.taps[1](buffer(420))
        m.stop()
        #expect(bytes() == (1500 + 420) * 2, "what was said before stays, the old device's rest is dropped")
        #expect(i.removed == 2 && !i.running)
    }

    @Test func theLastMicrophoneUnpluggedEndsTheRecording() throws {
        let i = Input()
        let (m, news, bytes) = streamer(i)
        try m.start()
        i.taps[0](buffer(1500))
        i.connected = false
        i.hardwareChanges()
        #expect(!m.running && news() == [.lost] && bytes() == 3000)
        i.hardwareChanges()
        m.reopen()
        #expect(news() == [.lost], "closed: nothing opens it again")
        i.connected = true
        try m.start()
        #expect(m.running)
    }

    @Test func aChangeOfItsOwnMakingOrWithTheKeyUpOpensNothing() throws {
        let i = Input()
        let (m, news, _) = streamer(i)
        i.hardwareChanges()
        #expect(i.taps.isEmpty)
        try m.start()
        i.onChange?()  // still running
        #expect(news().isEmpty && i.taps.count == 1)
        m.stop()
        i.hardwareChanges()
        #expect(i.taps.count == 1 && !m.running)
    }

    @Test func anInputThatKeepsFailingIsGivenUp() throws {
        let i = Input()
        let (m, news, _) = streamer(i)
        try m.start()
        for _ in 0..<10 { i.hardwareChanges() }
        #expect(news() == Array(repeating: .switched, count: MicStreamer.maxReopens) + [.lost])
        #expect(!m.running)
    }

    @Test func noMicrophoneIsAnErrorBeforeAnyTap() {
        let i = Input()
        i.connected = false
        let (m, _, _) = streamer(i)
        #expect(throws: MicError.noMicrophone) { try m.start() }
        #expect(i.taps.isEmpty && !m.running)
    }
}
