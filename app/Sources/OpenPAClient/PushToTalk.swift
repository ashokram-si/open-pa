import Foundation

/// One push to talk, from key down to its text or its audio going out.
///
/// It keeps everything from the first sound the microphone delivers, also
/// while the brain is still starting, so no early word is lost. The
/// microphone itself is opened by key down and closed by key up: there is no
/// recording from before the press, and none can be made without an open
/// microphone.
///
/// `keep` runs on the microphone's thread, the rest on main.
public final class PushToTalk: @unchecked Sendable {
    /// Where the words are made.
    public enum Route: Equatable, Sendable {
        /// macOS dictation in this app. No audio goes to the brain.
        case here
        /// The brain transcribes: it gets the audio as it comes.
        case brain
    }

    public struct Release: Equatable, Sendable {
        public var pointer: CGPoint
        /// The sound was cut: the voice was still loud, or the microphone went away.
        public var clipped: Bool
    }

    /// What `finish` made of the recording.
    public enum Outcome: Equatable, Sendable {
        case nothing  // no audio, or only silence
        case heard(Heard)
        case failed  // dictation could not do it: the caller has the audio
    }

    private let lock = NSLock()
    private var chunks: [Data] = []
    private var bytes = 0
    private var open = false
    private var sent = 0
    private var send: ((Data) -> Void)?
    private var run: DictationRun?
    public private(set) var route: Route = .brain
    public private(set) var release: Release?
    /// The recording passed the 120 s cap; the rest was not kept.
    public private(set) var tooLong = false

    public init() {}

    public func begin(_ dictation: DictationRun?, route: Route) {
        lock.withLock {
            run?.cancel()
            run = dictation
            self.route = route
            chunks = []
            bytes = 0
            sent = 0
            send = nil
            release = nil
            tooLong = false
            open = true
        }
    }

    public func keep(_ chunk: Data) {
        lock.withLock {
            guard open else { return }
            guard bytes + chunk.count <= SpeechFallback.maxBytes else { tooLong = true; return }
            chunks.append(chunk)
            bytes += chunk.count
            run?.append(chunk)
            flush()
        }
    }

    /// The brain is there: what was said so far goes first, then each new chunk.
    public func attach(_ send: @escaping (Data) -> Void) {
        lock.withLock {
            self.send = send
            flush()
        }
    }

    /// Dictation cannot do this one: the brain gets the whole recording.
    public func useBrain() {
        lock.withLock {
            run?.cancel()
            run = nil
            route = .brain
            flush()
        }
    }

    private func flush() {  // lock held
        guard route == .brain, let send else { return }
        while sent < chunks.count {
            send(chunks[sent])
            sent += 1
        }
    }

    public func end(pointer: CGPoint, lost: Bool = false) {
        lock.withLock {
            open = false
            release = Release(pointer: pointer, clipped: lost || AudioLevel.clipped(chunks.suffix(80)))
        }
    }

    public var audio: Data { lock.withLock { chunks.reduce(into: Data()) { $0 += $1 } } }

    /// Drops the audio: it is kept only until its text is made.
    public func clear() {
        lock.withLock {
            run?.cancel()
            run = nil
            chunks = []
            bytes = 0
            sent = 0
            send = nil
            open = false
        }
    }

    /// The dictation's text, at most `timeout` seconds after the release.
    public func finish(timeout: Double = 5) async -> Outcome {
        let (run, heard) = lock.withLock { (self.run, AudioLevel.heardSpeech(chunks)) }
        guard heard else { run?.cancel(); return .nothing }
        guard let run else { return .failed }
        return await withCheckedContinuation { done in
            let once = Once()
            Task {
                let text = try? await run.finish()
                guard once.take() else { return }
                done.resume(returning: text.map(Outcome.heard) ?? .failed)
            }
            Task {
                try? await Task.sleep(for: .seconds(timeout))
                guard once.take() else { return }
                run.cancel()
                done.resume(returning: .failed)
            }
        }
    }
}

extension AudioLevel {
    /// src/openpa/audio/utterance.py `SILENCE_DBFS` and heard.py `clipped`:
    /// the brain checks its own recordings with the same numbers.
    static let silence = -55.0
    static let window = 720  // 30 ms at 24 kHz

    static func dbfs(_ s: ArraySlice<Int16>) -> Double {
        guard !s.isEmpty else { return -120 }
        let sum = s.reduce(0.0) { $0 + Double($1) * Double($1) } / Double(s.count)
        return sum > 0 ? 10 * log10(sum / (32768 * 32768)) : -120
    }

    private static func samples(_ chunks: some Sequence<Data>) -> [Int16] {
        chunks.flatMap { c in
            c.withUnsafeBytes { raw in
                (0..<raw.count / 2).map { Int16(littleEndian: raw.loadUnaligned(fromByteOffset: $0 * 2, as: Int16.self)) }
            }
        }
    }

    /// At least one 30 ms moment louder than near silence.
    static func heardSpeech(_ chunks: [Data]) -> Bool {
        let s = samples(chunks)
        return stride(from: 0, to: s.count, by: window).contains { dbfs(s[$0..<min($0 + window, s.count)]) > silence }
    }

    /// The voice was still at full strength in the last moment.
    static func clipped(_ chunks: some Sequence<Data>) -> Bool {
        let s = samples(chunks)
        let levels = stride(from: 0, through: s.count - window, by: window).map { dbfs(s[$0..<$0 + window]) }
        guard levels.count >= 10 else { return false }
        let loud = levels.sorted()[Int(0.9 * Double(levels.count - 1))]
        return loud > -45 && dbfs(s.suffix(window)) >= loud - 6
    }
}
