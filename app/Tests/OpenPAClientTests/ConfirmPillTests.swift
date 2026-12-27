import AppKit
import CoreGraphics
import Foundation
import SwiftUI
import Testing

@testable import OpenPAClient
import OpenPACore

/// The confirmation pill never says yes on its own: Now has no Return shortcut,
/// ignores the first second, ignores input Open PA posted (tagged, or while
/// the executor acts), takes a click or key only after the user's pointer has
/// rested on the pill 0.8 s, and every approval is logged with its source. No
/// event is posted: CGEvents are built only to read their fields.
@Suite struct ConfirmPillTests {
    final class Box: @unchecked Sendable {
        var t = 100.0
        var injected: String?
        var answers: [(String, Bool)] = []
        var log: [String] = []
    }

    func model() -> (BuddyModel, Box) {
        let m = BuddyModel()
        let b = Box()
        m.clock = { b.t }
        m.injectedReason = { b.injected }
        m.onConfirm = { id, ok, _ in b.answers.append((id, ok)) }
        m.onLog = { b.log.append($0.text) }
        m.requestConfirm(id: "c1", summary: "Press Send", countdown: 10)
        return (m, b)
    }

    /// The user's pointer arrives on the pill at `at` and stays there.
    func rest(_ m: BuddyModel, _ b: Box, at t: Double) {
        b.t = t
        m.hoverConfirm(true)
    }

    @Test func nowIgnoresTheFirstSecond() {
        let (m, b) = model()
        rest(m, b, at: 100)  // resting on it from the start
        b.t = 100.9
        m.answerConfirm(true, source: .click)
        #expect(m.confirm != nil && b.answers.isEmpty)  // still waiting for the user
        #expect(b.log == ["confirmation c1: approval by click ignored: it came less than 1.0 s after the pill appeared"])
        b.t = 101
        m.answerConfirm(true, source: .click)
        #expect(m.confirm == nil && b.answers.count == 1 && b.answers[0] == ("c1", true))
    }

    @Test func inputOpenPAPostedNeverApproves() {
        for reason in ["the event was posted by Open PA", "Open PA was posting input"] {
            let (m, b) = model()
            b.t = 105
            b.injected = reason
            for source in [BuddyModel.ConfirmSource.click, .key, .accessibility, .program] {
                m.answerConfirm(true, source: source)
            }
            #expect(m.confirm != nil && b.answers.isEmpty)
            #expect(b.log.count == 4 && b.log.allSatisfy { $0.hasSuffix("ignored: \(reason)") })
            // A "no" always counts, whatever sent it.
            m.answerConfirm(false, source: .key)
            #expect(m.confirm == nil && b.answers.count == 1 && b.answers[0] == ("c1", false))
        }
    }

    @Test func everyApprovalIsLoggedWithItsSource() {
        for (source, words) in [(BuddyModel.ConfirmSource.click, "click"), (.key, "key"),
                                (.accessibility, "accessibility action")] {
            let (m, b) = model()
            rest(m, b, at: 100)
            b.t = 101
            m.answerConfirm(true, source: source)
            #expect(b.log == ["confirmation c1 approved (\(words))"])
            #expect(b.answers.count == 1 && b.answers[0].1)
        }
        // A cancel is not an approval: nothing to log.
        let (m, b) = model()
        m.answerConfirm(false)
        #expect(b.log.isEmpty)
    }

    // MARK: The pointer rests on the pill before a click counts

