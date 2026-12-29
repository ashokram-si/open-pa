import AppKit
import OpenPACore
import SwiftUI

/// Settings > Privacy: the apps Open PA never touches. Password managers and
/// Open PA itself are always on the list; the user adds and removes the rest.
struct NeverTouchSection: View {
    @ObservedObject var state: AppState
    @ViewState private var chosen = ""
    @ViewState private var running: [PasswordManagers.App] = []

    static var always: String { L("Always on the list: Open PA itself, 1Password, Bitwarden, KeePass, KeePassXC, Dashlane, LastPass, Proton Pass, Keychain Access, Passwords and password prompt windows.") }
    static var explained: String { L("Open PA never clicks, types or opens anything in these apps, whoever asks: the AI, a voice command or another program. Their windows are black in the picture and their buttons are not listed. Pop-ups of a browser extension are not covered.") }

    /// Running apps with a Dock icon that are not on the list yet.
    static func choices() -> [PasswordManagers.App] {
        let own = ProcessInfo.processInfo.processIdentifier
        let apps = NSWorkspace.shared.runningApplications
            .filter { $0.activationPolicy == .regular && $0.processIdentifier != own }
            .compactMap { a in a.localizedName.map { PasswordManagers.App(name: $0, bundleID: a.bundleIdentifier) } }
            .filter { !PasswordManagers.matches(bundleID: $0.bundleID, appName: $0.name, title: nil) }
        return Array(Set(apps)).sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }

    var body: some View {
        Section(header: FormHeader(L("Apps Open PA never touches"))) {
            Text(Self.explained).font(T.callout).foregroundStyle(P.ink2)
            Text(Self.always).font(T.callout).foregroundStyle(P.ink2)
            if state.neverTouchUnreadable {
                Text(Self.unreadable).font(T.callout)
                Button("Start a new list") {
                    state.startNewNeverTouchList()
                    running = Self.choices()
                }
            } else {
                list
            }
        }
        .onAppear { running = Self.choices() }
        .onChange(of: state.neverTouch) { _, _ in running = Self.choices() }
    }

    static var unreadable: String { L("Your list of apps can't be read. Until you start a new one, Open PA does nothing in any app and its picture of your screen is black.") }

    @ViewBuilder private var list: some View {
        ForEach(state.neverTouch, id: \.self) { app in
            LabeledContent(app.name) {
                Button("Remove") { state.neverTouch.removeAll { $0 == app } }
                    .accessibilityLabel("Remove \(app.name) from the list")
            }
        }
        Picker("App", selection: $chosen) {
            Text("Choose a running app").tag("")
            ForEach(running, id: \.self) { Text($0.name).tag($0.bundleID ?? $0.name) }
        }
        Button("Add to the list") {
            guard let app = running.first(where: { ($0.bundleID ?? $0.name) == chosen }) else { return }
            if !state.neverTouch.contains(app) { state.neverTouch.append(app) }
            chosen = ""
            running = Self.choices()
        }
        .disabled(chosen.isEmpty)
    }
}
