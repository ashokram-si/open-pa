import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp

/// A list that can't be read stays as it is until the user starts a new one.
@MainActor
@Test func anUnreadableListIsNeverWrittenOver() {
    let suite = "io.github.ashokram-si.openpa.never-touch-tests"
    guard let store = UserDefaults(suiteName: suite) else { return }
    store.removePersistentDomain(forName: suite)
    let was = PasswordManagers.list
    defer { store.removePersistentDomain(forName: suite); PasswordManagers.list = was }
    let broken = Data("[{".utf8), bank = PasswordManagers.App(name: "Fixture Bank", bundleID: nil)
    store.set(broken, forKey: PasswordManagers.othersKey)
    let state = AppState(store: store)
    #expect(state.neverTouchUnreadable && PasswordManagers.list.unreadable)
    state.neverTouch.append(bank)
    #expect(store.data(forKey: PasswordManagers.othersKey) == broken)
    state.startNewNeverTouchList()
    #expect(!state.neverTouchUnreadable && PasswordManagers.list == .init())
    #expect(store.data(forKey: PasswordManagers.unreadKey) == broken)
    state.neverTouch.append(bank)
    #expect(PasswordManagers.load(store) == .init(apps: [bank]))
}
