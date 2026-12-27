import AppKit
import CoreGraphics

/// Whether the user is at this Mac: not while the screen is locked, nor while
/// another user has it (fast user switching).
public final class LockWatch {
    private var locked = false, switchedAway = false
    private var observers: [(NotificationCenter, NSObjectProtocol)] = []
    private let changed: (Bool) -> Void

    public static let lockedName = Notification.Name("com.apple.screenIsLocked")
    public static let unlockedName = Notification.Name("com.apple.screenIsUnlocked")

    /// What the system says now, for a session that opens behind the lock.
    public static func isAway(_ now: [String: Any]? = CGSessionCopyCurrentDictionary() as? [String: Any]) -> Bool {
        guard let now else { return false }  // not known: only a change tells
        return now["CGSSessionScreenIsLocked"] as? Bool == true || now[kCGSessionOnConsoleKey as String] as? Bool == false
    }

    /// `changed` runs on the main queue with true at once when the user is
    /// away, and with false only when both the lock and the switch are over.
    public init(locks: NotificationCenter = DistributedNotificationCenter.default(),
                users: NotificationCenter = NSWorkspace.shared.notificationCenter, changed: @escaping (Bool) -> Void) {
        self.changed = changed
        for (center, name, away) in [
            (locks, Self.lockedName, true), (locks, Self.unlockedName, false),
            (users, NSWorkspace.sessionDidResignActiveNotification, true),
            (users, NSWorkspace.sessionDidBecomeActiveNotification, false),
        ] {
            let lock = name == Self.lockedName || name == Self.unlockedName
            observers.append((center, center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                self?.now(lock: lock, away: away)
            }))
        }
    }

    private func now(lock: Bool, away: Bool) {
        let before = locked || switchedAway
        if lock { locked = away } else { switchedAway = away }
        // Said again each time the user leaves: it costs nothing and misses nothing.
        if away || before != (locked || switchedAway) { changed(locked || switchedAway) }
    }

    deinit { observers.forEach { $0.removeObserver($1) } }
}
