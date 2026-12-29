import Foundation
import os

/// The language of the question box, the receipt and undo. The texts are the
/// Windows app's locale files (clients/app/locales). English stays in the code
/// as the fallback, so a safety question is never empty when a file or a key is
/// missing. Nothing switches by itself: only the user's pick counts.
public enum Words {
    /// "" is English.
    public static let languages: [(code: String, name: String)] = [
        ("", "English"), ("nl", "Nederlands"), ("hi", "हिन्दी (beta)"), ("ta", "தமிழ் (beta)"),
    ]

    public struct Table: Sendable, Equatable {
        public var code = ""
        public var texts: [String: String] = [:]
        public static let english = Table()

        public init(code: String = "", texts: [String: String] = [:]) {
            self.code = code
            self.texts = texts
        }
    }

    /// Tests run side by side: each one sets its own language here.
    @TaskLocal public static var testing: Table?
    private static let picked = OSAllocatedUnfairLock(initialState: Table.english)

    public static var table: Table { testing ?? picked.withLock { $0 } }
    public static var isEnglish: Bool { table.code.isEmpty }
    public static var locale: Locale { isEnglish ? .autoupdatingCurrent : Locale(identifier: table.code) }

    /// The language of the app's own screens. English is named outright, or a
    /// Mac set to Hindi would switch by itself.
    public static var screens: Locale {
        Locale(identifier: isEnglish ? "en_\(Locale.current.region?.identifier ?? "US")" : table.code)
    }

    /// The screens' texts for the picked language (<code>.lproj, made by
    /// bundle.sh from app/Resources/Screens), or the app itself for English.
    static var screenBundle: Bundle {
        guard !isEnglish, let path = Bundle.main.path(forResource: table.code, ofType: "lproj") else { return .main }
        return Bundle(path: path) ?? .main
    }

    public static func use(_ t: Table) { picked.withLock { $0 = t } }

    /// The app's own Resources, else the repo it was built from.
    public static func folders(resources: URL?, bundlePath: String) -> [URL] {
        (resources.map { [$0.appendingPathComponent("Words")] } ?? [])
            + [URL(fileURLWithPath: BrainLaunch.rootNextTo(bundlePath: bundlePath)).appendingPathComponent("clients/app/locales")]
    }

    /// English when the code is not one of ours or its file can't be read.
    public static func load(_ code: String, from folders: [URL]) -> Table {
        guard !code.isEmpty, languages.contains(where: { $0.code == code }) else { return .english }
        for f in folders {
            guard let data = try? Data(contentsOf: f.appendingPathComponent("\(code).json")),
                  let texts = try? JSONDecoder().decode([String: String].self, from: data) else { continue }
            // The files name the key as Windows keyboards do.
            return Table(code: code, texts: texts.mapValues { $0.replacingOccurrences(of: "Enter", with: "Return") })
        }
        return .english
    }

    /// What the brain says, in the picked language; else its own English text.
    public static func said(_ text: String, _ how: Said?) -> String {
        guard !isEnglish, let how else { return text }
        return say(how.key, text, how.with)
    }

    /// The text for `key`, with its `{name}` blanks filled; else the English one.
    public static func say(_ key: String, _ english: @autoclosure () -> String, _ blanks: [String: String] = [:]) -> String {
        guard let text = table.texts[key], !text.isEmpty else { return english() }
        // One pass: a blank inside the user's own words stays as it is.
        var out = "", rest = text[...]
        while let open = rest.firstIndex(of: "{"), let close = rest[open...].firstIndex(of: "}") {
            guard let fill = blanks[String(rest[rest.index(after: open)..<close])] else { return english() }
            out += rest[..<open] + fill
            rest = rest[rest.index(after: close)...]
        }
        return out + rest
    }
}

extension Words {
    /// A text kept in a list (an AI's description, a page's name), in the picked language.
    public static func screen(_ english: String) -> String {
        screenBundle.localizedString(forKey: english, value: english, table: nil)
    }
}

/// A screen text that is built as a plain String, in the picked language; the
/// English one when it is missing. `Text("…")` needs no help: it follows
/// `Words.screens` in the environment.
public func L(_ text: String.LocalizationValue) -> String {
    String(localized: text, bundle: Words.screenBundle, locale: Words.screens)
}
