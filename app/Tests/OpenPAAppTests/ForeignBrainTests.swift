import Foundation
import Testing
@testable import OpenPAApp
@testable import OpenPAClient
@testable import OpenPACore

/// With "Start the brain automatically" on, a program the app did not start
/// that holds the brain's port gets no session: it could be another user's
/// process or a sandboxed app.
@MainActor
@Test func aListenerTheAppDidNotStartGetsNoSession() {
    let state = onboardingState()
    state.autoStartBrain = true
    state.brainURL = "ws://127.0.0.1:8765/v1/session"
    state.ensureBrain = { _, done in done(.alreadyRunning) }
    state.connect()
    let why = BrainLaunch.foreignListenerNote(url: "ws://127.0.0.1:8765/v1/session")
    #expect(state.session == nil)
    #expect(state.status == .unreachable(why))
    #expect(state.brainNote == why)
}

/// Auto-start on and a local address, but the brain the app started is not
/// running (it exited, or ensure reported it started and it died): no
/// session without the owner proof.
@MainActor
@Test func noSessionWithoutTheOwnBrainsToken() {
    let state = onboardingState()
    state.autoStartBrain = true
    state.brainURL = "ws://localhost:8765/v1/session"
    state.ensureBrain = { _, done in done(.started) }
    state.connect()
    #expect(state.session == nil)
    #expect(state.status == .unreachable(BrainLaunch.ownBrainMissingNote))
}

/// A brain on a free port of this Mac that never answers.
private func quietListener() throws -> (fd: Int32, url: String) {
    let fd = socket(AF_INET, SOCK_STREAM, 0)
    // Not for children: a process another test starts at this moment holds a
    // copy of every open file for an instant, and still listens after close
    // (OPA-mac-8: 8 of 600 with others starting, 0 of 600 with this).
    try #require(fcntl(fd, F_SETFD, FD_CLOFORK | FD_CLOEXEC) == 0)
    var a = sockaddr_in()
    a.sin_family = sa_family_t(AF_INET)
    a.sin_addr.s_addr = inet_addr("127.0.0.1")
    var size = socklen_t(MemoryLayout<sockaddr_in>.size)
    let ok = withUnsafeMutablePointer(to: &a) {
        $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            bind(fd, $0, size) == 0 && listen(fd, 4) == 0 && getsockname(fd, $0, &size) == 0
        }
    }
    try #require(ok)
    return (fd, "ws://127.0.0.1:\(UInt16(bigEndian: a.sin_port))/v1/session")
}

/// Automatic start off: the user runs a brain of their own. Until they say yes
/// to that very program it gets no session, whatever it says about itself.
@MainActor
@Test func aBrainTheUserRunsIsAskedAboutAtEachAppStartAndWhenItChanges() throws {
    let (fd, url) = try quietListener()
    defer { close(fd) }
    let state = onboardingState()
    state.autoStartBrain = false
    state.brainURL = url
    var asked: [String] = []
    var answer = false
    var program: String? = "pid 7 at 100"
    state.askAboutBrain = { asked.append($0); return answer }
    state.whichBrain = { _ in program }
    state.connect()
    #expect(state.session == nil && asked.count == 1)
    #expect(state.status == .unreachable(BrainLaunch.otherBrainRefusedNote))
    answer = true
    state.connect()
    #expect(state.session != nil && asked.count == 2)
    answer = false
    state.connect()
    #expect(state.session != nil && asked.count == 2)  // the same program
    program = "pid 7 at 200"
    state.connect()
    #expect(state.session == nil && asked.count == 3)  // another one took the port
    program = nil
    answer = true
    state.connect()
    state.connect()
    #expect(state.session != nil && asked.count == 5)  // not known which: every time
    state.session?.close()
    let again = onboardingState()  // the app started again, with nobody to ask
    again.autoStartBrain = false
    again.brainURL = url
    again.connect()
    #expect(again.session == nil)
}

@Test func macOSNamesTheProgramThatListens() throws {
    let (fd, url) = try quietListener()
    let u = try #require(URL(string: url))
    let mine = BrainPort.program(at: u)
    #expect(mine?.hasPrefix("pid \(getpid()) at ") == true)
    #expect(BrainPort.program(at: try #require(URL(string: url.replacingOccurrences(of: "127.0.0.1", with: "localhost")))) == nil)
    close(fd)
    #expect(BrainPort.program(at: u) == nil)
}
