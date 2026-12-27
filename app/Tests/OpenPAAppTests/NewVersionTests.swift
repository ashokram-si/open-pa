import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp

/// OPA-oth-9: nothing is asked before the user's yes, and only a link comes out.
@MainActor
@Test func aNewVersionIsLookedForOnlyAfterAYes() throws {
    let suite = "io.github.ashokram-si.openpa.new-version-tests"
    let store = try #require(UserDefaults(suiteName: suite))
    store.removePersistentDomain(forName: suite)
    defer { store.removePersistentDomain(forName: suite) }
    let state = AppState(store: store)
    var asked = 0
    let found = NewVersion.parse(Data(#"{"status":"available","version":"0.4.0"}"#.utf8), current: "0.3.1")
    let watch = NewVersionWatch(state: state) { asked += 1; $0(found) }
    state.tellNewVersionChanged = { watch.look() }

    #expect(!state.tellNewVersion)
    watch.look()
    #expect(asked == 0 && state.newVersion == nil)

    state.tellNewVersion = true
    #expect(asked == 1 && state.newVersion?.version == "0.4.0")
    #expect(AppState(store: store).tellNewVersion)

    state.newVersionLater()
    watch.look()
    #expect(state.newVersion == nil)  // put away: not shown again for this version

    state.tellNewVersion = false
    #expect(asked == 2)
}

@Test func aNewVersionIsOnlyANumberAndOurOwnPage() {
    func parse(_ s: String) -> NewVersion? { NewVersion.parse(Data(s.utf8), current: "0.3.1") }
    let found = parse(#"{"status":"available","version":"0.10.0","url":"https://evil.example/x"}"#)
    #expect(found?.page.absoluteString == "https://github.com/ashokram-si/open-pa/releases/tag/v0.10.0")
    for v in ["0.3.1", "0.3.0", "1.0", "1.0.0-beta", "../x", ""] {
        #expect(parse(#"{"status":"available","version":"\#(v)"}"#) == nil)
    }
    #expect(parse(#"{"status":"up_to_date","version":"9.0.0"}"#) == nil && parse("no answer") == nil)
    #expect(NewVersion.arguments(current: "0.3.1") == ["-m", "openpa.cli", "update", "notice", "--json", "--current", "0.3.1"])
}
