import Foundation

/// What a written reply sounds like when it is read out: short, and without
/// anything that should not be said aloud. The whole reply stays on screen.
public enum SpokenText {
    /// About ten seconds of speech.
    public static let limit = 160
    public static let more = "The rest is on screen."

    /// nil when nothing is left worth saying.
    public static func make(_ reply: String, limit: Int = SpokenText.limit) -> String? {
        let said = shorten(hidingPrivate(plain(reply)), limit: limit)
        return said.contains(where: { $0.isLetter || $0.isNumber }) ? said : nil
    }

    // MARK: - Secrets and codes

    private static let secretWord =
        #"(?:pass(?:word|code|phrase)|pin(?: code)?|one[- ]time code|otp|(?:security|verification|login|sign[- ]in|confirmation|recovery|backup) (?:code|key)s?|code|cvv|cvc|(?:api|access|secret|private|licen[cs]e|product) (?:key|token)|secret|token)"#

    /// Keys, passwords and long codes become words that say what was left out.
    static func hidingPrivate(_ text: String) -> String {
        var t = BrainLaunch.redact(text, secrets: [])
        t = t.replacingOccurrences(of: "[redacted]", with: "a private key")
        // "The password is hunter2", "PIN: 4821", "your code for X is 12-34".
        t = replace(t, #"(?i)\b("# + secretWord + #")\b([^.!?\n]{0,30}?)(\s+(?:is|are|was)(?:\s+now)?|\s*[:=])\s*["'“‘`]?[^\s"'”’`]+?(?:\s\d[\d\-]*)*["'”’`]?(?=[.,!?;)]*(?:\s|$))"#) { m in
            // "The password is wrong" says nothing private.
            let value = m[0].split(whereSeparator: { " :=\"'“”‘’`".contains($0) }).last.map(String.init) ?? ""
            let word = value.trimmingCharacters(in: .punctuationCharacters).lowercased()
            return ordinary.contains(word) ? m[0] : "\(m[1])\(m[2]) is on screen"
        }
        // Digits in groups: card, phone and account numbers. Not dates, times,
        // money or counts written with commas.
        t = replace(t, #"(?<![\w.,])\+?\(?\d[\d\-() ]{4,}\d(?![\w%]|[.,]\d)"#) { m in
            let digits = m[0].filter(\.isNumber).count
            if digits < 6 || isDate(m[0]) { return m[0] }
            return "a long number"
        }
        // One long run without spaces that mixes letters and digits, or hex.
        t = replace(t, #"(?<!\w)[A-Za-z0-9][A-Za-z0-9_\-+/=]{5,}(?!\w)"#) { m in
            let s = m[0]
            let digits = s.filter(\.isNumber).count, letters = s.filter(\.isLetter).count
            let mixed = letters >= 1 && (digits >= 2 || digits == 1 && s.count >= 10) && !isDate(s) && !isNamedVersion(s)
            let noise = s.count >= 20 && !s.contains("-") && s.contains(where: \.isUppercase) && s.contains(where: \.isLowercase)
            return mixed || noise ? "a code" : s
        }
        return t
    }

    private static let ordinary: Set<String> = [
        "a", "an", "the", "wrong", "right", "correct", "incorrect", "not", "missing", "empty", "required", "needed", "saved",
        "set", "invalid", "valid", "hidden", "too", "in", "on", "here", "now", "expired", "ready", "changed", "blank", "optional",
    ]

    private static func isDate(_ s: String) -> Bool {
        let t = s.trimmingCharacters(in: .whitespaces)
        return t.range(of: #"^(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}-\d{1,2}-\d{4}|\d{4}\s?-\s?\d{4})$"#, options: .regularExpression) != nil
    }

    /// "Windows11", "report2024", "iPhone17Pro": words around a short number.
    private static func isNamedVersion(_ s: String) -> Bool {
        s.count <= 14 && s.range(of: #"^[A-Za-z]{2,}[-_]?\d{1,4}(?:[A-Z]?[a-z]{1,5})?$"#, options: .regularExpression) != nil
    }

    private static func replace(_ text: String, _ pattern: String, _ with: ([String]) -> String) -> String {
        guard let re = try? NSRegularExpression(pattern: pattern) else { return text }
        let ns = text as NSString
        var out = "", at = 0
        for m in re.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
            out += ns.substring(with: NSRange(location: at, length: m.range.location - at))
            out += with((0..<m.numberOfRanges).map { m.range(at: $0).location == NSNotFound ? "" : ns.substring(with: m.range(at: $0)) })
            at = m.range.location + m.range.length
        }
        return out + ns.substring(from: at)
    }

    // MARK: - Plain words

    /// Markdown, links and code read badly: a link is "a link".
    static func plain(_ text: String) -> String {
        var t = text
        for (p, r) in [
            (#"(?s)```.*?(?:```|$)"#, " "),
            (#"!?\[([^\]]+)\]\([^)]*\)"#, "$1"),
            (#"(?i)\b(?:https?|ftp|file)://\S+"#, "a link"),
            (#"(?m)^\s{0,3}(?:#{1,6}|[-*•]|\d+[.)])\s+"#, ""),
            (#"[*`]+"#, ""),
            // A long path is its last part.
            (#"(?<![\w/])~?(?:/[\w.\-]+){2,}/([\w.\-]+)"#, "$1"),
        ] {
            t = t.replacingOccurrences(of: p, with: r, options: .regularExpression)
        }
        let lines = t.split(whereSeparator: \.isNewline).map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        return lines.map { $0.last.map { ".!?:;,。！？".contains($0) } == true ? $0 : $0 + "." }.joined(separator: " ")
            .replacingOccurrences(of: #"\s{2,}"#, with: " ", options: .regularExpression)
    }

    // MARK: - Short

    /// Whole sentences up to `limit`; a first sentence longer than that is cut at a word.
    static func shorten(_ text: String, limit: Int) -> String {
        guard text.count > limit else { return text }
        var out = ""
        text.enumerateSubstrings(in: text.startIndex..., options: .bySentences) { s, _, _, stop in
            guard let s, out.count + s.count <= limit else { stop = true; return }
            out += s
        }
        if out.trimmingCharacters(in: .whitespaces).isEmpty {
            let cut = text.prefix(limit)
            out = String(cut.lastIndex(of: " ").map { cut[..<$0] } ?? cut) + "."
        }
        return out.trimmingCharacters(in: .whitespaces) + " " + more
    }
}
