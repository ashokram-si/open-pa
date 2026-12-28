import AppKit
import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp
@testable import OpenPAClient

/// Saved logins (freefall 151), with a made-up page. No browser is touched.
@MainActor @Suite(.serialized) struct LoginTests {
    static let secret = "corr3ct-horse-Zq"

    final class Node: @unchecked Sendable {
        var role: String, subrole: String?, url: String?, value = "", usable = true, takes = true
        weak var parent: Node?
        var kids: [Node]
        var onSet: () -> Void = {}
        init(_ role: String, _ subrole: String? = "", url: String? = nil, _ kids: [Node] = []) {
            self.role = role; self.subrole = subrole; self.url = url; self.kids = kids
            kids.forEach { $0.parent = self }
        }
        var all: [Node] { [self] + kids.flatMap(\.all) }
    }

    final class Page: @unchecked Sendable {
        let name = Node("AXTextField"), pass = Node("AXTextField", "AXSecureTextField")
        var root: Node
        init(_ url: String = "https://www.example.com/login") { root = Node("AXWebArea", url: url, []); put([name, pass]) }
        func put(_ kids: [Node]) { root.kids = kids; kids.forEach { $0.parent = root } }
        var form: LoginForm<Node> {
            LoginForm(page: { _ in self.root }, fields: { $0.all.filter { $0.role == "AXTextField" } }, role: { $0.role }, subrole: { $0.subrole },
                      parent: { $0.parent }, url: { $0.url.flatMap(URL.init(string:)) }, usable: { $0.usable }, value: { $0.value },
                      set: { n, v in
                          guard n.takes else { return false }
                          n.value = n.subrole == "AXSecureTextField" ? String(repeating: "•", count: v.count) : v
                          if n.subrole == "AXSecureTextField" { n.url = v }  // what the page really got
                          n.onSet()
                          return true
                      }, same: { $0 === $1 })
        }
    }

    let login = SavedLogin(site: "example.com", user: "ana")

    func fill(_ p: Page, _ l: SavedLogin? = nil, between: () -> Void = {}) -> Result<Bool, LoginProblem> {
        switch p.form.find(1) {
        case .failure(let e): return .failure(e)
        case .success(let f):
            between()
            return p.form.fill(1, l ?? login, expecting: f) { Self.secret }
        }
    }

