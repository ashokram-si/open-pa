import Foundation
import OpenPACore

/// "Open PA, scroll down": the words after the name, when what was said
/// starts with it. Anything else is not for Open PA.
public enum WakeWords {
    /// Also as dictation writes it: "OpenPA", "Open P.A.", "open P A".
    private static let name = try! NSRegularExpression(
        pattern: #"^\W*(?:(?:hey|hi|hello|ok|okay)\W+)?open[\s-]*p\W{0,2}a(?:\.|\b)[\s,.:;!?–—-]*"#, options: [.caseInsensitive])

    /// nil: not said to Open PA. "": only the name.
    public static func command(_ text: String) -> String? {
        let all = NSRange(text.startIndex..., in: text)
        guard let m = name.firstMatch(in: text, range: all), let r = Range(m.range, in: text) else { return nil }
        let rest = String(text[r.upperBound...]).trimmingCharacters(in: .whitespacesAndNewlines)
        return rest.contains { $0.isLetter || $0.isNumber } ? rest : ""
    }

    /// The same for all the recognizer wrote. The name has to be in its own
    /// words, not only in another guess.
    public static func heard(_ h: Heard) -> Heard? {
        guard let text = command(h.text) else { return nil }
        return Heard(text, confidence: h.confidence, alternatives: h.alternatives.compactMap(command).filter { !$0.isEmpty })
    }

    /// Hands-free never says yes: a voice on the radio could. Only words that
    /// stop something may answer a question.
    public static func stops(_ text: String) -> Bool {
        let words = text.lowercased().split { !$0.isLetter && $0 != "'" }.map(String.init)
        guard let first = words.first, words.count <= 3 else { return false }
        return ["no", "stop", "cancel", "don't", "nope"].contains(first)
    }


    /// A bare yes, never taken this way: the question it answers may be on the
    /// screen, in the last reply, or somebody else's.
    public static func agrees(_ text: String) -> Bool {
        let words = text.lowercased().split { !$0.isLetter && $0 != "'" }.map(String.init).filter { $0 != "please" }
        guard let first = words.first, words.count <= 4 else { return false }
        if ["yes", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "allow", "approve", "agreed", "correct"].contains(first) { return true }
        return ["go ahead", "do it", "do that", "go for it"].contains(words.joined(separator: " "))
    }
}

/// Cuts a running microphone into what was said between two quiet moments.
/// Keeps nothing but the current one and the 300 ms before it.
struct UtteranceCutter {
    static let window = 720  // samples: 30 ms at 24 kHz
    static let before = 10, quiet = 27, shortest = 8, longest = 400  // windows: 0.3 s, 0.8 s, 0.24 s, 12 s
    static let louder = 10.0  // dB over the room

    private var rest: [Int16] = []
    private var pre: [[Int16]] = []
    private var said: [[Int16]] = []
    private var loud = 0, still = 0
    private var talking = false, dropped = false
    private(set) var room = -50.0

    /// PCM16 little-endian, 24 kHz mono. What ended in this chunk.
    mutating func push(_ chunk: Data) -> [Data] {
        chunk.withUnsafeBytes { raw in
            for i in 0..<raw.count / 2 { rest.append(Int16(littleEndian: raw.loadUnaligned(fromByteOffset: i * 2, as: Int16.self))) }
        }
        var out: [Data] = []
        var at = 0
        while rest.count - at >= Self.window {
            if let d = one(Array(rest[at..<at + Self.window])) { out.append(d) }
            at += Self.window
        }
        rest.removeFirst(at)
        return out
    }

    private mutating func one(_ w: [Int16]) -> Data? {
        let db = AudioLevel.dbfs(w[...])
        let voice = db > max(-50, room + Self.louder)
        // Down at once, up slowly: a fan that starts is the room after a while, a sentence is not.
        room = min(-25, db < room ? max(-80, db) : room + 0.02)
        guard talking else {
            pre.append(w)
            if pre.count > Self.before { pre.removeFirst() }
            if voice {
                (talking, dropped, said, loud, still) = (true, false, pre, 1, 0)
                pre = []
            }
            return nil
        }
        if voice { loud += 1; still = 0 } else { still += 1 }
        if !dropped { said.append(w) }
        if said.count > Self.longest { dropped = true; said = [] }  // a film or a meeting, not a request
        guard still >= Self.quiet else { return nil }
        defer { reset() }
        guard !dropped, loud >= Self.shortest else { return nil }
        return said.joined().withContiguousStorageIfAvailable { Data(buffer: $0) } ?? Array(said.joined()).withUnsafeBufferPointer { Data(buffer: $0) }
    }

