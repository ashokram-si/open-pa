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

    /// The apps the user added, as saved.
    public struct List: Equatable, Sendable {
        public var apps: [App] = []
        /// Something is saved, but not a list. Nobody knows which apps are on
        /// it, so every app counts as listed until the user starts a new one.
        public var unreadable = false
        public init(apps: [App] = [], unreadable: Bool = false) {
            self.apps = apps
            self.unreadable = unreadable
        }
    }

    private static let lock = NSLock()
    nonisolated(unsafe) private static var current = List()
    /// The user's own list, the same for every session of this program: a
    /// change counts at once, also for a task that runs.
    public static var list: List {
        get { lock.withLock { current } }
        set { lock.withLock { current = newValue } }
    }
    public static var others: [App] {
        get { list.apps }
        set { lock.withLock { current.apps = newValue } }
    }
    /// The key of the list in the app's settings.
    public static let othersKey = "neverTouch"
    /// Where a list that could not be read is kept once the user starts a new one.
    public static let unreadKey = "neverTouchUnread"

    public static func load(_ d: UserDefaults) -> List {
        guard let saved = d.object(forKey: othersKey) else { return List() }
        guard let data = saved as? Data, let apps = try? JSONDecoder().decode([App].self, from: data) else { return List(unreadable: true) }
        return List(apps: apps)
    }

    public static func save(_ apps: [App], _ d: UserDefaults) {
        d.set(try? JSONEncoder().encode(apps), forKey: othersKey)
    }

    /// The user starts a new list. What could not be read is kept beside it.
    public static func reset(_ d: UserDefaults) {
        d.set(d.object(forKey: othersKey), forKey: unreadKey)
        d.removeObject(forKey: othersKey)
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
    public static func matches(bundleID: String?, appName: String?, title: String?, list: List = list) -> Bool {
        if list.unreadable { return true }
        // "Open and Save Panel Service (Bank)": the dialog is Bank's.
        if bundleID == panelService, let host = appName.flatMap(panelHost) {
            return matches(bundleID: nil, appName: host, title: nil, list: list)
        }
        return isBuiltIn(bundleID: bundleID, appName: appName, title: title) || isAdded(bundleID: bundleID, appName: appName, list: list)
    }

    static func isAdded(bundleID: String?, appName: String?, list: List = list) -> Bool {
        let name = squash(appName ?? "")
        return list.apps.contains { app in
            // A helper has the app's id and, after a dot, a part of its own.
            if let a = app.bundleID, !a.isEmpty, let b = bundleID, (b.lowercased() + ".").hasPrefix(a.lowercased() + ".") { return true }
            return !name.isEmpty && squash(app.name) == name
        }
    }

    /// The program of macOS that shows the open and save dialogs of apps in a sandbox.
    public static let panelService = "com.apple.appkit.xpc.openAndSavePanelService"

    /// The app a dialog of `panelService` is for: macOS puts it in brackets behind that program's name.
    static func panelHost(_ name: String) -> String? {
        guard let i = name.firstIndex(of: "("), name.hasSuffix(")") else { return nil }
        let host = String(name[name.index(after: i)...].dropLast())
        return host.isEmpty ? nil : host
    }

    /// Whether a program lies inside an app on the list, whatever its own
    /// name and id are: a helper, or an app within the app.
    public static func isInsideListed(_ path: String, list: List = list) -> Bool {
        let parts = path.split(separator: "/")
        return parts.indices.contains { i in
            guard parts[i].lowercased().hasSuffix(".app") else { return false }
            let app = "/" + parts[...i].joined(separator: "/")
            let bundle = Bundle(path: app)
            let names = [String(parts[i].dropLast(4))] + ["CFBundleDisplayName", "CFBundleName"]
                .compactMap { bundle?.object(forInfoDictionaryKey: $0) as? String }
            return names.contains { matches(bundleID: bundle?.bundleIdentifier, appName: $0, title: nil, list: list) }
        }
    }

    /// A program that belongs to an app on the list, though its own name and
    /// id don't say so. `frontListed`: such an app is in front, and a file
    /// dialog then counts as its own.
    public static func isPart(path: String?, bundleID: String?, list: List = list, frontListed: () -> Bool) -> Bool {
        if let path, isInsideListed(path, list: list) { return true }
        return bundleID == panelService && frontListed()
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
    /// `bundleOf` names a window owner's bundle id; `isPart` says it belongs
    /// to an app on the list all the same (`isPart(path:)`). In Private mode
    /// `capturedPID` is the bound process: only its own windows cover its
    /// vaults in the frame, since other apps' windows are not captured.
    public static func rects(_ windows: [[String: Any]], me: pid_t = ProcessInfo.processInfo.processIdentifier,
                             capturedPID: pid_t? = nil,
                             isPart: (pid_t) -> Bool = { _ in false },
                             bundleOf: (pid_t) -> String?) -> [CGRect] {
        var out: [CGRect] = [], above: [CGRect] = [], aboveTarget: [CGRect] = []
        var parts: [pid_t: Bool] = [:]
        func part(_ p: pid_t) -> Bool {
            if let known = parts[p] { return known }
            let is_ = isPart(p)
            parts[p] = is_
            return is_
        }
        for w in windows {
            guard let pid = (w[kCGWindowOwnerPID as String] as? NSNumber).map({ pid_t($0.int32Value) }),
                  (w[kCGWindowIsOnscreen as String] as? Bool) ?? true,
                  let b = w[kCGWindowBounds as String] as? NSDictionary,
                  let r = CGRect(dictionaryRepresentation: b as CFDictionary), r.width > 0, r.height > 0
            else { continue }
            if matches(bundleID: bundleOf(pid), appName: w[kCGWindowOwnerName as String] as? String,
                       title: w[kCGWindowName as String] as? String) || part(pid) {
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
