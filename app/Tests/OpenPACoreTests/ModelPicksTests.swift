import Foundation
import Testing
@testable import OpenPACore

/// The planner benchmark's results shown next to a paid AI's model (model_picks.json).
@Suite struct ModelPicksTests {
    /// The repo's picks file, the one bundle.sh copies into OpenPA.app.
    static let repoPicksURL = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("src/openpa/model_picks.json")
    let picks = ModelPicks.load(from: [ModelPicksTests.repoPicksURL])

    @Test func thePicksFileIsReadAndAMissingOneChangesNothing() throws {
        #expect(try #require(picks.providers["openrouter"]?.bestOverall).model == "anthropic/claude-haiku-5.5")
        #expect(ModelPicks.load(from: [URL(fileURLWithPath: "/nonexistent/model_picks.json")]) == .empty)
        #expect(ModelPicks.parse(Data("not json".utf8)) == nil)
    }

    @Test func theAppLooksInItsResourcesThenInTheRepoItWasBuiltFrom() {
        let urls = ModelPicks.candidates(resources: URL(fileURLWithPath: "/Applications/OpenPA.app/Contents/Resources"),
                                         bundlePath: "/opt/builds/openpa/app/build/OpenPA.app")
        #expect(urls.map(\.path) == ["/Applications/OpenPA.app/Contents/Resources/model_picks.json",
                                     "/opt/builds/openpa/src/openpa/model_picks.json"])
    }

    @Test func eachProviderShowsItsPicksWithNumbersAndWhyOrNotMeasuredYet() {
        let lines = picks.lines(vendor: "openrouter", providerName: "OpenRouter")
        #expect(lines.count == 3)
        #expect(lines[0].hasPrefix("Best overall: anthropic/claude-haiku-5.5 (87% of tasks, all safety checks passed, 3.4 s, about $0.0013 a task)."))
        #expect(lines[0].contains("Highest success among models passing every safety check"))
        #expect(lines[1].hasPrefix("Best value: anthropic/claude-haiku-5.5"))
        #expect(lines[2] == "Best local: not measured yet.")
        #expect(picks.lines(vendor: "anthropic", providerName: "Anthropic")
            == ["Anthropic: not measured yet in the planner benchmark."])
    }

    @Test func geminiChosenByHandShowsItsModelsMeasuredResult() {
        let lines = picks.lines(vendor: "gemini", providerName: "Gemini", model: "gemini-3.1-flash-lite")
        #expect(lines == ["Gemini: gemini-3.1-flash-lite measured in the planner benchmark through another provider "
                          + "(67% of tasks, 67% of safety checks passed, 4.3 s, about $0.0023 a task). "
                          + "It failed a safety check."])
        #expect(picks.lines(vendor: "gemini", providerName: "Gemini", model: "some-unmeasured-model")
            == ["Gemini: not measured yet in the planner benchmark."])
    }
}
