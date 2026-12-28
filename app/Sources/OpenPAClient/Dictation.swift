import AVFoundation
import Foundation
import OpenPACore
import Speech

/// What was heard, and how sure the recognizer was of its least sure word (0...1).
public struct Heard: Equatable, Sendable {
    public var text: String
    public var confidence: Double?
    /// What macOS's other recognizer, and a second try, wrote for the same recording.
    public var alternatives: [String]
    public init(_ text: String, confidence: Double? = nil, alternatives: [String] = []) {
        self.text = text
        self.confidence = confidence
        self.alternatives = alternatives
    }
}

/// Turns one push to talk into text on this Mac while it is being said.
/// `append` comes from the microphone's thread.
public protocol DictationRun: AnyObject {
    /// 24 kHz mono PCM16.
    func append(_ pcm: Data)
    func finish() async throws -> Heard
    func cancel()
}

/// The default speech to text. A fake stands in for it in tests.
public protocol Dictation: AnyObject {
    /// Whether macOS can do it here now, without a download. Cheap to call again.
    func prepare(_ locale: Locale) async -> Bool
    /// nil until `prepare` found the language ready.
    func begin(_ locale: Locale) -> DictationRun?
}

/// macOS 26's dictation (`DictationTranscriber`): on this Mac only, with no
/// permission question and no download for a language macOS already has.
/// benchmarks/speech/README.md has the measurements it was picked on.
public final class AppleDictation: Dictation {
    public enum Files: Equatable, Sendable {
        case ready
        /// macOS has the language but not its speech file; it downloads only
        /// when the user asks (`downloadFiles`).
        case missing
        case unsupported
    }

    /// Words dictation should expect: the name, and what must never be misheard.
    static let expected = ["Open PA", "undo", "undo that", "undo it", "undo the last one", "undo everything",
                           "undo the last task", "roll back the last task", "reverse the last task",
                           "cancel", "cancel that", "stop", "stop it", "show receipt"]

    /// The user's own names and words to expect as well.
    public var words: [String] {
        get { lock.withLock { extra } }
        set { lock.withLock { extra = newValue } }
    }

    private var extra: [String] = []
    private let lock = NSLock()
    private var readyFor: [String: (own: Locale, second: Locale?)] = [:]

    public init() {}

    public func prepare(_ locale: Locale) async -> Bool {
        guard #available(macOS 26, *) else { return false }
        guard await Self.files(locale) == .ready, let own = await DictationTranscriber.supportedLocale(equivalentTo: locale) else {
            lock.withLock { readyFor[locale.identifier] = nil }
            return false
        }
        let second = await Self.secondLocale(locale)
        lock.withLock { readyFor[locale.identifier] = (own, second) }
        return true
    }

    public func begin(_ locale: Locale) -> DictationRun? {
        guard #available(macOS 26, *), let ready = lock.withLock({ readyFor[locale.identifier] }) else { return nil }
        return AppleDictationRun(locale: ready.own, second: ready.second, words: words)
    }

    public static func files(_ locale: Locale) async -> Files {
        guard #available(macOS 26, *), let own = await DictationTranscriber.supportedLocale(equivalentTo: locale) else { return .unsupported }
        // Not `AssetInventory.status`: it says "supported" for an installed
        // language until this process has asked for its files once.
        let id = own.identifier(.bcp47)
        guard await DictationTranscriber.installedLocales.contains(where: { $0.identifier(.bcp47) == id }) else { return .missing }
        _ = try? await AssetInventory.assetInstallationRequest(supporting: [transcriber(own)])  // nil: nothing to download
        return .ready
    }

    /// The language for `SpeechTranscriber`, when its file is on this Mac
    /// already. Never a reason to download one.
    @available(macOS 26, *)
    static func secondLocale(_ locale: Locale) async -> Locale? {
        guard let own = await SpeechTranscriber.supportedLocale(equivalentTo: locale) else { return nil }
        let id = own.identifier(.bcp47)
        guard await SpeechTranscriber.installedLocales.contains(where: { $0.identifier(.bcp47) == id }) else { return nil }
        _ = try? await AssetInventory.assetInstallationRequest(supporting: [second(own)])  // claims the file; nothing downloads
        return own
    }

