import Foundation

/// An app, plain folder, web link or mail draft.
///
/// Pure: the file system is injected, so tests need no real apps. Paths
/// resolve only to existing plain folders and to apps right inside an
/// application folder (never another file, package or program); names resolve to a well-known home folder ("downloads",
/// "desktop") or to `<name>.app` in the usual application folders,
/// case-insensitively. The client opens folders in Finder and apps with
/// NSWorkspace; nothing here launches anything.
public enum OpenTarget: Equatable, Sendable {
    case folder(path: String)
    case app(path: String)
    case link(url: URL, browser: URL?)

    public enum LinkError: String, Error {
        case scheme = "open_scheme_refused"
        case invalid = "open_invalid_url"
    }

    /// A refused scheme never falls through to an application lookup.
    public static func linkURL(_ name: String) throws -> URL? {
        let text = name.trimmingCharacters(in: .whitespaces)
        guard text.range(of: #"^[a-zA-Z][a-zA-Z0-9+.-]*:"#, options: .regularExpression) != nil else { return nil }
        let scheme = text.prefix { $0 != ":" }.lowercased()
        guard ["http", "https", "mailto"].contains(scheme) else { throw LinkError.scheme }
        guard text.count <= 200, !text.contains("\\"),
              let decoded = text.removingPercentEncoding,
              decoded.rangeOfCharacter(from: .controlCharacters) == nil,
              let url = URL(string: text, encodingInvalidCharacters: false)
                  ?? asciiLink(text).flatMap({ URL(string: $0, encodingInvalidCharacters: false) }),
              let parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
              parts.user == nil, parts.password == nil else { throw LinkError.invalid }
        if scheme == "mailto" {
            guard parts.host == nil, parts.fragment == nil,
                  parts.percentEncodedPath.range(of: #"^[^@/:,;?&%]+@[\w.-]+$"#, options: .regularExpression) != nil,
                  (parts.queryItems ?? []).allSatisfy({ ["subject", "body"].contains($0.name.lowercased()) && $0.value != nil })
            else { throw LinkError.invalid }
        } else {
            guard let host = parts.percentEncodedHost, !host.isEmpty, !host.contains("%"),
                  parts.port.map({ (1...65535).contains($0) }) ?? true else { throw LinkError.invalid }
        }
        return url
    }

    /// `text` with only its non-ASCII characters percent-encoded: Foundation's own
    /// encoding would also change the escapes already there (%3A to %253A). Nil
    /// for a host with other letters, which stays refused as before.
    private static func asciiLink(_ text: String) -> String? {
        let rest = text.range(of: "://").map { text[$0.upperBound...] } ?? text[...]
        let host = rest.prefix { !"/?#".contains($0) }
        guard host.utf8.allSatisfy({ $0 < 0x80 }) else { return nil }
        return text.utf8.reduce(into: "") { out, byte in
            out += byte < 0x80 ? String(UnicodeScalar(byte)) : String(format: "%%%02X", byte)
        }
    }

    /// A path another computer answers: `//server/share`, or a folder of the
    /// Mac's automounter, where a look connects to the computer it names
    /// (`_names_other` in src/openpa/undo/osfile.py).
    static func namesOtherComputer(_ path: String) -> Bool {
        if path.hasPrefix("//") { return true }
        var parts = path.lowercased().split(separator: "/")[...]
        if parts.starts(with: ["system", "volumes", "data"]) { parts = parts.dropFirst(3) }
        return parts.first.map { ["net", "network", "home"].contains($0) } ?? false
    }

    /// Spoken folder names -> path under the home folder ("" = home itself),
    /// or an absolute path.
    public static let folders: [String: String] = [
        "home": "", "home folder": "", "desktop": "Desktop", "documents": "Documents", "downloads": "Downloads",
        "pictures": "Pictures", "music": "Music", "movies": "Movies", "public": "Public",
        "applications": "/Applications",
    ]

    public static func appDirectories(home: String) -> [String] {
        ["/Applications", "/Applications/Utilities", "/System/Applications", "/System/Applications/Utilities",
         home + "/Applications"]
    }

    /// - Parameters:
    ///   - isFolder: true when `path` is an existing plain folder (not a package).
    ///   - list: the entry names of a directory.
    public static func resolve(_ name: String, home: String, isFolder: (String) -> Bool,
                               list: (String) -> [String]) -> OpenTarget? {
        let n = name.trimmingCharacters(in: .whitespaces)
        guard !n.isEmpty, !n.contains("\0") else { return nil }
        if n.hasPrefix("/") || n == "~" || n.hasPrefix("~/") {
            let raw = n.hasPrefix("~") ? home + n.dropFirst() : n
            guard !namesOtherComputer(raw) else { return nil }  // before anything looks at it
            let path = (raw as NSString).standardizingPath
            if isFolder(path) { return .folder(path: path) }
            // The full path of an app right inside an application folder opens it, as its name does.
            let (dir, name) = ((path as NSString).deletingLastPathComponent, (path as NSString).lastPathComponent)
            guard name.lowercased().hasSuffix(".app"),
                  let apps = appDirectories(home: home).first(where: { $0.lowercased() == dir.lowercased() }),
                  let hit = list(apps).first(where: { $0.lowercased() == name.lowercased() }) else { return nil }
            return .app(path: apps + "/" + hit)
        }
        let low = n.lowercased()
        if let sub = folders[low] {
            let path = sub.hasPrefix("/") ? sub : sub.isEmpty ? home : home + "/" + sub
            if isFolder(path) { return .folder(path: path) }
        }
        guard !n.contains("/") else { return nil }
        let want = low.hasSuffix(".app") ? low : low + ".app"
        for dir in appDirectories(home: home) {
            if let hit = list(dir).first(where: { $0.lowercased() == want }) { return .app(path: dir + "/" + hit) }
        }
        return nil
    }
}