    mutating func reset() {
        (talking, dropped, said, pre, loud, still) = (false, false, [], [], 0, 0)
    }
}

/// Listens for the name while the user has turned it on. macOS makes the words
/// on this Mac. A recording without the name is dropped at once: it is not
/// stored, logged, shown or sent. Used on main; only the cutter runs on the
/// microphone's thread.
public final class WakeListener {
    /// The first part is enough to see whether the name is there.
    static let firstPart = 48_000 * 2  // bytes: 2 s

    private let mic: MicrophoneStreaming
    private let make: () -> DictationRun?
    /// True while Open PA talks, or the user talks to it another way.
    private let busy: () -> Bool
    /// Open PA's own voice is in the air. Called on the microphone's thread.
    private let deaf: @Sendable () -> Bool
    /// What was said after the name ("" for the name alone).
    public var onWake: ((Heard) -> Void)?
    public var onLost: (() -> Void)?
    /// The name was just said alone: the next words need no name.
    public var armed = false

    private final class Cut: @unchecked Sendable {
        let lock = NSLock()
        var cutter = UtteranceCutter()
    }

    private let cut = Cut()
    private var work: Task<Void, Never>?
    public private(set) var isOn = false
    private(set) var transcribed = 0
    var reading: Bool { work != nil }

    public init(mic: MicrophoneStreaming, make: @escaping () -> DictationRun?, busy: @escaping () -> Bool,
                deaf: @escaping @Sendable () -> Bool = { OwnVoice.shared.heard() }) {
        (self.mic, self.make, self.busy, self.deaf) = (mic, make, busy, deaf)
    }

    public func start(device: UInt32?, choose: (() -> UInt32?)? = nil) throws {
        guard !isOn else { return }
        cut.lock.withLock { cut.cutter = UtteranceCutter() }
        mic.deviceID = device
        mic.chooseDevice = choose
        mic.onChunk = { [cut, deaf, weak self] chunk in
            // A recording with Open PA's own words in it is thrown away whole:
            // a page could make it say "Open PA, ...".
            if deaf() { return cut.lock.withLock { cut.cutter.reset() } }
            for said in cut.lock.withLock({ cut.cutter.push(chunk) }) {
                DispatchQueue.main.async { self?.check(said) }
            }
        }
        mic.onInterrupt = { [weak self] what in
            DispatchQueue.main.async {
                guard let self, self.isOn, what == .lost else { return }
                self.stop()
                self.onLost?()
            }
        }
        try mic.start()
        isOn = true
    }

    public func stop() {
        guard isOn else { return }
        isOn = false
        armed = false
        mic.stop()
        mic.onChunk = nil
        work?.cancel()
        work = nil
        cut.lock.withLock { cut.cutter.reset() }
    }

    /// One at a time: what is said while the last one is still being read is dropped.
    func check(_ said: Data) {
        guard isOn, work == nil, !busy() else { return }
        work = Task { @MainActor [weak self] in
            await self?.read(said)
            if !Task.isCancelled { self?.work = nil }
        }
    }

    @MainActor private func read(_ said: Data) async {
        if !armed, said.count > Self.firstPart * 3 / 2 {
            guard let start = await text(said.prefix(Self.firstPart)), WakeWords.command(start.text) != nil else { return }
        }
        guard !Task.isCancelled, let all = await text(said), !Task.isCancelled, isOn, !busy() else { return }
        if let h = WakeWords.heard(all) {
            armed = false
            onWake?(h)
        } else if armed, all.text.contains(where: \.isLetter) {
            armed = false
            onWake?(all)
        }
    }

    @MainActor private func text(_ pcm: Data) async -> Heard? {
        guard let run = make() else { return nil }
        transcribed += 1
        run.append(Data(pcm))
        return try? await run.finish()
    }
}
