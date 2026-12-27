import CoreGraphics
import Foundation

/// The apps Open PA never touches: password managers, the system's password
/// windows, and the apps the user added in Settings > Privacy. Their windows
/// are blacked out of every frame before encoding, on the whole screen and in
/// Private mode, their controls are never listed, and `Executor` refuses every
/// action on them. Matched by bundle id, else by the app's name (case and
/// punctuation ignored), so a renamed copy of a known app still counts.
public enum PasswordManagers {
    /// An app the user added.
    public struct App: Codable, Equatable, Hashable, Sendable {
        public var name: String
        public var bundleID: String?
        public init(name: String, bundleID: String?) {
            self.name = name
            self.bundleID = bundleID
        }
    }

    private static let lock = NSLock()
    nonisolated(unsafe) private static var added: [App] = []
    /// The user's own list, the same for every session of this program: a
    /// change counts at once, also for a task that runs.
    public static var others: [App] {
        get { lock.withLock { added } }
        set { lock.withLock { added = newValue } }
    }
    /// The key of the list in the app's settings.
    public static let othersKey = "neverTouch"

    public static func load(_ d: UserDefaults) -> [App] {
        d.data(forKey: othersKey).flatMap { try? JSONDecoder().decode([App].self, from: $0) } ?? []
    }

    public static func save(_ apps: [App], _ d: UserDefaults) {
        d.set(try? JSONEncoder().encode(apps), forKey: othersKey)
    }

    public static let bundleIDs: Set<String> = [
        "com.1password.1password", "com.agilebits.onepassword7", "com.agilebits.onepassword-osx",
        "com.bitwarden.desktop", "org.keepassxc.keepassxc", "com.dashlane.dashlanephonefinal", "com.dashlane.Dashlane",
        "com.lastpass.LastPass", "me.proton.pass.electron", "ch.protonmail.pass",
        // System: Keychain Access, the Passwords app, password and Touch ID prompts.
        "com.apple.keychainaccess", "com.apple.Passwords", "com.apple.SecurityAgent",
    ]
    /// App names (squashed: lowercase letters and digits only), as prefixes.
    public static let names = ["1password", "bitwarden", "keepassxc", "keepass", "dashlane", "lastpass", "protonpass",
                               "keychainaccess"]
    /// System Settings shows passwords in a pane titled Passwords.
    public static let settingsBundle = "com.apple.systempreferences"

    static func squash(_ s: String) -> String {
        String(s.lowercased().unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) }.map(Character.init))
    }

    /// Whether a window belongs to a password manager or an app the user added.
    public static func matches(bundleID: String?, appName: String?, title: String?) -> Bool {
        isBuiltIn(bundleID: bundleID, appName: appName, title: title) || isAdded(bundleID: bundleID, appName: appName)
    }

    static func isAdded(bundleID: String?, appName: String?) -> Bool {
        let name = squash(appName ?? "")
        return others.contains { app in
            if let a = app.bundleID, let b = bundleID, a.lowercased() == b.lowercased() { return true }
            return !name.isEmpty && squash(app.name) == name
        }
    }

    /// One of the apps that are always on the list.
    public static func isBuiltIn(bundleID: String?, appName: String?, title: String?) -> Bool {
        if let b = bundleID {
            if bundleIDs.contains(b) { return true }
            if b == settingsBundle, let t = title, squash(t) == "passwords" { return true }
        }
        let name = squash(appName ?? "")
        if name == "passwords" { return true }  // the Passwords app, by name
        return !name.isEmpty && names.contains { name.hasPrefix($0) }
    }

    /// The visible parts of on-screen password manager windows in a
    /// CGWindowList answer (front to back, Quartz global points). A window in
    /// front covers a vault only when it is a normal window (layer 0), fully
    /// opaque by its alpha, shared with capture and not this app's own (the
    /// capture leaves Open PA's windows out, so what is behind them shows).
    /// `bundleOf` names a window owner's bundle id. In Private mode
    /// `capturedPID` is the bound process: only its own windows cover its
    /// vaults in the frame, since other apps' windows are not captured.
    public static func rects(_ windows: [[String: Any]], me: pid_t = ProcessInfo.processInfo.processIdentifier,
                             capturedPID: pid_t? = nil,
                             bundleOf: (pid_t) -> String?) -> [CGRect] {
        var out: [CGRect] = [], above: [CGRect] = [], aboveTarget: [CGRect] = []
        for w in windows {
            guard let pid = (w[kCGWindowOwnerPID as String] as? NSNumber).map({ pid_t($0.int32Value) }),
                  (w[kCGWindowIsOnscreen as String] as? Bool) ?? true,
                  let b = w[kCGWindowBounds as String] as? NSDictionary,
                  let r = CGRect(dictionaryRepresentation: b as CFDictionary), r.width > 0, r.height > 0
            else { continue }
            if matches(bundleID: bundleOf(pid), appName: w[kCGWindowOwnerName as String] as? String,
                       title: w[kCGWindowName as String] as? String) {
                out += visibleParts(r, above: capturedPID == pid ? aboveTarget : above)
            }
            let layer = (w[kCGWindowLayer as String] as? NSNumber)?.intValue ?? -1
            let alpha = (w[kCGWindowAlpha as String] as? NSNumber)?.doubleValue ?? 0
            let shared = (w[kCGWindowSharingState as String] as? NSNumber)?.intValue ?? 0
            if layer == 0, alpha >= 1, shared != 0, pid != me {
                above.append(r)
                if capturedPID == pid { aboveTarget.append(r) }
            }
        }
        return out
    }

    /// `rect` minus every rect in `above`, as non-overlapping rects.
    public static func visibleParts(_ rect: CGRect, above: [CGRect]) -> [CGRect] {
        var parts = [rect]
        for hole in above {
            parts = parts.flatMap { p -> [CGRect] in
                let h = p.intersection(hole)
                guard !h.isNull, !h.isEmpty else { return [p] }
                var pieces: [CGRect] = []
                if h.minY > p.minY { pieces.append(CGRect(x: p.minX, y: p.minY, width: p.width, height: h.minY - p.minY)) }
                if h.maxY < p.maxY { pieces.append(CGRect(x: p.minX, y: h.maxY, width: p.width, height: p.maxY - h.maxY)) }
                if h.minX > p.minX { pieces.append(CGRect(x: p.minX, y: h.minY, width: h.minX - p.minX, height: h.height)) }
                if h.maxX < p.maxX { pieces.append(CGRect(x: h.maxX, y: h.minY, width: p.maxX - h.maxX, height: h.height)) }
                return pieces
            }
        }
        return parts
    }
}
