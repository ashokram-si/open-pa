import AppKit
import OpenPACore
import SwiftUI
import UserNotifications

/// Tells the user through macOS that a task ended or waits for them, only
/// while they are away. Off until they turn it on and macOS allows it. It
/// never says what the task is, names no file and nobody, and has no buttons:
/// an answer is given in Open PA.
final class AwayNotice: ObservableObject {
    enum Event { case ended, needsAnswer }

    /// macOS's notifications, or a stand-in in tests.
    struct Center {
        /// Asks once; after a no, macOS answers no by itself.
        var allow: (@escaping (Bool) -> Void) -> Void
        var allowed: (@escaping (Bool) -> Void) -> Void
        var post: (String) -> Void
        var clear: () -> Void
    }

    static let idle: Double = 30
    static let locked = "Open PA needs you"
    static let refused = "macOS does not let Open PA send notifications. Turn them on in System Settings > Notifications > Open PA, then try again."

    static func words(_ e: Event) -> String {
        e == .ended ? "A task has ended." : "A task waits for your answer."
    }

    private let store: UserDefaults
    var center = Center.none
    /// Seconds since the keyboard, mouse or trackpad was used.
    var idleSeconds: () -> Double = {
        CGEventSource.secondsSinceLastEventType(.hidSystemState, eventType: CGEventType(rawValue: ~0)!)
    }
    @Published private(set) var isOn: Bool
    @Published private(set) var note: String?
    var after: (Double, @escaping () -> Void) -> Void = { s, run in DispatchQueue.main.asyncAfter(deadline: .now() + s, execute: run) }
    private(set) var screenLocked = false
    private var turn = 0
    private var shown = false

    init(store: UserDefaults) {
        self.store = store
        isOn = store.bool(forKey: "awayNotices")
    }

    func set(_ on: Bool) {
        note = nil
        guard on else {
            save(false)
            return clear()
        }
        center.allow { [weak self] ok in
            self?.save(ok)
            self?.note = ok ? nil : Self.refused
        }
    }

    /// macOS may have been told no since: then the switch says so.
    func check() {
        guard isOn else { return }
        center.allowed { [weak self] ok in
            guard let self, self.isOn, !ok else { return }
            self.save(false)
            self.note = Self.refused
        }
    }

    private func save(_ on: Bool) {
        isOn = on
        store.set(on, forKey: "awayNotices")
    }

    func tell(_ e: Event) {
        guard isOn, !screenLocked else { return }
        turn += 1
        let idle = idleSeconds()
        if idle >= Self.idle { return show(Self.words(e)) }
        // They may have left just now, or it was Open PA's own typing: look
        // once more when 30 s have passed.
        let mine = turn
        after(Self.idle - idle + 0.5) { [weak self] in
            guard let self, self.turn == mine, self.isOn, !self.screenLocked, self.idleSeconds() >= Self.idle else { return }
            self.show(Self.words(e))
        }
    }

    /// `working`: a task is under way, so it now waits for the user.
    func lock(_ on: Bool, working: Bool) {
        let was = screenLocked
        turn += 1
        screenLocked = on
        if !on { clear() } else if isOn, working, !was { show(Self.locked) }
    }

    private func show(_ text: String) {
        shown = true
        center.post(text)
    }

    /// The user is back, or what it was about is over.
    func clear() {
        turn += 1
        guard shown else { return }
        shown = false
        center.clear()
    }
}

extension AwayNotice.Center {
    /// Says nothing and allows nothing: a program without a bundle has no notifications.
    static let none = Self(allow: { $0(false) }, allowed: { $0(false) }, post: { _ in }, clear: {})

    private static let id = "openpa.away"  // one at a time: a new one takes the place of the old

    static func system() -> Self {
        guard Bundle.main.bundleIdentifier != nil, Bundle.main.bundlePath.hasSuffix(".app") else { return none }
        let c = UNUserNotificationCenter.current()
        return Self(
            allow: { done in c.requestAuthorization(options: [.alert]) { ok, _ in DispatchQueue.main.async { done(ok) } } },
            allowed: { done in c.getNotificationSettings { s in DispatchQueue.main.async { done(s.authorizationStatus == .authorized) } } },
            post: { text in
                let content = UNMutableNotificationContent()
                content.title = text == AwayNotice.locked ? text : "Open PA"
                if text != AwayNotice.locked { content.body = text }
                c.add(UNNotificationRequest(identifier: id, content: content, trigger: nil))
            },
            clear: { c.removeDeliveredNotifications(withIdentifiers: [id]) })
    }
}

/// Settings > General: the switch, and what a notification says.
struct AwayNoticeSection: View {
    @ObservedObject var away: AwayNotice

    var body: some View {
        Section(header: FormHeader(L("Notifications"))) {
            Toggle(isOn: Binding(get: { away.isOn }, set: { away.set($0) })) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Tell me when I'm away")
                    Text("When a task ends or needs an answer and you have not used this Mac for 30 seconds. It never says what the task is. On a locked screen it says only “\(AwayNotice.locked)”.")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
            if let note = away.note { Text(note).font(T.callout).foregroundStyle(P.ink2) }
        }
        .onAppear { away.check() }
    }
}
