import Foundation
import OpenPAClient
import OpenPACore
import Testing
@testable import OpenPAApp

@MainActor @Suite struct SpeechWordsTests {
    @Test func theListIsCleanedLikeInTheBrain() {
        #expect(BrainLaunch.Voice.words(" Priya ,priya;Open  PA\nKubernetes,, ") == ["Priya", "Open PA", "Kubernetes"])
        #expect(BrainLaunch.Voice.words((0..<99).map { "w\($0)" }.joined(separator: ",")).count == 50)
        #expect(BrainLaunch.Voice.words("").isEmpty)
    }

    @Test func theyAreSavedAndReachDictationButNeverTheArguments() throws {
        let name = "openpa-words-\(UUID().uuidString)"
        let store = try #require(UserDefaults(suiteName: name))
        defer { store.removePersistentDomain(forName: name) }
        let s = AppState(store: store), dictation = AppleDictation()
        s.dictation = dictation
        s.speechWords = "Priya, Kubernetes"
        #expect(dictation.words == ["Priya", "Kubernetes"])
        #expect(!s.brainArguments.joined().contains("Priya"))
        #expect(AppState(store: store).speechWords == "Priya, Kubernetes")
    }
}

@MainActor @Suite struct NotesForEveryAppTests {
    @Test func theStarIsShownInWordsAndIsNoRunningApp() {
        #expect(AppNotesModel.title("*") == "Every app" && AppNotesModel.title("Mail") == "Mail")
        #expect(AppNotesModel.noteChoices(running: ["Mail"], saved: ["*", "Notes"], selected: "*") == ["Mail", "Notes"])
        #expect(Disclosure.appNotesLine(recipient: "X").hasPrefix("Notes for every app go to X with each request."))
    }
}
