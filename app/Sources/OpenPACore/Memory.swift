import Foundation

/// A small local memory of the user's recent tasks and stated preferences.
///
/// Stored only in `~/.openpa/memory.json` (folder 0700, file 0600). It
/// leaves the Mac only inside the planner prompt sent to the model the user
/// chose (`memory.set`, PROTOCOL.md). Viewable and clearable in Settings.
public final class MemoryStore {
    public struct Entry: Codable, Equatable, Sendable, Identifiable {
        public var text: String
        public var at: Date
        public var id: String { "\(at.timeIntervalSince1970)|\(text)" }
        public init(text: String, at: Date) {
            self.text = text
            self.at = at
        }
    }

    public struct Contents: Codable, Equatable, Sendable {
        public var version = 1
        public var tasks: [Entry] = []
        public var preferences: [Entry] = []
        public init() {}
        public var isEmpty: Bool { tasks.isEmpty && preferences.isEmpty }
    }

    public static let maxTasks = 12
    public static let maxPreferences = 12
    public static let maxEntryChars = 200
    public static let maxContextChars = 1_500

    public let directory: URL
    public var url: URL { directory.appendingPathComponent("memory.json") }
    public private(set) var contents = Contents()

    public static var defaultDirectory: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".openpa")
    }

    public init(directory: URL = MemoryStore.defaultDirectory) {
        self.directory = directory
        contents = load()
    }

    public func load() -> Contents { Self.read(url) ?? Contents() }

    /// nil: there is a file, and this version cannot read it.
    private static func read(_ url: URL) -> Contents? {
        guard FileManager.default.fileExists(atPath: url.path) else { return Contents() }
        guard let d = try? Data(contentsOf: url), let c = try? JSONDecoder.memory.decode(Contents.self, from: d),
              c.version <= Contents().version else { return nil }
        return c
    }

    /// Copies of files this version could not read, beside memory.json.
    private var keptCopies: [URL] {
        let names = (try? FileManager.default.contentsOfDirectory(atPath: directory.path)) ?? []
        return names.filter { $0.hasPrefix("memory.json.kept") }.map(directory.appendingPathComponent)
    }

    /// Record a task the user asked for, plus the preference it states, if any.
    public func record(task: String, at now: Date = Date()) {
        guard let t = Self.clean(task) else { return }
        contents.tasks.removeAll { $0.text.caseInsensitiveCompare(t) == .orderedSame }
        contents.tasks.insert(Entry(text: t, at: now), at: 0)
        contents.tasks = Array(contents.tasks.prefix(Self.maxTasks))
        if let p = Self.statedPreference(in: task).flatMap(Self.clean) {
            contents.preferences.removeAll { $0.text.caseInsensitiveCompare(p) == .orderedSame }
            contents.preferences.insert(Entry(text: p, at: now), at: 0)
            contents.preferences = Array(contents.preferences.prefix(Self.maxPreferences))
        }
        try? save()
    }

    /// Something is on disk, also when this version cannot read it.
    public var hasFile: Bool { FileManager.default.fileExists(atPath: url.path) || !keptCopies.isEmpty }

    public func clear() throws {
        contents = Contents()
        for copy in keptCopies { try FileManager.default.removeItem(at: copy) }
        if FileManager.default.fileExists(atPath: url.path) { try FileManager.default.removeItem(at: url) }
    }

    /// Write with 0600 in a 0700 folder; refuses a folder another user owns or can write.
    public func save() throws {
        let fm = FileManager.default
        if !fm.fileExists(atPath: directory.path) {
            try fm.createDirectory(at: directory, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        }
        let attrs = try fm.attributesOfItem(atPath: directory.path)
        let owner = (attrs[.ownerAccountID] as? NSNumber)?.uint32Value
        let mode = (attrs[.posixPermissions] as? NSNumber)?.intValue ?? 0
        guard owner == getuid(), mode & 0o022 == 0 else { throw MemoryError.folderNotPrivate }
        if Self.read(url) == nil {
            // A newer Open PA or a broken disk wrote it: keep it, do not replace it (freefall 3378).
            let copy = directory.appendingPathComponent("memory.json.kept-\(UUID().uuidString.prefix(8))")
            try fm.moveItem(at: url, to: copy)
            try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: copy.path)
        }
        let data = try JSONEncoder.memory.encode(contents)
        let tmp = directory.appendingPathComponent(".memory.json.tmp")
        try? fm.removeItem(at: tmp)
        guard fm.createFile(atPath: tmp.path, contents: data, attributes: [.posixPermissions: 0o600]) else {
            throw MemoryError.writeFailed
        }
        if fm.fileExists(atPath: url.path) {
            _ = try fm.replaceItemAt(url, withItemAt: tmp)
        } else {
            try fm.moveItem(at: tmp, to: url)
        }
        try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: url.path)
    }

    /// The short context the planner gets ("" when empty).
    public func context() -> String { Self.context(contents) }

    public static func context(_ c: Contents) -> String { summary(c).text }

    /// How many saved entries the summary has no room for.
    public static func omittedFromContext(_ c: Contents) -> Int { summary(c).omitted }

    /// Whole entries only, up to the first that does not fit: a preference cut
    /// in the middle loses its condition ("only when presenting", freefall 3329).
    private static func summary(_ c: Contents) -> (text: String, omitted: Int) {
        var left = maxContextChars  // well under WireLimits.memoryChars
        var omitted = c.preferences.count + c.tasks.count
        var text = ""
        for (heading, entries) in [("Stated preferences: ", c.preferences), ("Recent tasks (newest first): ", c.tasks)] {
            var lead = (text.isEmpty ? "" : "\n") + heading
            for e in entries {
                let size = lead.unicodeScalars.count + e.text.unicodeScalars.count
                // Never empty: that would tell the brain that Memory was turned off.
                guard size <= left else { return (text.isEmpty ? "(No saved entry is short enough to send.)" : text, omitted) }
                text += lead + e.text
                left -= size
                omitted -= 1
                lead = " | "
            }
        }
        return (text, omitted)
    }

    /// "Remember that I use Arc", "I prefer dark mode", "always reply in French".
    public static func statedPreference(in text: String) -> String? {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let lower = t.lowercased()
        for p in ["remember that ", "remember: ", "remember "] where lower.hasPrefix(p) {
            return String(t.dropFirst(p.count))
        }
        for p in ["i prefer ", "i always ", "i never ", "i like ", "i use ", "call me ", "always ", "never ", "my name is "]
        where lower.hasPrefix(p) {
            return t
        }
        return nil
    }

    /// One line, capped, with anything that looks like a key or password dropped.
    static func clean(_ text: String) -> String? {
        let words = text.split(whereSeparator: \.isWhitespace).map(String.init).filter { !looksSecret($0) }
        let lower = text.lowercased()
        if ["password", "passcode", "api key", "secret", "token"].contains(where: lower.contains) { return nil }
        let t = words.joined(separator: " ")
        guard !t.isEmpty else { return nil }
        return String(t.prefix(maxEntryChars))
    }

    static func looksSecret(_ w: String) -> Bool {
        let core = w.trimmingCharacters(in: .punctuationCharacters)
        guard core.count >= 20 else { return false }
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_./+="))
        guard core.unicodeScalars.allSatisfy(allowed.contains) else { return false }
        return core.contains(where: \.isNumber) && core.contains(where: \.isLetter)
    }
}

public enum MemoryError: Error, Equatable { case folderNotPrivate, writeFailed }

/// Which task updates go into memory: only tasks the user started (typed,
/// spoken or re-activated), when they become active, with memory on and
/// outside the first-run dry run. A task the model added (`task add
/// "Always ..."`) never becomes a stored task or preference.
public enum MemoryPolicy {
    public static func remembers(_ t: TaskUpdated, memoryOn: Bool, firstRun: Bool) -> Bool {
        memoryOn && !firstRun && t.startedByUser && t.state == "active"
    }
}

extension JSONEncoder {
    static var memory: JSONEncoder {
        let e = JSONEncoder()
        e.dateEncodingStrategy = .iso8601
        e.outputFormatting = [.prettyPrinted, .sortedKeys]
        return e
    }
}

extension JSONDecoder {
    static var memory: JSONDecoder {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .iso8601
        return d
    }
}
