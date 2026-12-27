import Testing
@testable import OpenPACore

/// What a reply sounds like: short, and never a password, a key or a long code.
@Suite struct SpokenTextTests {
    @Test(arguments: [
        ("I opened Safari.", "I opened Safari."),
        ("Your password is hunter2.", "Your password is on screen."),
        ("The Wi-Fi password: Tr0ub4dor&3", "The Wi-Fi password is on screen."),
        ("The PIN is 4821.", "The PIN is on screen."),
        ("The PIN is 48 21.", "The PIN is on screen."),
        ("Your verification code is 493 021.", "Your verification code is on screen."),
        ("Card 4111 1111 1111 1111 is saved.", "Card a long number is saved."),
        ("Call +1 (415) 555-0132 now.", "Call a long number now."),
        ("The key sk-test-abcdefgh12345678 works.", "The key a private key works."),
        ("The commit is 9f8e7d6c5b4a.", "The commit is a code."),
        ("It is at https://example.com/a?token=abc.", "It is at a link"),
    ])
    func privateThingsAreNeverSaid(_ reply: String, _ said: String) {
        let out = SpokenText.make(reply) ?? ""
        #expect(out.hasPrefix(said), "\(out)")
    }

    /// Whatever the sentence looks like, the value itself is gone.
    @Test func noSecretSurvivesAnyPhrasing() {
        let secrets = ["hunter2x9", "Tr0ub4dor", "493021", "4111 1111 1111 1111", "4111-1111-1111-1111", "ghp_16C7e42F292c6912E7",
                       "sk-proj-aB3dE5fG7hJ9kL", "AKIAIOSFODNN7EXAMPLE", "X7K9-P2M4-Q8R1", "0049 170 1234567", "9f8e7d6c5b4a3210",
                       "dGhpcyBpcyBhIHNlY3JldCBLZXk"]
        let shapes = ["The password is %.", "Password: %", "I saved % for you.", "Your code is % and it works.", "Use %, then press Return.",
                      "api key=%", "Here it is: `%`", "- token: %\n- done"]
        for s in secrets {
            for shape in shapes {
                let out = SpokenText.make(shape.replacingOccurrences(of: "%", with: s)) ?? ""
                #expect(!out.contains(s), "\(shape) said \(s): \(out)")
                for part in s.split(whereSeparator: { " -".contains($0) }) where part.count >= 4 {
                    #expect(!out.contains(part), "\(shape) said part of \(s): \(out)")
                }
            }
        }
    }

    @Test(arguments: [
        "The password is wrong.", "Your code is ready.", "It is due on 2026-12-27.", "The total is 1,234,567 dollars.",
        "It costs 1299.99.", "The meeting is at 10:30.", "I moved 25 files.", "Windows11 is running.", "I found the iPhone17Pro page.", "The report is from 2024-2025.",
    ])
    func ordinaryNumbersAndSentencesAreKept(_ reply: String) {
        #expect(SpokenText.make(reply) == reply)
    }

    @Test func aLongReplyIsCutAtASentenceAndSaysSo() {
        let long = String(repeating: "I moved the file to the folder. ", count: 20)
        let out = SpokenText.make(long)!
        #expect(out.count <= SpokenText.limit + SpokenText.more.count + 1)
        #expect(out.hasSuffix("folder. " + SpokenText.more))
        let oneSentence = String(repeating: "word ", count: 100)
        #expect(SpokenText.make(oneSentence)!.hasSuffix("word. " + SpokenText.more))
    }

    @Test func markdownIsReadAsWords() {
        #expect(SpokenText.make("# Done\n- **Safari** is open\n- see [the page](https://a.b/c)") == "Done. Safari is open. see the page.")
        #expect(SpokenText.make("Saved to /Users/" + "me/Documents/Work/report.txt") == "Saved to report.txt.")
        #expect(SpokenText.make("```\nlet x = 1\n```") == nil)
        #expect(SpokenText.make("  \n ") == nil)
    }

    @Test func otherLanguagesAreLeftAlone() {
        #expect(SpokenText.make("ファイルを開きました。") == "ファイルを開きました。")
        #expect(SpokenText.make("J'ai ouvert le dossier.") == "J'ai ouvert le dossier.")
    }
}

@Suite struct SpeechChoiceTests {
    @Test func theDefaultIsThisMacAndNothingUnknownBecomesACompany() {
        #expect(SpeechChoice.saved(nil) == SpeechChoice.thisMac)
        #expect(SpeechChoice.saved("") == SpeechChoice.thisMac)  // meant a hosted service nobody picked by name
        #expect(SpeechChoice.saved("cloud") == SpeechChoice.thisMac)
        #expect(SpeechChoice.saved("whisper:small") == "whisper:small")
        #expect(SpeechChoice.staysHere("") && SpeechChoice.staysHere("parakeet:v3") && SpeechChoice.staysHere("anything"))
    }

    @Test func aCompanyIsAlwaysNamed() {
        for h in HostedSpeech.all {
            #expect(!SpeechChoice.staysHere(h.id) && SpeechChoice.saved(h.id) == h.id)
            #expect(SpeechChoice.note(h.id).contains("sent to \(h.company)"))
            #expect(Disclosure.company(vendor: String(h.id.split(separator: ":")[0])) == h.company)
        }
        #expect(SpeechChoice.note("").contains("nothing sent"))
    }
}
