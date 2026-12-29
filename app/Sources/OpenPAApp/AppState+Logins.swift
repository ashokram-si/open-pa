import AppKit
import OpenPAClient
import OpenPACore
import SwiftUI

/// Saved logins (freefall 151): the user picks one, confirms with Touch ID, and
/// this app writes it into the page. See `Logins.swift` for the rules.
struct LoginAsk {
    /// An approval counts only for the card that asked for it.
    let id = UUID()
    var picked: SavedLogin?
    var seen: LoginFiller.Seen?
    var choices: [SavedLogin] = []
    var note: String?
    var filling = false
}

extension AppState {
    static let loginsExplained = "Kept in this Mac's Keychain. Open PA fills one in only after you pick it and use Touch ID or your Mac password, and only on that exact site in Safari, Chrome or Firefox. No AI gets it, and Open PA never presses Sign in."

    /// The app the user was in before Open PA's own window.
    private var loginTarget: ProcessIdentity? {
        if let p = frontmostPID(), p != ownPID { return processIdentity(p) }
        guard let b = appBeforeBox, ProcessIdentity.stillBound(b, current: processIdentity(b.pid)) else { return nil }
        return b
    }

    /// Why no login may be filled in at this moment, or nil. A task's AI sees
    /// the screen, so the two never happen together.
    func loginBlocked(_ pid: pid_t?) -> String? {
        if isAway() { return "The screen is locked." }
        if live || !pendingText.isEmpty || TaskBook.activeIndex(session: brainSession, in: tasks) != nil {
            return "Open PA is doing a task. Stop it first: the AI must not see the page meanwhile."
        }
        if let pid, let app = NSRunningApplication(processIdentifier: pid),
           PasswordManagers.matches(bundleID: app.bundleIdentifier, appName: app.localizedName, title: nil) {
            return "This app is on your list of apps Open PA never touches."
        }
        return nil
    }

    func openLogins() {
        let target = loginTarget
        if let why = loginBlocked(target?.pid) { loginAsk = LoginAsk(note: why); return }
        guard let target else { loginAsk = LoginAsk(note: LoginProblem.browser.rawValue); return }
        loginAsk = LoginAsk(note: "Looking at the page")
        let filler = loginFiller, store = loginStore
        Task { [weak self] in
            let (seen, all) = await Task.detached { (filler.look(target.pid), store.all()) }.value
            guard let self, self.loginAsk != nil else { return }
            switch seen {
            case .failure(let p): self.loginAsk = LoginAsk(note: p.rawValue)
            case .success(let s):
                let mine = all.filter { $0.site == s.site }
                self.loginAsk = LoginAsk(seen: s, choices: mine,
                                         note: mine.isEmpty ? "No login is saved for \(s.site). Add it in Settings > Logins." : nil)
            }
        }
    }

    func fillIn(_ login: SavedLogin) {
        guard let ask = loginAsk, let seen = ask.seen, !ask.filling, ask.choices.contains(login), login.site == seen.site,
              let bound = processIdentity(seen.pid) else { return }
        loginAsk?.filling = true
        loginAsk?.picked = login
        let filler = loginFiller, store = loginStore
        Task { [weak self] in
            guard let confirm = self?.confirmOwner else { return }
            let yes = await confirm("fill in your login for \(login.site)")
            guard let self, let now = self.loginAsk, now.filling, now.id == ask.id, now.picked == login else { return }
            guard yes else { self.loginAsk?.filling = false; self.loginAsk?.note = "Not confirmed. Nothing was filled in."; return }
            // Time has passed: a task may have started, or the browser quit.
            if let why = self.loginBlocked(seen.pid) { self.loginAsk = LoginAsk(note: why); return }
            guard ProcessIdentity.stillBound(bound, current: self.processIdentity(seen.pid)) else {
                self.loginAsk = LoginAsk(note: LoginProblem.changed.rawValue)
                return
            }
            let done = await Task.detached { filler.fill(login, into: seen, from: store) }.value
            switch done {
            case .failure(let p): self.loginAsk = LoginAsk(note: p.rawValue)
            case .success(let named):
                self.loginAsk = LoginAsk(note: named ? "Filled in. Check the page, then sign in yourself."
                                                     : "The password is filled in. Check the user name, then sign in yourself.")
            }
        }
    }

    /// Returns why it was not saved, or nil.
    func saveLogin(site: String, user: String, password: String) -> String? {
        guard let host = LoginSite.typed(site) else { return "Type the site's address, such as example.com. It has to be an https site." }
        let name = user.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.contains("\n") else { return "The user name has to be on one line." }
        guard !password.isEmpty else { return "Type the password." }
        guard loginStore.save(SavedLogin(site: host, user: name), password: password) else { return "The Keychain did not save it." }
        logins = loginStore.all()
        return nil
    }

    func removeLogin(_ l: SavedLogin) {
        _ = loginStore.remove(l)
        logins = loginStore.all()
    }
}

/// In the command box: which login, then Touch ID.
struct LoginCard: View {
    @ObservedObject var state: AppState
    let ask: LoginAsk
    var openSettings: () -> Void = {}

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(ask.seen.map { "Fill in a login on \($0.site)?" } ?? "Fill in a login").font(T.body).foregroundStyle(P.ink)
                Spacer(minLength: 0)
                Button("Close") { state.loginAsk = nil }.buttonStyle(LinkButton())
            }
            ForEach(ask.choices, id: \.self) { l in
                Button(l.user.isEmpty ? "Fill in the password" : "Fill in \(l.user)") { state.fillIn(l) }.disabled(ask.filling)
            }
            if let n = ask.note {
                Text(n).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
            if ask.choices.isEmpty { Button("Open Settings") { openSettings() }.buttonStyle(LinkButton()) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Settings > Logins. A saved password is never shown again.
struct LoginsPane: View {
    @ObservedObject var state: AppState
    @ViewState private var site = ""
    @ViewState private var user = ""
    @ViewState private var password = ""
    @ViewState private var note: String?

    var body: some View {
        Form {
            Section(header: FormHeader(L("Saved logins"))) {
                Text(AppState.loginsExplained).font(T.callout).foregroundStyle(P.ink2)
                if state.logins.isEmpty { Text("None yet.").font(T.callout).foregroundStyle(P.ink2) }
                ForEach(state.logins, id: \.self) { l in
                    LabeledContent(l.user.isEmpty ? l.site : "\(l.site), \(l.user)") {
                        Button("Remove") { state.removeLogin(l) }
                            .accessibilityLabel("Remove the login \(l.user) for \(l.site)")
                    }
                }
            }
            Section(header: FormHeader(L("Add or replace one"))) {
                TextField("Site", text: $site, prompt: Text("example.com"))
                TextField("User name", text: $user)
                SecureField("Password", text: $password)
                if let note { Text(note).font(T.callout).foregroundStyle(P.ink2) }
                Button("Save in Keychain") {
                    note = state.saveLogin(site: site, user: user, password: password)
                    password = ""
                    if note == nil { site = ""; user = ""; note = "Saved." }
                }
                .disabled(site.isEmpty || password.isEmpty)
                Text("Already use a password manager? Keep using it: it does this in more places.").font(T.callout).foregroundStyle(P.ink2)
            }
        }
        .onAppear { state.logins = state.loginStore.all() }
        .onDisappear { password = "" }
    }
}
