import CoreGraphics
import Testing
@testable import OpenPAClient

/// OPA-mac-12: nothing follows the user's cursor unless they ask for it.
@MainActor struct BuddyRestTests {
    @Test func withoutFollowingNothingShowsWhileIdle() {
        let m = BuddyModel()
        m.followPointer = false
        #expect(!m.bodyShown)
        for s in [BuddyState.listening, .thinking, .working, .waiting, .error, .done] {
            m.set(state: s)
            #expect(m.bodyShown, "\(s)")
        }
        m.set(state: .idle, text: "")
        #expect(!m.bodyShown)
        m.say("Two files moved.")
        #expect(m.bodyShown)
        m.bubble = nil
        m.set(state: .paused)
        #expect(m.bodyShown)  // and for a moment after it, so Stop does not jump away
        m.followPointer = true
        #expect(m.bodyShown)
    }

    @Test func itComesBackBesideThePointer() {
        let m = BuddyModel()
        // Take it far away, then stop following.
        var t = BuddyModel.now
        for _ in 0..<200 {
            t += 1.0 / 60
            m.advance(pointer: CGPoint(x: -9000, y: -9000), now: t)
        }
        #expect(m.pose.tip.x < -8000)
        m.followPointer = false
        m.set(state: .thinking)
        #expect(m.pose.tip.x > -8000)
        // Once at work it stays where it acts.
        let there = m.pose.tip
        m.advance(pointer: CGPoint(x: -9000, y: -9000), now: t + 0.02)
        m.set(state: .working)
        #expect(m.pose.tip == there)
    }
}
