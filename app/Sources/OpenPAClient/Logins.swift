import AppKit
import ApplicationServices
import Foundation
import LocalAuthentication
import OpenPACore
import Security

/// Saved logins (freefall 151). The Mac app fills them in by itself: no
/// command, message to the brain, log line or receipt ever has one, so there is
/// nothing here for an AI to read or ask for.
public struct SavedLogin: Hashable, Sendable {
    public var site: String
    public var user: String
    public init(site: String, user: String) { self.site = site; self.user = user }
}

public enum LoginSite {
    /// The site of an https page, or nil. The exact host, in its ASCII form, so
    /// a look-alike letter is another site. Only a leading "www." is dropped.
    public static func of(_ url: URL?) -> String? {
        guard let url, let c = URLComponents(url: url, resolvingAgainstBaseURL: true), c.scheme?.lowercased() == "https",
              c.user == nil, c.password == nil, c.port == nil || c.port == 443,
              var h = c.encodedHost?.lowercased(), !h.isEmpty else { return nil }
        if h.hasSuffix(".") { h.removeLast() }
        if h.hasPrefix("www."), h.dropFirst(4).contains(".") { h.removeFirst(4) }
        guard h.contains("."), !h.contains("%"), !h.contains(where: \.isWhitespace), h.first != ".", !h.contains("..") else { return nil }
        return h
    }

    /// What the user typed or pasted: "example.com" or the page's address.
    public static func typed(_ s: String) -> String? {
        let t = s.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty, !t.contains(where: \.isWhitespace) else { return nil }
        return of(URL(string: t.contains("://") ? t : "https://" + t))
    }
}

/// "Fill in my login" opens the list. It never fills anything in by itself.
public enum LoginWords {
    public static func asks(_ s: String) -> Bool {
        let t = s.lowercased().trimmingCharacters(in: .whitespacesAndNewlines.union(.punctuationCharacters))
        return t.range(of: #"^(please )?(fill in|fill|enter|use) (my |the |a )?(saved )?(login|log-in|log in|password)( details)?( here| for me)?( please)?$"#,
                       options: .regularExpression) != nil
    }
}

/// The login Keychain, under a service of its own: `KeychainStore` hands its
/// keys to the brain and must never list these.
public struct LoginStore: Sendable {
    public var service: String
    public init(service: String = KeychainStore.service + ".logins") { self.service = service }

    private func query(_ l: SavedLogin) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
         kSecAttrAccount as String: l.site + "\n" + l.user]
    }

    public func save(_ l: SavedLogin, password: String) -> Bool {
        let q = query(l)
        let a: [String: Any] = [kSecValueData as String: Data(password.utf8),
                                kSecAttrLabel as String: "Open PA login",
                                kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]
        return KeychainWrite.save(update: { SecItemUpdate(q as CFDictionary, a as CFDictionary) },
                                  insert: { SecItemAdd(q.merging(a) { _, new in new } as CFDictionary, nil) })
    }

    /// Only `LoginFiller` calls this, after Touch ID or the Mac password. The
    /// app asks for those, not the Keychain item: a Keychain that asks by itself
    /// needs an entitlement that only a build signed by a paid team can have.
    /// Another program that reads the item gets macOS's own question.
    func password(_ l: SavedLogin) -> String? {
        var q = query(l)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let d = out as? Data else { return nil }
        return String(data: d, encoding: .utf8)
    }

    public func remove(_ l: SavedLogin) -> Bool { SecItemDelete(query(l) as CFDictionary) == errSecSuccess }

    /// Sites and user names, never a password.
    public func all() -> [SavedLogin] {
        let q: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
                                kSecReturnAttributes as String: true, kSecMatchLimit as String: kSecMatchLimitAll]
        var out: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let items = out as? [[String: Any]] else { return [] }
        return items.compactMap { i -> SavedLogin? in
            let p = (i[kSecAttrAccount as String] as? String ?? "").split(separator: "\n", maxSplits: 1, omittingEmptySubsequences: false)
            return p.count == 2 ? SavedLogin(site: String(p[0]), user: String(p[1])) : nil
        }.sorted { ($0.site, $0.user) < ($1.site, $1.user) }
    }
}

/// Touch ID, or the Mac password where there is none.
public enum LoginOwner {
    public static func confirm(_ reason: String) async -> Bool {
        await withCheckedContinuation { done in
            LAContext().evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason) { ok, _ in done.resume(returning: ok) }
        }
    }
}