    @Test func onlyTheExactSecureSiteCounts() {
        for s in ["https://example.com/a?b=c", "https://www.example.com", "https://EXAMPLE.com:443/", "https://example.com./"] {
            #expect(LoginSite.of(URL(string: s)) == "example.com", "\(s)")
        }
        for s in ["http://example.com", "https://example.com:8443", "https://ana@example.com", "https://example.com.evil.test", "https://login.example.com",
                  "https://examp1e.com", "https://exаmple.com", "data:text/html,example.com", "file:///example.com", "about:blank", "https://localhost"] {
            #expect(LoginSite.of(URL(string: s)) != "example.com", "\(s)")
        }
        #expect(LoginSite.typed(" https://www.example.com/login ") == "example.com" && LoginSite.typed("example.com") == "example.com")
        for s in ["", "example", "http://example.com", "two words.com", "javascript:alert(1)"] { #expect(LoginSite.typed(s) == nil, "\(s)") }
    }

    @Test func aPlainFormIsFilled() {
        let p = Page()
        #expect(fill(p) == .success(true) && p.name.value == "ana" && p.pass.url == Self.secret)
        let kept = Page()
        kept.name.value = "someone else"
        #expect(fill(kept) == .success(false) && kept.name.value == "someone else", "a name already there is kept")
        let search = Page()
        search.name.subrole = "AXSearchField"
        #expect(fill(search) == .success(false) && search.name.value.isEmpty)
    }

    @Test func otherPagesAreRefused() {
        func no(_ p: Page, _ why: LoginProblem, _ l: SavedLogin? = nil) {
            #expect(fill(p, l) == .failure(why))
            #expect(!p.root.all.contains { $0.url == Self.secret }, "\(why)")
        }
        no(Page("http://example.com"), .site)
        no(Page("https://example.com.evil.test"), .changed)
        let none = Page(); none.pass.usable = false
        no(none, .noField)
        let two = Page(); two.put([two.name, two.pass, Node("AXTextField", "AXSecureTextField")])
        no(two, .manyFields)
        let unread = Page(); unread.name.subrole = nil
        no(unread, .page)
        for src in ["https://ads.test/", "about:blank", nil] as [String?] {
            let framed = Page(); framed.put([Node("AXGroup", "", url: nil, [Node("AXWebArea", "", url: src, [framed.name, framed.pass])])])
            no(framed, .site)
        }
        let around = Page("https://evil.test"); around.put([Node("AXWebArea", "", url: "https://example.com", [around.name, around.pass])])
        no(around, .site)
        let stuck = Page(); stuck.pass.takes = false
        no(stuck, .refused)
    }

    @Test func aPageThatChangesGetsNothing() {
        let moved = Page()
        #expect(fill(moved, between: { moved.root.url = "https://evil.test/" }) == .failure(.changed))
        let swapped = Page(), other = Node("AXTextField", "AXSecureTextField")
        #expect(fill(swapped, between: { swapped.put([swapped.name, other]) }) == .failure(.changed))
        let late = Page()
        late.name.onSet = { late.root.url = "https://evil.test/" }  // reacts to the user name
        #expect(fill(late) == .failure(.changed))
        for p in [moved, swapped, late] { #expect(!p.root.all.contains { $0.url == Self.secret }) }
    }

    @Test func wordsThatOpenTheList() {
        for s in ["Fill in my login", "please fill in the password.", "use my saved login", "Enter my password here"] { #expect(LoginWords.asks(s), "\(s)") }
        for s in ["Fill in the form", "What is my password?", "fill in my login and send the mail", "delete my login", ""] { #expect(!LoginWords.asks(s), "\(s)") }
    }

    @Test func theKeychainKeepsItApart() throws {
        let store = LoginStore(service: "io.github.ashokram-si.openpa.login-tests-\(UUID().uuidString)")
        let b = SavedLogin(site: "example.com", user: "ben")
        defer { _ = store.remove(login); _ = store.remove(b) }
        try #require(store.save(login, password: "old") && store.save(b, password: "x") && store.save(login, password: Self.secret))
        #expect(store.all() == [login, b] && store.password(login) == Self.secret)
        #expect(!KeychainStore.accounts().contains { $0.contains("example.com") }, "never among the keys the brain gets")
        #expect(store.remove(login) && store.all() == [b] && store.password(login) == nil)
        #expect(LoginStore().service != KeychainStore.service)
    }

    /// Only a real browser passes; whichever of the three runs here is checked.
    @Test func aBrowserHasToBeGenuine() {
        #expect(!LoginBrowser.isGenuine(getpid()) && !LoginBrowser.isGenuine(1) && !LoginBrowser.isGenuine(-5))
        for app in NSWorkspace.shared.runningApplications where LoginBrowser.requirements[app.bundleIdentifier ?? ""] != nil {
            #expect(LoginBrowser.isGenuine(app.processIdentifier), "\(app.bundleIdentifier ?? "")")
            print("CHECKED", app.bundleIdentifier ?? "")
        }
    }

    // MARK: - The app

    func world(_ p: Page, yes: Bool = true) -> (AppState, TalkTests.World, LoginStore) {
        let w = TalkTests().world(), s = w.state!
        s.isAway = { false }
        s.loginStore = LoginStore(service: "io.github.ashokram-si.openpa.login-tests-\(UUID().uuidString)")
        s.loginFiller = LoginFiller(form: p.form, genuine: { _ in true })
        s.confirmOwner = { _ in yes }
        s.frontmostPID = { 4242 }
        s.ownPID = 1
        let me = ProcessIdentity.of(getpid())
        s.processIdentity = { _ in me }
        #expect(s.saveLogin(site: "https://example.com/x", user: "ana", password: Self.secret) == nil)
        return (s, w, s.loginStore)
    }

    @Test func itAsksThenFillsAndTellsNobody() async throws {
        let p = Page(), (s, w, store) = world(p)
        defer { _ = store.remove(login) }
        s.ask("Fill in my login")
        await TalkTests().waitFor { s.loginAsk?.choices.isEmpty == false }
        #expect(s.loginAsk?.choices == [login] && p.pass.value.isEmpty, "nothing before the click")
        s.fillIn(login)
        await TalkTests().waitFor { s.loginAsk?.note?.contains("Filled in") == true }
        #expect(p.pass.url == Self.secret && p.name.value == "ana")
        #expect(w.sent.isEmpty && s.tasks.isEmpty && s.answer == nil && s.pendingText.isEmpty, "the brain is not told")
        let shown = String(describing: s.loginAsk) + String(describing: s.logins) + String(describing: s.overlay.model.labelText)
        #expect(!shown.contains(Self.secret))
        let kept = s.defaults.dictionaryRepresentation().description
        #expect(!kept.contains(Self.secret) && !kept.contains("example.com"))
    }

    @Test func noTouchIDNoTaskNoLock() async {
        let p = Page(), (s, _, store) = world(p, yes: false)
        defer { _ = store.remove(login) }
        s.openLogins()
        await TalkTests().waitFor { s.loginAsk?.seen != nil }
        s.fillIn(SavedLogin(site: "evil.test", user: "ana"))
        #expect(s.loginAsk?.filling == false, "only a login from the list")
        s.fillIn(login)
        await TalkTests().waitFor { s.loginAsk?.note != nil }
        #expect(p.pass.value.isEmpty && s.loginAsk?.note?.contains("Not confirmed") == true)
        s.confirmOwner = { _ in await MainActor.run { s.live = true }; return true }  // something starts meanwhile
        s.fillIn(login)
        await TalkTests().waitFor { s.loginAsk?.seen == nil }
        #expect(p.pass.value.isEmpty)
        s.loginAsk = nil
        s.openLogins()
        #expect(s.loginAsk?.seen == nil && s.loginAsk?.note?.contains("task") == true)
        s.live = false
        s.isAway = { true }
        s.openLogins()
        #expect(s.loginAsk?.note == "The screen is locked.")
        s.userLeft(true)
        #expect(s.loginAsk == nil)
        #expect(p.pass.value.isEmpty)
    }

    @Test func anApprovalCountsOnlyForTheCardThatAskedForIt() async {
        let p = Page(), (s, _, store) = world(p)
        let other = SavedLogin(site: "example.com", user: "bob")
        #expect(s.saveLogin(site: other.site, user: other.user, password: "second") == nil)
        defer { _ = store.remove(login); _ = store.remove(other) }
        var prompts: [CheckedContinuation<Bool, Never>] = []
        s.confirmOwner = { _ in await withCheckedContinuation { c in Task { @MainActor in prompts.append(c) } } }
        s.openLogins()
        await TalkTests().waitFor { s.loginAsk?.choices.count == 2 }
        s.fillIn(login)
        await TalkTests().waitFor { prompts.count == 1 }
        s.loginAsk = nil  // Close, then the other one
        s.openLogins()
        await TalkTests().waitFor { s.loginAsk?.choices.count == 2 }
        s.fillIn(other)
        await TalkTests().waitFor { prompts.count == 2 }
        prompts.first?.resume(returning: true)
        try? await Task.sleep(nanoseconds: 50_000_000)
        #expect(p.pass.url != Self.secret && p.name.value.isEmpty, "the first approval is void")
        prompts.last?.resume(returning: true)
        await TalkTests().waitFor { s.loginAsk?.note?.contains("illed in") == true }
        #expect(p.name.value == "bob" && p.pass.url == "second")
    }

    /// Nothing outside these files may name the store that holds passwords.
    @Test func onlyTheLoginFilesTouchTheStore() throws {
        let src = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("Sources")
        let files = FileManager.default.enumerator(at: src, includingPropertiesForKeys: nil)!.compactMap { $0 as? URL }.filter { $0.pathExtension == "swift" }
        #expect(files.count > 50)
        for f in files where !["Logins.swift", "AppState+Logins.swift"].contains(f.lastPathComponent) {
            let text = try String(contentsOf: f, encoding: .utf8).replacingOccurrences(of: "var loginStore = LoginStore()", with: "")
            #expect(!text.contains("LoginStore") && !text.contains("loginStore"), "\(f.lastPathComponent)")
        }
        for name in ["OpenPAClient/Logins.swift", "OpenPAApp/AppState+Logins.swift"] {
            let text = try String(contentsOf: src.appendingPathComponent(name), encoding: .utf8)
            for bad in ["SessionLog", "NSPasteboard", "CGEvent", "sendText", "UserDefaults", "print("] { #expect(!text.contains(bad), "\(name): \(bad)") }
        }
    }
}
