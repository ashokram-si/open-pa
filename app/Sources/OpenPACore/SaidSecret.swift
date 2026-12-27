import Foundation

/// Secrets in the user's own words: "my password is ...", a card number, a key. The
/// same rules as the brain's `typed_text.hide_secrets`.
public enum SaidSecret {
    public static let mark = "[hidden]"

    // Said aloud a password is often several words, so all of it goes, up to
    // the end of the sentence or the next such name.
    private static let rules: [String] = {
        let name = #"(?:passwords?|pass ?code|pass ?phrase|pass word|pin|cvv|cvc|secret|(?:recovery|one.time|security|verification) code|otp)\b"#
        let end = #"(?=[.;!?](?:\s|$)|[\r\n]|$|\s+and\s+(?:my |the )?\#(name)\s*(?:is\b|=|:))"#
        let digit = #"(?:[0-9]|\b(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)\b)"#
        return [
            #"\b(\#(name)\s*(?:is\b|:)\s*(?!\[hidden\]|\[typed )(?=\S))[^\r\n]+?\#(end)"#,
            #"\b(\#(name)\s*=\s*)(?!\[hidden\]|\[typed )\S+"#,
            // "type my password hunter two", not "type my password into the box".
            #"\b((?:type|enter|use|write|fill in|put in) (?:in )?(?:my|the|this) \#(name),?\s+)"#
                + #"(?!\[|(?:is|in|into|on|onto|for|to|at|from|with|here|there|and|again|now|please|when|if|field|box|manager|settings?|page|app)\b)"#
                + #"[^\r\n]+?\#(end)"#,
            // "Time my passcode 7139": the verb misheard, the number still a secret.
            #"\b((?:my|me|the|this) (?!secret)\#(name)[\s,:]+)(?!\[)[0-9](?:[ ,.\-]{0,2}[0-9]){2,}"#,
            // A card number as recognizers write it: commas, words, a digit lost.
            #"\b(cards?\b(?:\s+number)?[\s,:]*(?:is\b[\s,:]*)?)\#(digit)(?:[ ,.\-]{0,2}\#(digit)){7,}"#,
        ]
    }()

    public static func hide(_ text: String) -> String {
        // Built here: a Regex is not Sendable, so it can't be a static let.
        let digits = #/[0-9](?:[ \-]?[0-9]){12,18}/#
        let said = rules.reduce(BrainLaunch.redact(text, secrets: [])) {
            $0.replacingOccurrences(of: $1, with: "$1\(mark)", options: [.regularExpression, .caseInsensitive])
        }
        return said.replacing(digits) { isCard($0.output) ? Substring(mark) : $0.output }
    }

    /// 13 to 19 digits that pass the card checksum.
    static func isCard(_ s: Substring) -> Bool {
        let d = s.compactMap(\.wholeNumberValue)
        let sum = d.reversed().enumerated().reduce(0) { $0 + ($1.offset % 2 == 0 ? $1.element : $1.element * 2 - ($1.element > 4 ? 9 : 0)) }
        return (13...19).contains(d.count) && sum % 10 == 0
    }
}
