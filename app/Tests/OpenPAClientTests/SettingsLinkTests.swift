import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// The settings connection to a real brain from this checkout, in a home
/// folder of its own and with no network call: the list arrives, a yes that
/// names the receiver counts, and only the keys the app gave are there.
@Suite(.serialized) struct SettingsLinkTests {
    /// Waits for `test` while the main queue runs (callbacks arrive there).
    @MainActor static func until(_ seconds: Double = 20, _ test: () -> Bool) async -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while !test(), Date() < end { try? await Task.sleep(nanoseconds: 20_000_000) }
        return test()
    }

    @MainActor func start(_ b: BrainProcess, keys: [String: String]) async -> URL? {
        let url = "ws://127.0.0.1:\(BrainProcessTests().freePort())/v1/session"
        var out: BrainProcess.Outcome?
        b.ensure(brainURL: url, keys: { keys }) { out = $0 }
        guard await Self.until(30, { out != nil }), out == .started else { return nil }
        return URL(string: url)
    }

    @MainActor @Test(.enabled(if: BrainProcessTests.hasVenv)) func theListItsConsentAndTheKeysGoOverTheProvedConnection() async throws {
        let b = BrainProcessTests().repoBrain("settings")
        defer { b.stop() }
        let url = try #require(await start(b, keys: ["OPENROUTER_API_KEY": BrainProcessTests.syntheticKey]), "log: \(b.logTail())")
        let own = try #require(b.ownerConnection(for: url))
        let link = SettingsLink()
        var states: [ProvidersState] = [], errors: [String] = []
        link.onState = { states.append($0) }
        link.onError = { errors.append($0) }
        link.open(url: own.url, token: own.token)
        #expect(await Self.until { !states.isEmpty })
        let first = try #require(states.first)
        #expect(first.active, "the app's brain runs the user's list")
        let row = try #require(first.routes.first)
        #expect(row.id == "openrouter" && row.enabled && row.has_key && !row.accepted && !row.ready, "a key is not a yes")
        #expect(first.routes.first { $0.id == "openai" }?.has_key == false, "no other key is there")
        #expect(AIList.keyAccounts(first).isEmpty)

        // A yes for other words is refused; the exact receiver counts.
        link.send(EventType.providersConsent, ProvidersConsent(id: "openrouter", receiver: "Someone else", accept: true))
        #expect(await Self.until { !errors.isEmpty })
        link.send(EventType.providersConsent, ProvidersConsent(id: "openrouter", receiver: row.receiver, accept: true))
        #expect(await Self.until { states.last?.routes.first?.accepted == true })
        #expect(states.last?.routes.first?.ready == true && AIList.keyAccounts(states.last) == ["OPENROUTER_API_KEY"])

        // The migration of an earlier choice: on, first, and still not allowed.
        for change in AIList.migration(provider: "OpenAI", model: "own-model", pickedForUser: false, list: first) {
            link.send(EventType.providersSet, change)
        }
        #expect(await Self.until { states.last?.routes.first?.id == "openai" })
        let moved = try #require(states.last)
        #expect(moved.routes[0].enabled && moved.routes[0].model == "own-model" && !moved.routes[0].accepted)
        #expect(moved.routes[0].usd_per_day == nil && moved.routes.first { $0.id == "openrouter" }?.enabled == false)
        #expect(AIList.migration(provider: "OpenAI", model: "own-model", pickedForUser: false, list: moved).isEmpty, "done: nothing left to move")
        #expect(!b.logTail().contains(BrainProcessTests.syntheticKey))
        link.close()
        #expect(!link.isOpen)
    }

    @MainActor @Test(.enabled(if: BrainProcessTests.hasVenv)) func aBrainThatCannotProveItIsOursIsToldNothing() async throws {
        let b = BrainProcessTests().repoBrain("wrong-token")
        defer { b.stop() }
        let url = try #require(await start(b, keys: [:]))
        let own = try #require(b.ownerConnection(for: url))
        let link = SettingsLink()
        var closed = false, states = 0
        link.onState = { _ in states += 1 }
        link.onClosed = { closed = true }
        link.send(EventType.providersSet, ProvidersSet(id: "openai", enabled: true))
        link.open(url: own.url, token: BrainLaunch.newOwnerToken())
        #expect(await Self.until { closed })
        #expect(states == 0 && !link.ready)
    }
}
