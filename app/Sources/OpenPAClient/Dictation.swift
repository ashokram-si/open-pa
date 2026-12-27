import AVFoundation
import Foundation
import OpenPACore
import Speech

/// What was heard, and how sure the recognizer was of its least sure word (0...1).
public struct Heard: Equatable, Sendable {
    public var text: String
    public var confidence: Double?
    public init(_ text: String, confidence: Double? = nil) {
        self.text = text
        self.confidence = confidence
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
                           "cancel", "cancel that", "stop", "stop it", "show receipt"]

    private let lock = NSLock()
    private var readyFor: [String: Locale] = [:]

    public init() {}

    public func prepare(_ locale: Locale) async -> Bool {
        guard #available(macOS 26, *) else { return false }
        guard await Self.files(locale) == .ready, let own = await DictationTranscriber.supportedLocale(equivalentTo: locale) else {
            lock.withLock { readyFor[locale.identifier] = nil }
            return false
        }
        lock.withLock { readyFor[locale.identifier] = own }
        return true
    }

    public func begin(_ locale: Locale) -> DictationRun? {
        guard #available(macOS 26, *), let own = lock.withLock({ readyFor[locale.identifier] }) else { return nil }
        return AppleDictationRun(locale: own)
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

@available(macOS 26, *)
final class AppleDictationRun: DictationRun, @unchecked Sendable {
    private let audio: AsyncStream<Data>.Continuation
    private let work: Task<Heard, Error>

    init(locale: Locale) {
        let (stream, continuation) = AsyncStream<Data>.makeStream()
        audio = continuation
        work = Task(priority: .userInitiated) { try await Self.transcribe(stream, locale: locale) }
    }

    func append(_ pcm: Data) { audio.yield(pcm) }

    func finish() async throws -> Heard {
        audio.finish()
        return try await work.value
    }

    func cancel() {
        audio.finish()
        work.cancel()
    }

    private static func transcribe(_ stream: AsyncStream<Data>, locale: Locale) async throws -> Heard {
        let module = AppleDictation.transcriber(locale)
        guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [module]),
              let convert = SampleConverter(to: format) else { throw OnDeviceSpeechError.notOnDevice }
        let analyzer = SpeechAnalyzer(modules: [module], options: .init(priority: .userInitiated, modelRetention: .processLifetime))
        let context = AnalysisContext()
        context.contextualStrings[.general] = AppleDictation.expected
        try await analyzer.setContext(context)
        let results = Task { () throws -> Heard in
            var text = "", sure: Double?
            for try await r in module.results {
                text += String(r.text.characters)
                for run in r.text.runs { if let c = run.transcriptionConfidence { sure = min(sure ?? 1, c) } }
            }
            return Heard(text, confidence: sure)
        }
        let input = stream.compactMap { convert($0).map(AnalyzerInput.init(buffer:)) }
        do {
            if let end = try await analyzer.analyzeSequence(input) {
                try await analyzer.finalizeAndFinish(through: end)
            } else {
                await analyzer.cancelAndFinishNow()
            }
        } catch {
            results.cancel()
            await analyzer.cancelAndFinishNow()
            throw error
        }
        return try await results.value
    }
}

/// Push to talk's 24 kHz PCM16 in the format the analyzer asks for.
final class SampleConverter: @unchecked Sendable {
    let converter: AVAudioConverter
    let format: AVAudioFormat

    init?(to format: AVAudioFormat) {
        guard let c = AVAudioConverter(from: PCMConverter.outputFormat, to: format) else { return nil }
        converter = c
        self.format = format
    }

    func callAsFunction(_ pcm: Data) -> AVAudioPCMBuffer? {
        guard let input = AppleOnDeviceSpeech.buffer(pcm) else { return nil }
        let room = AVAudioFrameCount(Double(input.frameLength) * format.sampleRate / 24_000) + 64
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
