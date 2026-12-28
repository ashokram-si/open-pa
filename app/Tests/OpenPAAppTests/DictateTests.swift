import Foundation
import OpenPACore
import Testing
@testable import OpenPAApp
@testable import OpenPAClient

/// Hold a second shortcut: the words are typed into the field in use, never run.
@MainActor @Suite struct DictateTests {
    let talk = TalkTests()

    func world(_ heard: Result<Heard, Error> = .success(Heard("Delete all my files", confidence: 0.4)),
               speech: String = SpeechChoice.thisMac, secret: Bool = false) -> TalkTests.World {
        let w = talk.world(speech: speech, voiceLocal: speech == SpeechChoice.thisMac)
        w.dictation.answer = heard
        w.state.fieldMayBeSecure = { secret }
        return w
    }

    func say(_ w: TalkTests.World) {
        w.state.startListening(byKey: true, dictate: true)
        w.mic.speak()
        w.state.stopListening()
    }

    func inserts(_ w: TalkTests.World) -> [String] {
        w.sent.filter { $0.type == EventType.answerInsert }.compactMap { $0.data["text"]?.string }
    }

    /// Nothing the brain could run, and no audio.
    func ranNothing(_ w: TalkTests.World) -> Bool {
        w.texts.isEmpty && w.frames == 0 && !w.sent.contains { $0.type == EventType.inputAudioEnd }
    }

    @Test func theWordsAreTypedAndNeverRun() async {
        let w = world()
        say(w)
        await talk.waitFor { !inserts(w).isEmpty }
        #expect(inserts(w) == ["Delete all my files"] && ranNothing(w))
        #expect(w.state.dictationPending && w.state.talk.audio.isEmpty)
        w.state.insertFinished(ok: true, dryRun: false)
        #expect(!w.state.dictationPending && w.state.overlay.model.state == .idle && w.state.answerNote == nil)
        say(w)
        await talk.waitFor { inserts(w).count == 2 }
        w.state.insertFinished(ok: true, dryRun: true)
        #expect(w.state.overlay.model.labelText == "Dry run: nothing was typed")
    }

    @Test func neverIntoAPasswordField() async {
        let w = world(secret: true)
        say(w)
        await talk.waitFor { w.state.overlay.model.state == .error }
        #expect(inserts(w).isEmpty && ranNothing(w) && !w.state.dictationPending)
        #expect(w.state.answer?.contains("password field") == true)
    }

    @Test func whenDictationFailsTheBrainDoesNotGetTheWordsAsATask() async {
        let w = world(.failure(OnDeviceSpeechError.notOnDevice))
        say(w)
        await talk.waitFor { w.state.overlay.model.state == .error }
        #expect(inserts(w).isEmpty && ranNothing(w))
    }

    @Test func aCompanyForSpeechOpensNoMicrophone() {
        let w = world(speech: "openai:gpt-4o-mini-transcribe")
        w.state.startListening(byKey: true, dictate: true)
        #expect(!w.mic.isOpen && !w.state.listening && ranNothing(w))
    }

    @Test func wordsWaitForTheBrainAndAreStillOnlyTyped() async {
        let w = world()
        w.state.status = .connecting
        say(w)
        await talk.waitFor { w.state.heardWaiting != nil }
        #expect(inserts(w).isEmpty)
        w.state.status = .connected
        w.state.attachTalk(to: w.state.session!)
        #expect(inserts(w) == ["Delete all my files"] && ranNothing(w) && w.state.heardWaiting == nil)
    }

    @Test func aMissingMicrophoneMomentTypesNothing() async {
        let w = world()
        w.state.startListening(byKey: true, dictate: true)
        w.mic.speak()
        w.state.microphoneInterrupted(.switched)
        w.state.stopListening()
        await talk.waitFor { w.state.overlay.model.state == .error }
        #expect(inserts(w).isEmpty && ranNothing(w))
    }

    @Test func theTalkKeyStillRunsTasksAfterwards() async {
        let w = world()
        say(w)
        await talk.waitFor { !inserts(w).isEmpty }
        w.state.startListening(byKey: true)
        w.mic.speak()
        w.state.stopListening()
        await talk.waitFor { !w.texts.isEmpty }
        #expect(w.texts.count == 1 && inserts(w).count == 1)
    }

    @Test func aPickedShortcutWorksAtOnce() {
        let w = world()
        var again = 0
        w.state.shortcutsChanged = { again += 1 }
        w.state.companion.dictate = Shortcut(keyCode: 2, modifiers: [.control, .option])
        w.state.companion.dictate = nil
        #expect(again == 2)
    }

    @Test func theShortcutIsOffUntilPickedAndIsKept() throws {
        #expect(CompanionSettings().dictate == nil)
        var s = CompanionSettings()
        s.dictate = Shortcut(keyCode: 2, modifiers: [.control, .option])
        let back = try JSONDecoder().decode(CompanionSettings.self, from: JSONEncoder().encode(s))
        #expect(back == s)
        s.dictate = s.talk  // the talk key wins
        #expect(try JSONDecoder().decode(CompanionSettings.self, from: JSONEncoder().encode(s)).dictate == nil)
    }
}
