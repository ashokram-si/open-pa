import Foundation

/// Secrets in the user's own words: "my password is ...", a card number, a key. The
/// same rules as the brain's `typed_text.hide_secrets`.
public enum SaidSecret {
    public static let mark = "[hidden]"

    public static func hide(_ text: String) -> String {
        // Built here: a Regex is not Sendable, so it can't be a static let.
        let said = #/(?i)\b((?:passwords?|passcode|passphrase|pin|cvv|cvc|secret|recovery code|one.time code|otp)\b\s*(?:is\b|=|:)\s*)(?!\[hidden\]|\[typed )\S+/#
        let digits = #/[0-9](?:[ \-]?[0-9]){12,18}/#
        return BrainLaunch.redact(text, secrets: []).replacing(said) { "\($0.output.1)\(mark)" }
            .replacing(digits) { isCard($0.output) ? Substring(mark) : $0.output }
    }

    /// 13 to 19 digits that pass the card checksum.
    static func isCard(_ s: Substring) -> Bool {
        let d = s.compactMap(\.wholeNumberValue)
        let sum = d.reversed().enumerated().reduce(0) { $0 + ($1.offset % 2 == 0 ? $1.element : $1.element * 2 - ($1.element > 4 ? 9 : 0)) }
        return (13...19).contains(d.count) && sum % 10 == 0
    }
}