    @available(macOS 26, *)
    static func second(_ locale: Locale) -> SpeechTranscriber {
        SpeechTranscriber(locale: locale, transcriptionOptions: [], reportingOptions: [], attributeOptions: [])
    }

    /// Asked for by the user only. macOS downloads from Apple, checks and
    /// stores the file itself, and does not say its size beforehand.
    public static func downloadFiles(_ locale: Locale, progress: @escaping @Sendable (Double) -> Void) async throws {
        guard #available(macOS 26, *), let own = await DictationTranscriber.supportedLocale(equivalentTo: locale) else {
            throw OnDeviceSpeechError.notOnDevice
        }
        guard let request = try await AssetInventory.assetInstallationRequest(supporting: [transcriber(own)]) else { return }
        let watch = request.progress.observe(\.fractionCompleted) { p, _ in progress(p.fractionCompleted) }
        defer { watch.invalidate() }
        try await withTaskCancellationHandler { try await request.downloadAndInstall() } onCancel: { request.progress.cancel() }
    }

    @available(macOS 26, *)
    static func transcriber(_ locale: Locale) -> DictationTranscriber {
        DictationTranscriber(locale: locale, contentHints: [.shortForm], transcriptionOptions: [], reportingOptions: [],
                             attributeOptions: [.transcriptionConfidence])
    }
}

/// "Undo" is the word dictation mishears most, and what it writes instead is
/// ordinary English ("I'll do that"). A copy 1.12 times faster is often
/// heard right (benchmarks/speech/README.md), so a short recording that could be
/// one is tried once more.
enum UndoCheck {
    static let speed = 1.12
    static let longest = 3 * 48_000  // bytes: 3 s

    private static let starts: Set<String> = [
        "i", "i'll", "i'm", "a", "an", "and", "ando", "another", "do", "don't", "even", "it", "knew", "new", "no", "oh", "on",
        "the", "uh", "um", "under", "undue", "until", "unto", "was", "",
    ]

    static func worthwhile(_ text: String, bytes: Int) -> Bool {
        let words = text.lowercased().replacingOccurrences(of: "\u{2019}", with: "'")
            .split { !($0.isLetter || $0.isNumber || $0 == "'") }.map(String.init)
        return bytes <= longest && words.count <= 6 && starts.contains(words.first ?? "")
    }
}

@available(macOS 26, *)
final class AppleDictationRun: DictationRun, @unchecked Sendable {
    private let audio: AsyncStream<Data>.Continuation
    private let work: Task<Heard, Error>
    private let lock = NSLock()
    private var said = Data()  // kept while it is short enough to try again
    private var bytes = 0
    private let locale: Locale
    private let words: [String]

    init(locale: Locale, second: Locale? = nil, words: [String] = []) {
        let (stream, continuation) = AsyncStream<Data>.makeStream()
        audio = continuation
        self.locale = locale
        self.words = words
        work = Task(priority: .userInitiated) { try await Self.transcribe(stream, locale: locale, second: second, words: words) }
    }

    func append(_ pcm: Data) {
        audio.yield(pcm)
        lock.withLock {
            bytes += pcm.count
            if bytes <= UndoCheck.longest { said += pcm }
        }
    }

