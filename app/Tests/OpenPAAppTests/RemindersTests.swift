import Foundation
import OpenPACore
import Testing
import UserNotifications
@testable import OpenPAApp
@testable import OpenPAClient

/// OPA-oth-11. No real notification is set: the center is a stand-in.
@MainActor @Suite struct RemindersTests {
    final class Fake {
        var says = true, set: [String: (Date, String)] = [:], asking: ((Bool) -> Void)?, holds = false
        var center: Reminders.Center {
            .init(allow: { if self.holds { self.asking = $0 } else { $0(self.says) } },
                  add: { self.set[$0] = ($1, $2); $3(true) },
                  waiting: { $0(Array(self.set.keys)) }, remove: { self.set[$0] = nil })
        }
    }

    func make() -> (Reminders, Fake) {
        let r = Reminders(), f = Fake()
        r.center = f.center
        r.now = { Date(timeIntervalSince1970: 1000) }
        return (r, f)
    }

    func set(_ at: Double? = 2000) -> ReminderAsk { ReminderAsk(id: "a", do: "set", reminder: "r1", at: at, text: "call Ana") }
    let cancel = ReminderAsk(id: "b", do: "cancel", reminder: "r1")

    @Test func setAndCancel() {
        let (r, f) = make()
        var out: [String] = []
        r.take(set()) { out.append($0) }
        #expect(f.set[Reminders.id("r1")]?.1 == "call Ana" && f.set[Reminders.id("r1")]?.0.timeIntervalSince1970 == 2000)
        r.take(cancel) { out.append($0) }
        r.take(cancel) { out.append($0) }
        #expect(out == ["set", "cancelled", "gone"] && f.set.isEmpty)
    }

    @Test func aNoOfMacOSOrAPassedTimeSetsNothing() {
        let (r, f) = make()
        var out: [String] = []
        f.says = false
        r.take(set()) { out.append($0) }
        f.says = true
        r.take(set(500)) { out.append($0) }
        r.take(set(nil)) { out.append($0) }
        #expect(out == ["refused", "failed", "failed"] && f.set.isEmpty)
    }

    @Test func aYesAfterItWasTakenBackSetsNothing() {
        let (r, f) = make()
        var out: [String] = []
        f.holds = true
        r.take(set()) { out.append($0) }
        r.take(cancel) { out.append($0) }
        f.asking?(true)
        #expect(out == ["gone", "failed"] && f.set.isEmpty)
    }

    @Test func theMomentKeepsItsTimeZone() throws {
        let at = Date(timeIntervalSince1970: 4_102_444_800)  // far ahead, so it has a next date
        let q = Reminders.Center.request("x", at, "")
        #expect(q.content.body == "Your timer has ended." && q.trigger?.repeats == false)
        #expect((q.trigger as? UNCalendarNotificationTrigger)?.nextTriggerDate() == at)
    }

    @Test func aSessionOffersItOnlyWhenTheAppHasNotifications() throws {
        var cfg = SessionConfig()
        cfg.captureEnabled = false
        cfg.inputTap = false
        let s = ClientSession(config: cfg, overlay: nil)
        #expect(!s.capabilities.contains("reminders") && Reminders().taker == nil)
        var sent: [Envelope] = []
        s.connection.sentTap = { sent.append($0) }
        s.reminders = { _, done in done("set") }
        #expect(s.capabilities.contains("reminders"))
        func ask(_ r: ReminderAsk) throws { s.handle(Envelope(type: EventType.reminderAsk, ts: 0, data: try JSONValue.from(r))) }
        try ask(set())
        #expect(try sent.last?.payload(ReminderAnswer.self) == ReminderAnswer(id: "a", outcome: "set"))
        s.setAway(true)
        try ask(set())
        #expect(try sent.last?.payload(ReminderAnswer.self) == ReminderAnswer(id: "a", outcome: "failed"))
        try ask(cancel)
        #expect(try sent.last?.payload(ReminderAnswer.self) == ReminderAnswer(id: "b", outcome: "set"))
    }
}
