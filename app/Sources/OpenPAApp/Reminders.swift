import Foundation
import OpenPACore
import UserNotifications

/// Reminders and timers the user asked for (src/openpa/server/reminders.py).
/// macOS keeps and rings them, also after a restart or when Open PA is closed.
/// Open PA stores no list of its own.
final class Reminders {
    /// macOS's notifications, or a stand-in in tests.
    struct Center {
        /// macOS asks the user once; after a no it answers no by itself.
        var allow: (@escaping (Bool) -> Void) -> Void
        var add: (_ id: String, _ at: Date, _ text: String, _ done: @escaping (Bool) -> Void) -> Void
        var waiting: (@escaping ([String]) -> Void) -> Void
        var remove: (String) -> Void
    }

    /// Nil: a program without a bundle has no notifications, so the brain is
    /// never told that this app takes reminders.
    var center: Center?
    var now: () -> Date = Date.init
    /// Taken back while macOS was still asking: never set after that.
    private var dropped: Set<String> = []

    var taker: ((ReminderAsk, @escaping (String) -> Void) -> Void)? {
        center == nil ? nil : { [weak self] ask, done in
            DispatchQueue.main.async { self?.take(ask, done) ?? done("failed") }
        }
    }

    static func id(_ reminder: String) -> String { "openpa.reminder." + reminder }

    func take(_ ask: ReminderAsk, _ done: @escaping (String) -> Void) {
        guard let center else { return done("failed") }
        let id = Self.id(ask.reminder)
        if ask.do == "cancel" {
            dropped.insert(id)
            center.waiting { all in
                center.remove(id)
                done(all.contains(id) ? "cancelled" : "gone")
            }
            return
        }
        guard let at = ask.at.map(Date.init(timeIntervalSince1970:)), at > now() else { return done("failed") }
        center.allow { [weak self] ok in
            guard ok else { return done("refused") }
            // The question of macOS may have been open for a while.
            guard let self, !self.dropped.contains(id), at > self.now() else { return done("failed") }
            center.add(id, at, ask.text ?? "") { [weak self] added in
                if self?.dropped.contains(id) != false {
                    center.remove(id)
                    return done("failed")
                }
                done(added ? "set" : "failed")
            }
        }
    }
}

extension Reminders.Center {
    static func system() -> Self? {
        guard Bundle.main.bundleIdentifier != nil, Bundle.main.bundlePath.hasSuffix(".app") else { return nil }
        let c = UNUserNotificationCenter.current()
        func main(_ run: @escaping () -> Void) { DispatchQueue.main.async(execute: run) }
        return Self(
            allow: { done in c.requestAuthorization(options: [.alert, .sound]) { ok, _ in main { done(ok) } } },
            add: { id, at, text, done in
                c.add(request(id, at, text)) { error in main { done(error == nil) } }
            },
            waiting: { done in c.getPendingNotificationRequests { all in main { done(all.map(\.identifier)) } } },
            remove: { c.removePendingNotificationRequests(withIdentifiers: [$0]) })
    }

    /// The moment itself, with its time zone: a trip or a clock change does not move it.
    static func request(_ id: String, _ at: Date, _ text: String) -> UNNotificationRequest {
        let content = UNMutableNotificationContent()
        content.title = text.isEmpty ? "Timer" : "Reminder"
        content.body = text.isEmpty ? "Your timer has ended." : text
        content.sound = .default
        var utc = Calendar(identifier: .gregorian)
        utc.timeZone = TimeZone(identifier: "UTC")!
        var parts = utc.dateComponents([.year, .month, .day, .hour, .minute, .second], from: at)
        parts.calendar = utc
        parts.timeZone = utc.timeZone
        return UNNotificationRequest(identifier: id, content: content, trigger: UNCalendarNotificationTrigger(dateMatching: parts, repeats: false))
    }
}