    func finish() async throws -> Heard {
        audio.finish()
        var heard = try await work.value
        let (said, bytes) = lock.withLock { (self.said, self.bytes) }
        if UndoCheck.worthwhile(heard.text, bytes: bytes) {
            let (stream, again) = AsyncStream<Data>.makeStream()
            again.yield(said)
            again.finish()
            if let faster = try? await Self.transcribe(stream, locale: locale, second: nil, words: words, speed: UndoCheck.speed) {
                heard.alternatives.append(faster.text)
            }
        }
        heard.alternatives.removeAll { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
        if heard.text.isEmpty, let other = heard.alternatives.first {
            heard.text = other  // only the other one heard anything: the brain asks
            heard.confidence = 0
        }
        return heard
    }

    func cancel() {
        audio.finish()
        work.cancel()
    }

    private static func transcribe(_ stream: AsyncStream<Data>, locale: Locale, second: Locale?, words: [String], speed: Double = 1) async throws -> Heard {
        let module = AppleDictation.transcriber(locale)
        let other = second.map(AppleDictation.second)
        let modules: [any SpeechModule] = [module] + (other.map { [$0] } ?? [])
        guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: modules),
              let convert = SampleConverter(to: format, speed: speed) else { throw OnDeviceSpeechError.notOnDevice }
        let analyzer = SpeechAnalyzer(modules: modules, options: .init(priority: .userInitiated, modelRetention: .processLifetime))
        let context = AnalysisContext()
        context.contextualStrings[.general] = AppleDictation.expected + words
        try await analyzer.setContext(context)
        let results = Task { () throws -> Heard in
            var text = "", sure: Double?
            for try await r in module.results {
                text += String(r.text.characters)
                for run in r.text.runs { if let c = run.transcriptionConfidence { sure = min(sure ?? 1, c) } }
            }
            return Heard(text, confidence: sure)
        }
        let others = Task { () -> String in
            var text = ""
            guard let other else { return text }
            do { for try await r in other.results { text += String(r.text.characters) } } catch { return "" }
            return text
        }
        let input = AsyncStream<AnalyzerInput> { out in
            let feed = Task {
                await convert.all(stream) { out.yield(AnalyzerInput(buffer: $0)) }
                out.finish()
            }
            out.onTermination = { _ in feed.cancel() }
        }
        do {
            if let end = try await analyzer.analyzeSequence(input) {
                try await analyzer.finalizeAndFinish(through: end)
            } else {
                await analyzer.cancelAndFinishNow()
            }
        } catch {
            results.cancel()
            others.cancel()
            await analyzer.cancelAndFinishNow()
            throw error
        }
        var heard = try await results.value
        heard.alternatives = [await others.value]
        return heard
    }
}

/// Push to talk's 24 kHz PCM16 in the format the analyzer asks for.
final class SampleConverter: @unchecked Sendable {
    let converter: AVAudioConverter
    let format: AVAudioFormat
    private let rate: Double

    /// `speed`: played that much faster, by calling the samples a higher rate.
    init?(to format: AVAudioFormat, speed: Double = 1) {
        rate = 24_000 * speed
        guard let from = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: rate, channels: 1, interleaved: true),
              let c = AVAudioConverter(from: from, to: format) else { return nil }
        converter = c
        self.format = format
    }

    static let tail = 200 * 48  // bytes: 200 ms

    /// The whole recording, then a moment of quiet: without it the converter
    /// keeps the last samples, and the recognizer sometimes drops the last word.
    func all(_ stream: AsyncStream<Data>, _ use: (AVAudioPCMBuffer) -> Void) async {
        for await chunk in stream { if let b = self(chunk) { use(b) } }
        if let b = self(Data(count: Self.tail)) { use(b) }
    }

    func callAsFunction(_ pcm: Data) -> AVAudioPCMBuffer? {
        guard let input = AppleOnDeviceSpeech.buffer(pcm, rate: rate) else { return nil }
        let room = AVAudioFrameCount(Double(input.frameLength) * format.sampleRate / rate) + 64
        guard let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: room) else { return nil }
        var fed = false
        var error: NSError?
        converter.convert(to: out, error: &error) { _, status in
            status.pointee = fed ? .noDataNow : .haveData
            defer { fed = true }
            return fed ? nil : input
        }
        return error == nil && out.frameLength > 0 ? out : nil
    }
}