/// Browsers whose page address can be trusted: the running program has to carry
/// its maker's signature. The team IDs were read from the browsers themselves.
public enum LoginBrowser {
    static let requirements = [
        "com.apple.Safari": #"identifier "com.apple.Safari" and anchor apple"#,
        "com.google.Chrome": #"identifier "com.google.Chrome" and anchor apple generic and certificate leaf[subject.OU] = "EQHXZ8M8AV""#,
        "org.mozilla.firefox": #"identifier "org.mozilla.firefox" and anchor apple generic and certificate leaf[subject.OU] = "43AQ936H96""#,
    ]

    public static func isGenuine(_ pid: pid_t) -> Bool {
        guard let id = NSRunningApplication(processIdentifier: pid)?.bundleIdentifier, let text = requirements[id] else { return false }
        var code: SecCode?, need: SecRequirement?
        guard SecCodeCopyGuestWithAttributes(nil, [kSecGuestAttributePid: pid] as CFDictionary, [], &code) == errSecSuccess, let code,
              SecRequirementCreateWithString(text as CFString, [], &need) == errSecSuccess, let need else { return false }
        return SecCodeCheckValidity(code, [], need) == errSecSuccess
    }
}

public enum LoginProblem: String, Error, Sendable {
    case browser = "This works in Safari, Chrome and Firefox. Bring the page to the front first."
    case page = "The page could not be read. Nothing was filled in."
    case site = "The page has no secure address, or part of it comes from another site. Nothing was filled in."
    case noField = "There is no password field on this page yet."
    case manyFields = "This page has more than one password field, as when you choose a new password. Nothing was filled in."
    case changed = "The page changed. Nothing was filled in."
    case refused = "The page did not take the login. Check its fields."
    case missing = "The saved login could not be read from the Keychain."
}

/// Finds the one password field of a page and fills it in. Generic, so the
/// rules are tested without a browser.
struct LoginForm<E> {
    var page: (pid_t) -> E?
    /// The page's text fields in reading order; nil when they can't all be read.
    var fields: (E) -> [E]?
    var role: (E) -> String?
    var subrole: (E) -> String?  // "" when it has none, nil when the read failed
    var parent: (E) -> E?
    var url: (E) -> URL?
    var usable: (E) -> Bool  // on the page with a size, and enabled
    var value: (E) -> String?
    var set: (E, String) -> Bool
    var same: (E, E) -> Bool

    struct Found { var site: String, user: E?, password: E }

    /// Every web area from the field up to the page is on this site.
    private func belongs(_ field: E, to page: E, _ site: String) -> Bool {
        var at = field
        for _ in 0..<300 {
            guard let r = role(at) else { return false }
            if r == "AXWebArea", LoginSite.of(url(at)) != site { return false }
            if same(at, page) { return true }
            guard let up = parent(at) else { return false }
            at = up
        }
        return false
    }

    func find(_ pid: pid_t) -> Result<Found, LoginProblem> {
        guard let page = page(pid) else { return .failure(.page) }
        guard let site = LoginSite.of(url(page)) else { return .failure(.site) }
        guard let all = fields(page) else { return .failure(.page) }
        var secure: [Int] = []
        for (i, f) in all.enumerated() {
            guard let r = role(f), let s = subrole(f) else { return .failure(.page) }
            if ElementContext.isSecure(role: r, subrole: s), usable(f) { secure.append(i) }
        }
        guard let i = secure.first else { return .failure(.noField) }
        guard secure.count == 1 else { return .failure(.manyFields) }
        guard belongs(all[i], to: page, site) else { return .failure(.site) }
        let before = all[..<i].last { usable($0) }
        let user = before.flatMap { f in
            ["AXTextField", "AXComboBox"].contains(role(f) ?? "") && subrole(f) != "AXSearchField" && belongs(f, to: page, site) ? f : nil
        }
        return .success(Found(site: site, user: user, password: all[i]))
    }

    /// Returns whether the user name went in too. A name already there is kept.
    func fill(_ pid: pid_t, _ login: SavedLogin, expecting: Found, password: () -> String?) -> Result<Bool, LoginProblem> {
        guard case .success(let now) = find(pid), now.site == login.site, same(now.password, expecting.password) else { return .failure(.changed) }
        guard let secret = password(), !secret.isEmpty else { return .failure(.missing) }
        var named = false
        if let u = now.user, !login.user.isEmpty, let v = value(u) {
            named = v == login.user || (v.isEmpty && set(u, login.user))
        }
        // The page can react to the name: look at the field once more.
        guard case .success(let last) = find(pid), last.site == login.site, same(last.password, now.password) else { return .failure(.changed) }
        guard set(last.password, secret), value(last.password)?.isEmpty == false else { return .failure(.refused) }
        return .success(named)
    }
}