    /// #366 on FixtureApp: the pill stops just below the pointer, and a
    /// trackpad click on its way to the window underneath landed on Now 1.6 s
    /// after the pill appeared and typed a risky line nobody approved.
    @Test func aClickOnItsWayThroughNeverApproves() {
        let (m, b) = model()
        b.t = 101.6
        m.answerConfirm(true, source: .click)  // the pointer never rested on the pill
        rest(m, b, at: 101.6)
        b.t = 101.9
        m.answerConfirm(true, source: .click)  // crossed onto it 0.3 s ago
        m.answerConfirm(true, source: .key)
        #expect(m.confirm != nil && b.answers.isEmpty)
        #expect(b.log == [
            "confirmation c1: approval by click ignored: the pointer was not resting on the pill",
            "confirmation c1: approval by click ignored: the pointer rested on the pill less than 0.8 s",
            "confirmation c1: approval by key ignored: the pointer rested on the pill less than 0.8 s",
        ])
        b.t = 102.4  // rested 0.8 s: now it counts
        m.answerConfirm(true, source: .click)
        #expect(m.confirm == nil && b.answers.count == 1 && b.answers[0] == ("c1", true))
    }

    /// A fast move off the pill may never deliver the hover exit. The
    /// overlay's pointer poll ends the rest instead, so coming back and
    /// clicking at once is refused.
    @Test func aFastMoveOffThePillEndsTheRestWithoutAnExitEvent() {
        let (m, b) = model()
        rest(m, b, at: 101)
        b.t = 102  // rested 1 s: a click now would count
        #expect(m.confirm!.armed(at: b.t))
        m.pointerPolled(overPill: true)  // still on it: the rest goes on
        #expect(m.confirm!.armed(at: b.t))
        m.pointerPolled(overPill: false)  // left fast: no hover exit arrived
        b.t = 102.1
        m.hoverConfirm(true)  // back on the pill
        m.answerConfirm(true, source: .click)  // and a click at once
        #expect(m.confirm != nil && b.answers.isEmpty)
        #expect(b.log.last == "confirmation c1: approval by click ignored: the pointer rested on the pill less than 0.8 s")
    }

    @Test func leavingThePillRestartsTheRest() {
        let (m, b) = model()
        rest(m, b, at: 101)
        b.t = 101.5
        m.hoverConfirm(false)
        rest(m, b, at: 101.6)
        b.t = 102.2  // 1.2 s since the first arrival, 0.6 s since the second
        #expect(!m.confirm!.armed(at: b.t))
        m.answerConfirm(true, source: .click)
        #expect(b.answers.isEmpty)
        b.t = 102.4
        #expect(m.confirm!.armed(at: b.t))
        m.answerConfirm(true, source: .click)
        #expect(b.answers.count == 1 && b.answers[0].1)
    }

    /// Condition 1: a pointer move Open PA's executor posts never counts
    /// toward the rest. It neither starts one nor continues one: the rest
    /// starts again from the user's next move.
    @Test func pointerMovesOpenPAPostsNeverCountTowardTheRest() {
        let (m, b) = model()
        // The executor moves the pointer onto the pill and leaves it there.
        b.injected = "Open PA was posting input"
        rest(m, b, at: 101)
        #expect(m.confirm!.restStart == nil)
        #expect(m.confirm!.hoverStart == 101)  // the countdown still pauses
        b.injected = nil
        b.t = 105  // the pointer sat there 4 s, but nobody moved it
        #expect(!m.confirm!.armed(at: b.t))
        m.answerConfirm(true, source: .click)
        #expect(b.answers.isEmpty && b.log.last?.hasSuffix("the pointer was not resting on the pill") == true)

        // The user moves onto the pill; 0.5 s in, the executor moves it again.
        rest(m, b, at: 106)
        b.injected = "the event was posted by Open PA"
        rest(m, b, at: 106.5)
        #expect(m.confirm!.restStart == nil)
        b.injected = nil
        b.t = 107  // 1 s since the user's move, but the executor's move broke it
        m.answerConfirm(true, source: .click)
        #expect(b.answers.isEmpty)
        // The rest counts again from the user's next move.
        rest(m, b, at: 107.1)
        b.t = 107.9
        m.answerConfirm(true, source: .click)
        #expect(b.answers.count == 1 && b.answers[0] == ("c1", true))
    }

    /// Condition 2: a no never waits on the rest (nor on the first second):
    /// Cancel, Esc and the time-out answer no at once, with no pointer on
    /// the pill.
    @Test func aNoNeverWaitsOnTheRest() {
        for source in [BuddyModel.ConfirmSource.click, .key, .program] {  // Cancel, Esc, a state change
            let (m, b) = model()
            m.answerConfirm(false, source: source)  // at the instant the pill appears
            #expect(m.confirm == nil && b.answers.count == 1 && b.answers[0] == ("c1", false))
        }
        // While the pointer is still moving onto the pill, or Open PA is posting.
        let (m, b) = model()
        rest(m, b, at: 100.1)
        b.injected = "Open PA was posting input"
        m.answerConfirm(false, source: .click)
        #expect(b.answers.count == 1 && b.answers[0] == ("c1", false))
        // The time-out: nobody rested on the pill and the countdown runs out.
        let (m2, b2) = model()
        m2.advance(pointer: .zero, now: m2.confirm!.start + 10.1)
        #expect(m2.confirm == nil && b2.answers.count == 1 && b2.answers[0] == ("c1", false))
    }

    /// VoiceOver's "Do it now" has no pointer: it waits only the first second.
    @Test func theAccessibilityActionNeedsNoRest() {
        let (m, b) = model()
        b.t = 101
        m.answerConfirm(true, source: .accessibility)
        #expect(b.answers.count == 1 && b.answers[0] == ("c1", true))
    }

    /// Return still on its way from the agent's typed line must not press Now:
    /// the pill has Esc for Cancel and no default action. (Read from the
    /// source: SwiftUI does not expose a view's shortcuts.)
    @Test func nowHasNoReturnShortcut() throws {
        let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources/OpenPAClient/UI/BuddyViews.swift")
        let source = try String(contentsOf: file, encoding: .utf8)
        let start = try #require(source.range(of: "public struct ConfirmPill: View {"))
        let end = try #require(source.range(of: "struct PillTextButton", range: start.upperBound..<source.endIndex))
        let pill = String(source[start.lowerBound..<end.lowerBound])
        #expect(!pill.contains(".defaultAction"))
        #expect(pill.contains(".keyboardShortcut(.cancelAction)"))
    }

    /// freefall 1804: a long line made the pill wider than the screen, so its
    /// start was cut off. It stays inside its slot (600 x 60) on two lines.
    @Test func aLongQuestionStaysInsideItsSlot() {
        func size(_ text: String) -> CGSize {
            NSHostingController(rootView: ConfirmPill(summary: text, remaining: 5, total: 5, onApprove: { _ in }, onCancel: {}))
                .sizeThatFits(in: CGSize(width: 4000, height: 4000))
        }
        let long = size(String(repeating: "Type the whole message to Sam and ", count: 12))
        #expect(long.width <= 600 && long.height <= 60, "\(long)")
        let short = size("Click Send")
        #expect(short.height == 34 && short.width < 330, "\(short)")
        #expect(long.height > short.height, "the longer text uses a second line")
    }

    // MARK: Open PA's own input

    @Test func theExecutorMarksTheTimeItActs() {
        let tracker = InjectedInput()
        var t = 50.0
        tracker.clock = { t }
        #expect(!tracker.posting)
        tracker.begin()
        #expect(tracker.posting)
        tracker.begin()
        tracker.end()
        #expect(tracker.posting)  // the outer one still runs
        tracker.end()
        t += InjectedInput.grace / 2
        #expect(tracker.posting)  // events still in flight
        t += InjectedInput.grace
        #expect(!tracker.posting)
    }

    @Test func anExecutedLineCountsAsPosting() {
        let tracker = InjectedInput()
        var t = 50.0
        tracker.clock = { t }
        let e = Executor(mode: .drive, poster: RecordingPoster())
        e.injected = tracker
        _ = e.execute(.press(keys: ["return"]), mapping: nil)
        #expect(tracker.posting)
        t += 1
        #expect(!tracker.posting)
    }

    @Test func ourTagIsRecognised() throws {
        let tagged = try #require(CGEvent(keyboardEventSource: nil, virtualKey: 36, keyDown: true))
        tagged.setIntegerValueField(.eventSourceUserData, value: OpenPA.eventTag)
        let plain = try #require(CGEvent(keyboardEventSource: nil, virtualKey: 36, keyDown: true))
        #expect(InjectedInput.isOurs(tagged))
        #expect(!InjectedInput.isOurs(plain))
        #expect(!InjectedInput.isOurs(nil))
    }

    @Test func theOverlayDropsKeysAndClicksOpenPAPosted() throws {
        let key = try #require(CGEvent(keyboardEventSource: nil, virtualKey: 36, keyDown: true))
        let click = try #require(CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown,
                                         mouseCursorPosition: CGPoint(x: 10, y: 10), mouseButton: .left))
        for (type, event) in [(NSEvent.EventType.keyDown, key), (.leftMouseDown, click)] {
            #expect(!OverlayPanel.dropsInjected(type, event), "a user's \(type) goes through")
            event.setIntegerValueField(.eventSourceUserData, value: OpenPA.eventTag)
            #expect(OverlayPanel.dropsInjected(type, event), "Open PA's own \(type) is dropped")
        }
        for type in [NSEvent.EventType.keyUp, .leftMouseUp, .rightMouseDown, .otherMouseUp, .flagsChanged] {
            #expect(OverlayPanel.dropsInjected(type, key))
        }
    }

    // MARK: What the brain says about the action

    func request(_ c: String?, action: String? = "press \"Send\"") -> ConfirmRequest {
        var r = ConfirmRequest(confirmID: "k", cmdID: nil, summary: "Press Send", countdown: 10)
        r.action_class = c
        r.action = action
        r.target = "Send in Mail"
        r.content = "Hi Ana"
        return r
    }

    func asking(_ c: String?) -> (BuddyModel, Box, () -> [String?]) {
        let m = BuddyModel(), b = Box()
        var by: [String?] = []
        m.clock = { b.t }
        m.injectedReason = { b.injected }
        m.onConfirm = { id, ok, source in b.answers.append((id, ok)); by.append(source.wire) }
        m.requestConfirm(id: "k", summary: "Press Send", countdown: 10, ask: BuddyModel.ConfirmAsk(request(c)))
        return (m, b, { by })
    }

    @Test func aSpokenYesNeverApprovesWhatCantBeUndone() {
        for c in ["not_undoable", "something_new"] {
            let (m, b, _) = asking(c)
            b.t = 105
            #expect(m.hearConfirm("Yes!"))
            #expect(m.confirm != nil && b.answers.isEmpty && m.confirm?.note != nil)
            #expect(m.confirm?.isCard == true)
            m.hearConfirm("no")
            #expect(b.answers.count == 1 && b.answers[0] == ("k", false))
        }
        // An older brain says nothing about it: the pill, and no spoken yes.
        let (m, b) = model()
        b.t = 105
        m.hearConfirm("yes")
        #expect(b.answers.isEmpty && m.confirm?.isCard == false)
    }

    @Test func theAnswerSaysHowItWasGiven() {
        for (source, wire) in [(BuddyModel.ConfirmSource.click, "click"), (.key, "key"), (.accessibility, "key")] {
            let (m, b, by) = asking("not_undoable")
            rest(m, b, at: 100)
            b.t = 102
            m.answerConfirm(true, source: source)
            #expect(b.answers.count == 1 && b.answers[0].1 && by() == [wire])
        }
        let (m, b, by) = asking("undoable")
        b.t = 102
        m.hearConfirm("Yes, please.")
        #expect(b.answers.count == 1 && b.answers[0].1 && by() == ["voice"])
        // Nobody answered.
        let (late, l, none) = asking("not_undoable")
        l.t = 200
        late.answerConfirm(false)
        #expect(none() == [nil] && l.answers[0].1 == false)
    }

    @Test func onlyAPlainYesOrNoIsAnAnswer() {
        #expect(BuddyModel.spokenAnswer("Yes.") == true && BuddyModel.spokenAnswer("OK, ") == true)
        #expect(BuddyModel.spokenAnswer("Don’t do it") == false && BuddyModel.spokenAnswer("no, thanks") == false)
        for s in ["", "yes and then open Mail", "no way that worked", "yesterday", "say yes"] { #expect(BuddyModel.spokenAnswer(s) == nil, "\(s)") }
    }

    @Test func theCardNamesActionTargetAndText() throws {
        let a = try #require(BuddyModel.ConfirmAsk(request("not_undoable")))
        #expect(a.action == "press \"Send\"" && a.target == "Send in Mail" && a.content == "Hi Ana" && a.cantBeUndone && !a.acceptsVoice)
        let said = ConfirmCard.spoken(a, seconds: 10)
        for part in ["can't be undone", "press \"Send\"", "Send in Mail", "Hi Ana", "means no"] { #expect(said.contains(part)) }
        #expect(BuddyModel.ConfirmAsk(request("not_undoable", action: nil))?.action == "Press Send")
        #expect(ConfirmCard.scrolls(String(repeating: "a\n", count: 8)) && !ConfirmCard.scrolls("Hi"))
    }

    @Test func aTallCardStaysOnScreen() {
        let v = CGRect(x: 0, y: 25, width: 1440, height: 800), size = CGSize(width: 360, height: 300)
        for body in [CGPoint(x: 700, y: 300), CGPoint(x: 5, y: 820), CGPoint(x: 1439, y: 30), CGPoint(x: 700, y: 430)] {
            let c = PillPlacement.center(body: body, size: size, visible: v)
            #expect(v.contains(CGRect(x: c.x - 180, y: c.y - 150, width: 360, height: 300)))
        }
        // It hangs below the buddy, where the pill would start.
        let pill = PillPlacement.center(body: CGPoint(x: 700, y: 300), size: PillPlacement.defaultSize, visible: v)
        #expect(PillPlacement.center(body: CGPoint(x: 700, y: 300), size: size, visible: v).y - 150 == pill.y - 17)
    }

    @MainActor @Test func speakingInLiveLeavesTheQuestionOpen() throws {
        var cfg = SessionConfig()
        cfg.captureEnabled = false
        cfg.inputTap = false
        let overlay = OverlayController()
        let s = ClientSession(config: cfg, overlay: overlay)
        var sent: [Envelope] = []
        s.connection.sentTap = { sent.append($0) }
        var t = 100.0
        overlay.model.clock = { t }
        overlay.model.injectedReason = { nil }
        overlay.model.onConfirm = { [weak s] id, ok, source in
            s?.send(EventType.confirmReply, ConfirmReply(confirmID: id, approved: ok, by: source.wire))
        }
        func event(_ type: String, _ data: JSONValue) { s.handle(Envelope(type: type, ts: 0, data: data)) }
        event(EventType.confirmRequest, ["confirm_id": "k", "summary": "Type Hi", "countdown_s": 10, "action_class": "undoable", "action": "type \"Hi\""])
        event(EventType.liveActivity, ["who": "user", "active": true])
        #expect(overlay.model.confirm != nil && sent.isEmpty)
        t = 102
        event(EventType.liveTranscript, ["role": "user", "text": "ye", "final": false])
        event(EventType.liveTranscript, ["role": "agent", "text": "yes", "final": true])
        #expect(sent.isEmpty)
        event(EventType.liveTranscript, ["role": "user", "text": "Yes", "final": true])
        #expect(try #require(sent.last).payload(ConfirmReply.self) == ConfirmReply(confirmID: "k", approved: true, by: "voice"))
    }
}
