import Foundation
import ServiceManagement
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// freefall 3261: after Live ended, the last words heard stayed on screen, and
/// words that came late were shown.
@MainActor
@Test func theWordsHeardGoWhenLiveEnds() throws {
    let overlay = OverlayController()
    let s = ClientSession(config: SessionConfig(), overlay: overlay)
    func heard(_ text: String, _ role: String = "user") {
        s.handle(try! JSONDecoder().decode(Envelope.self, from: JSONSerialization.data(withJSONObject: [
            "v": 1, "type": EventType.liveTranscript, "id": "e", "session": "s", "ts": 0, "data": ["role": role, "text": text],
        ] as [String: Any])))
    }
    s.startLive()
    heard("Read the schedule")
    #expect(overlay.model.bubble?.text == "Read the schedule")
    s.stopLive()
    #expect(overlay.model.bubble == nil)
    heard("late")
    #expect(overlay.model.bubble == nil)
    s.startLive()
    heard("Here it is", "agent")
    s.stopLive()
    #expect(overlay.model.bubble?.text == "Here it is")  // an answer stays
}

/// freefall 3137 (adapted from Freefall PR 3143): macOS says notFound also for
/// an app that was never registered.
@Test func anAppThatWasNeverALoginItemIsOffNotUnavailable() {
    #expect(MainAppLoginItem.state(for: .notFound, inAppBundle: true) == .off)
    #expect(MainAppLoginItem.state(for: .notFound, inAppBundle: false) == .unavailable)
    #expect(MainAppLoginItem.state(for: .enabled, inAppBundle: true) == .on)
}
