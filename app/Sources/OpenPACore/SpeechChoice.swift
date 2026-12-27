import Foundation

/// Who turns push to talk into text (Settings > Voice). The saved value is ""
/// (this Mac, the default), a `LocalSpeechModel` id, or a `HostedSpeech` id.
public enum SpeechChoice {
    /// macOS's own dictation, run by the app on this Mac. No download for a
    /// language macOS already has, no key.
    public static let thisMac = ""
    public static let thisMacName = "On this Mac (macOS dictation)"

    /// The saved value, or this Mac for anything unknown. Before on-device
    /// speech was the default, "" meant a hosted service nobody had picked by
    /// name, so it is this Mac now.
    public static func saved(_ id: String?) -> String {
        LocalSpeechModel.named(id)?.id ?? HostedSpeech.named(id)?.id ?? thisMac
    }

    /// The voice does not leave this Mac with this choice.
    public static func staysHere(_ id: String) -> Bool { HostedSpeech.named(id) == nil }

    /// What the choice means for the user's voice, naming who gets it.
    public static func note(_ id: String) -> String {
        if let h = HostedSpeech.named(id) {
            return "While you hold the talk keys, your voice is sent to \(h.company). Pick On this Mac to keep it here."
        }
        if LocalSpeechModel.named(id) != nil {
            return "Used for the talk keys. Your voice stays on this Mac; the text of what you say still goes to your model. Live mode stays off while a model here is in use, because it streams your voice to its model."
        }
        return "macOS turns your voice into text on this Mac: no key, no account, nothing sent. The text of what you say still goes to your model. Live mode stays off, because it streams your voice to its model."
    }
}

/// A company that can turn speech into text. Used only when the user picks it
/// by name; never as a replacement for something on this Mac.
public struct HostedSpeech: Equatable, Sendable, Identifiable {
    public let id: String  // the brain's --stt spec
    public let company: String
    public let keyAccount: String
    /// Its row in the AI list (`AIVoice.id`), where the user's yes is kept.
    public var rowID: String { "speech:" + (id.split(separator: ":").first.map(String.init) ?? "") }

    public static let all: [HostedSpeech] = [
        .init(id: "openai:gpt-4o-mini-transcribe", company: "OpenAI", keyAccount: "OPENAI_API_KEY"),
        .init(id: "gemini:gemini-3.5-flash-lite", company: "Google", keyAccount: "GEMINI_API_KEY"),
        .init(id: "deepseek:asr", company: "DeepSeek", keyAccount: "DEEPSEEK_API_KEY"),
    ]

    public static func named(_ id: String?) -> HostedSpeech? { all.first { $0.id == id } }
}