extension LoginForm where E == AXUIElement {
    /// For a browser without the search: the whole page, or nil past the limits.
    private static func walk(_ page: AXUIElement) -> [AXUIElement]? {
        let end = ProcessInfo.processInfo.systemUptime + 4
        var stack = [page], out: [AXUIElement] = [], seen = 0
        while let e = stack.popLast() {
            seen += 1
            guard seen < 20_000, ProcessInfo.processInfo.systemUptime < end else { return nil }
            AXUIElementSetMessagingTimeout(e, 0.5)
            guard case .value(let r) = SecureFieldMask.string(e, kAXRoleAttribute) else { return nil }
            if ["AXTextField", "AXTextArea", "AXComboBox"].contains(r) { out.append(e); continue }
            switch SecureFieldMask.liveAX.children(e) {
            case .value(let kids): stack += kids.reversed()
            case .absent: break
            case .failed: return nil
            }
        }
        return out
    }

    static let live = LoginForm(
        page: { pid in
            SecureFieldMask.enableManualAccessibility(pid: pid)
            let app = AXUIElementCreateApplication(pid)
            AXUIElementSetMessagingTimeout(app, 1)
            guard case .value(let window) = SecureFieldMask.element(app, kAXFocusedWindowAttribute) else { return nil }
            var level = [window], seen = 0
            while !level.isEmpty {
                var next: [AXUIElement] = []
                var pages: [AXUIElement] = []
                for e in level {
                    seen += 1
                    guard seen < 3000 else { return nil }
                    AXUIElementSetMessagingTimeout(e, 0.5)
                    if case .value("AXWebArea") = SecureFieldMask.string(e, kAXRoleAttribute) { pages.append(e) } else {
                        next += SecureFieldMask.elements(e, kAXChildrenAttribute)
                    }
                }
                // Two pages side by side: which one is meant is not known.
                if !pages.isEmpty { return pages.count == 1 ? pages[0] : nil }
                level = next
            }
            return nil
        },
        fields: { page in
            switch SecureFieldMask.searchTextFields(page) {
            case .value(let f):
                f.forEach { AXUIElementSetMessagingTimeout($0, 0.5) }
                return f.count < SecureFieldMask.searchLimit ? f : nil
            case .failed: return nil
            case .absent: return walk(page)
            }
        },
        role: { if case .value(let r) = SecureFieldMask.string($0, kAXRoleAttribute) { return r }; return nil },
        subrole: {
            switch SecureFieldMask.string($0, kAXSubroleAttribute) {
            case .value(let s): return s
            case .absent: return ""
            case .failed: return nil
            }
        },
        parent: { if case .value(let p) = SecureFieldMask.element($0, kAXParentAttribute) { return p }; return nil },
        url: { e in
            var v: CFTypeRef?
            guard AXUIElementCopyAttributeValue(e, kAXURLAttribute as CFString, &v) == .success else { return nil }
            return v as? URL
        },
        usable: { e in
            guard case .value(let f) = SecureFieldMask.frame(e), f.width > 1, f.height > 1 else { return false }
            var v: CFTypeRef?
            guard AXUIElementCopyAttributeValue(e, kAXEnabledAttribute as CFString, &v) == .success else { return true }
            return v as? Bool ?? true
        },
        value: { if case .value(let s) = SecureFieldMask.string($0, kAXValueAttribute) { return s }; return nil },
        set: { AXUIElementSetAttributeValue($0, kAXValueAttribute as CFString, $1 as CFString) == .success },
        same: { CFEqual($0, $1) })
}

/// What the app uses. `look` says which site is in front; `fill` checks all of
/// it again. Both talk to another app: never on the main thread.
public final class LoginFiller: @unchecked Sendable {
    public struct Seen: @unchecked Sendable {
        public let pid: pid_t
        public let site: String
        let again: (SavedLogin, () -> String?) -> Result<Bool, LoginProblem>
    }
    private let genuine: (pid_t) -> Bool
    private let find: (pid_t) -> Result<Seen, LoginProblem>

    init<E>(form: LoginForm<E>, genuine: @escaping (pid_t) -> Bool) {
        self.genuine = genuine
        find = { pid in
            form.find(pid).map { f in Seen(pid: pid, site: f.site) { form.fill(pid, $0, expecting: f, password: $1) } }
        }
    }

    public convenience init() { self.init(form: LoginForm<AXUIElement>.live, genuine: LoginBrowser.isGenuine) }

    public func look(_ pid: pid_t) -> Result<Seen, LoginProblem> {
        genuine(pid) ? find(pid) : .failure(.browser)
    }

    public func fill(_ login: SavedLogin, into seen: Seen, from store: LoginStore) -> Result<Bool, LoginProblem> {
        guard genuine(seen.pid) else { return .failure(.browser) }
        return seen.again(login) { store.password(login) }
    }
}
