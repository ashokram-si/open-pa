import AVFoundation
import Foundation
import NaturalLanguage
import OpenPACore

/// Spoken replies: every `say` line is spoken as it arrives.
///
/// Only macOS's own voices (AVSpeechSynthesizer): no key, no network. Off by
/// default. `SpokenText` decides what is said: short, and never a password, a
/// key or a long code. `stop()` silences it at once (talk shortcut, Esc).
public protocol SpeechEngine: AnyObject {
    var name: String { get }
    /// Queue one line; lines play in order.
    func speak(_ text: String)
    /// Stop now and drop everything queued.
    func stop()
    var isSpeaking: Bool { get }
}

public extension SpeechEngine {
    var isSpeaking: Bool { false }
}

/// What the user picked in Settings > Voice.
public struct SpeechSettings: Equatable, Sendable {
    /// Spoken replies are opt-in: off unless the user turned them on.
    public var enabled = false
    /// An AVSpeechSynthesisVoice identifier (nil = the system voice for the
    /// reply's language).
    public var voice: String?
    /// 0...1, 0.5 is normal speed.
    public var rate: Double = 0.5

    public init(enabled: Bool = false, voice: String? = nil, rate: Double = 0.5) {
        self.enabled = enabled
        self.voice = voice
        self.rate = rate
    }
}

public enum Speech {
    /// The engine for these settings, or nil when voice is off.
    public static func make(_ s: SpeechSettings) -> SpeechEngine? {
        s.enabled ? SystemSpeech(voice: s.voice, rate: s.rate) : nil
    }
}

// MARK: - On-device

public final class SystemSpeech: SpeechEngine {
    public let name = "system"
    let synth = AVSpeechSynthesizer()
    let voice: AVSpeechSynthesisVoice?
    let rate: Float

    public init(voice: String? = nil, rate: Double = 0.5) {
        self.voice = voice.flatMap { AVSpeechSynthesisVoice(identifier: $0) }
        // AVSpeechUtterance's own scale: 0...1, default 0.5.
        let lo = Double(AVSpeechUtteranceMinimumSpeechRate), hi = Double(AVSpeechUtteranceMaximumSpeechRate)
        self.rate = Float(lo + (hi - lo) * min(1, max(0, rate)))
    }

    /// The utterance `speak` plays for a line; nil for a blank one.
    public func utterance(_ text: String) -> AVSpeechUtterance? {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return nil }
        let u = AVSpeechUtterance(string: t)
        u.voice = voice ?? Self.voiceLanguage(for: t, own: AVSpeechSynthesisVoice.currentLanguageCode(),
                                              installed: Self.installedLanguages)
            .flatMap { AVSpeechSynthesisVoice(language: $0) }
        u.rate = rate
        return u
    }

    /// Read once: the list of voices takes a while to load.
    static let installedLanguages = Array(Set(AVSpeechSynthesisVoice.speechVoices().map(\.language))).sorted()

    /// The language of an installed voice for a line that is clearly not in
    /// the computer's own language; nil keeps the usual voice. Short lines in
    /// Latin letters are too easy to mistake.
    static func voiceLanguage(for text: String, own: String, installed: [String]) -> String? {
        let latin = text.unicodeScalars.allSatisfy { $0.value < 0x250 || !$0.properties.isAlphabetic }
        guard !latin || text.count >= 20 else { return nil }
        let recognizer = NLLanguageRecognizer()
        recognizer.processString(text)
        guard let (language, sure) = recognizer.languageHypotheses(withMaximum: 1).first, sure >= 0.8 else { return nil }
        let code = language.rawValue.prefix { $0 != "-" }
        guard own.prefix(while: { $0 != "-" }) != code else { return nil }
        let match = installed.filter { $0.prefix { $0 != "-" } == code }
        return ["en-US", "fr-FR", "es-ES", "pt-BR"].first(where: match.contains) ?? match.first
    }

    public func speak(_ text: String) {
        guard let u = utterance(text) else { return }
        synth.speak(u)  // queued after anything still speaking
    }

    public func stop() { synth.stopSpeaking(at: .immediate) }
    public var isSpeaking: Bool { synth.isSpeaking }

    /// Installed voices for the Settings picker: (identifier, "Name (language)").
    public static var voices: [(id: String, name: String)] {
        AVSpeechSynthesisVoice.speechVoices()
            .sorted { ($0.language, $0.name) < ($1.language, $1.name) }
            .map { ($0.identifier, "\($0.name) (\($0.language))") }
    }
}
