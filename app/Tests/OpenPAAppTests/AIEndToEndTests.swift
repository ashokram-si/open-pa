import Foundation
import Testing
@testable import OpenPAApp
@testable import OpenPAClient
@testable import OpenPACore

/// A saved key, through the app's own launch code, to a real brain from this
/// checkout and a stand-in AI server on this Mac. The Keychain is a dictionary,
/// the brain has a home of its own, the session captures nothing, and every
/// task is a dry run.
@MainActor @Suite(.serialized) struct AIEndToEndTests {
    /// Another checkout's brain can be tried with OPENPA_TEST_BRAIN.
    nonisolated static let root = ProcessInfo.processInfo.environment["OPENPA_TEST_BRAIN"]
        ?? URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().path
    nonisolated static let python = root + "/.venv/bin/python"
    nonisolated static var hasVenv: Bool { FileManager.default.isExecutableFile(atPath: python) }
    nonisolated static var hasDemo: Bool { hasVenv && FileManager.default.fileExists(atPath: root + "/src/openpa/server/undoing.py") }
    static let account = "OPENROUTER_API_KEY"
    let key = "sk-or-v1-synthetic-\(UUID().uuidString)"

    /// tests/fake_ai.py as a program: its address, then what it was asked.
    final class FakeAI {
        let process = Process(), input = Pipe(), output = Pipe()
        let url: String

        init() throws {
            process.executableURL = URL(fileURLWithPath: AIEndToEndTests.python)
            process.arguments = ["-c", """
                import json, sys
                sys.path.insert(0, sys.argv[1] + "/tests")
                from fake_ai import fake_ai
                with fake_ai() as f:
                    f.default = 'say "The fake AI answered."\\ndone "ok"\\n'
                    print(f.url, flush=True)
                    for _ in sys.stdin:
                        print(json.dumps([[p, h, b] for p, h, b in f.posts]), flush=True)
                """, AIEndToEndTests.root]
            process.standardInput = input
            process.standardOutput = output
            try process.run()
            url = Self.line(output)
        }

        static func line(_ p: Pipe) -> String {
            var d = Data()
            while let b = try? p.fileHandleForReading.read(upToCount: 1), !b.isEmpty, b[b.startIndex] != 10 { d.append(b) }
            return String(decoding: d, as: UTF8.self)
        }

        /// Each request: its path, headers and body.
        func asked() throws -> [(path: String, headers: [String: String], body: [String: Any])] {
            try input.fileHandleForWriting.write(contentsOf: Data("\n".utf8))
            let all = try JSONSerialization.jsonObject(with: Data(Self.line(output).utf8)) as? [[Any]] ?? []
            return all.compactMap { r in
                guard r.count == 3, let p = r[0] as? String, let h = r[1] as? [String: String], let b = r[2] as? [String: Any] else { return nil }
                return (p, h, b)
            }
        }

        func stop() {
            try? input.fileHandleForWriting.close()
            process.waitUntilExit()
        }
    }

    func until(_ seconds: Double = 30, _ test: () -> Bool) async -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while !test(), Date() < end { try? await Task.sleep(nanoseconds: 20_000_000) }
        return test()
    }

    func freePort() -> Int {
        let fd = socket(AF_INET, SOCK_STREAM, 0)
        defer { close(fd) }
        var a = sockaddr_in()
        a.sin_family = sa_family_t(AF_INET)
        a.sin_addr.s_addr = inet_addr("127.0.0.1")
        var n = socklen_t(MemoryLayout<sockaddr_in>.size)
        return withUnsafeMutablePointer(to: &a) { p in
            p.withMemoryRebound(to: sockaddr.self, capacity: 1) { s in
                _ = bind(fd, s, n)
                _ = getsockname(fd, s, &n)
            }
            return Int(UInt16(bigEndian: p.pointee.sin_port))
        }
    }

    /// An app on its first run, with a real brain and a pretend Keychain.
    func app(_ ai: String? = nil, _ keychain: @escaping () -> [String: String] = { [:] }) throws -> (AppState, URL) {
        let s = onboardingState(suite: "io.github.ashokram-si.openpa.end-to-end")  // its own: other tests run beside this one
        let home = FileManager.default.temporaryDirectory.appendingPathComponent("oe-\(UUID().uuidString.prefix(8))")
        try FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
        s.brain.install = BrainLaunch.Install(python: Self.python, root: Self.root)
        s.brain.logURL = home.appendingPathComponent("brain.log")
        var env = ProcessInfo.processInfo.environment.filter { !$0.key.hasSuffix("_API_KEY") }
        env["HOME"] = home.path
        // This checkout's brain: a worktree's .venv can point at another one, and
        // then a new message was only tried against the old brain (OPA-mac-17).
        env["PYTHONPATH"] = Self.root + "/src"
        if let ai { env["OPENPA_OPENROUTER_BASE_URL"] = ai + "/api/v1" }
        s.brain.baseEnvironment = env
        s.autoStartBrain = true
        s.brainURL = "ws://127.0.0.1:\(freePort())/v1/session"
        s.consent = Disclosure.Consent()
        s.brainKeys = { accounts in keychain().filter { accounts.contains($0.key) } }
        s.keyIsSaved = { keychain()[$0] != nil }
        s.savedKeyAccounts = { Array(keychain().keys) }
        // Messages really leave here.
        s.ai.transport = { [unowned s] env in
            if !s.ai.link.isOpen { s.ai.needsLink() }
            s.ai.link.send(env)
        }
        return (s, home)
    }

    @Test(.enabled(if: AIEndToEndTests.hasVenv)) func aSavedKeyReachesTheAIOnlyAfterTheYes() async throws {
        let fake = try FakeAI()
        defer { fake.stop() }
        var saved: [String: String] = [:]
        let (s, home) = try app(fake.url) { saved }
        defer { s.ai.link.close(); s.session?.close(); s.brain.stop(); try? FileManager.default.removeItem(at: home) }

        // The AI page: our brain starts, with no key.
        s.openAISettings()
        #expect(await until { s.ai.route("openrouter")?.receiver.contains("127.0.0.1") == true }, "log: \(s.brain.logTail())")
        #expect(s.ai.route("openrouter")?.has_key == false && s.ai.route("openrouter")?.accepted == false)
        saved[Self.account] = key
        s.keySaved(account: Self.account)
        #expect(s.keysGiven.isEmpty, "a saved key is not a yes")

        // The yes, with the exact words shown: the app restarts its brain with the key.
        let receiver = try #require(s.ai.route("openrouter")?.receiver)
        s.ai.allow("openrouter", receiver: receiver)
        #expect(await until { s.ai.route("openrouter")?.ready == true && s.keysGiven == [Self.account] && s.ai.link.isOpen },
                "route \(String(describing: s.ai.route("openrouter"))), problem \(s.ai.problem ?? "none"), log: \(s.brain.logTail())")
        #expect(try fake.asked().isEmpty, "nothing was sent before a task")

        // A task. Blank frames, a dry run, no screen and no input.
        s.quietSessions = true
        s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: false)))
        s.onboarded = true
        s.forcedMode = .dryRun
        s.readPermissions = { InputReadiness.Permissions(screenRecording: true, accessibility: true, microphone: .allowed) }
        s.ask("Say hello")
        #expect(await until { s.tasks.contains { $0.state == "done" } }, "log: \(s.brain.logTail())")
        let asked = try fake.asked()
        let first = try #require(asked.first)
        #expect(first.path == "/api/v1/chat/completions")
        #expect(first.headers.first { $0.key.lowercased() == "authorization" }?.value == "Bearer \(key)")
        #expect((first.body["model"] as? String)?.hasSuffix(":free") == true)
        #expect((first.body["provider"] as? [String: Any])?["data_collection"] as? String == "allow", "the yes named the training")
        #expect(receiver.contains("train their AI on it"))

        // The key is in no file and no list the app or the brain wrote.
        let files = FileManager.default.enumerator(at: home, includingPropertiesForKeys: nil)?.allObjects as? [URL] ?? []
        #expect(files.contains { $0.lastPathComponent == "brain.log" })
        for f in files { if let d = try? Data(contentsOf: f) { #expect(d.range(of: Data(key.utf8)) == nil, "\(f.lastPathComponent)") } }
        #expect(!String(describing: s.ai.list).contains(key))
    }

    /// Hosted speech with the real brain: picked by name, then allowed, and
    /// only then its key; picking this Mac again takes the key away.
    @Test(.enabled(if: AIEndToEndTests.hasVenv)) func aVoiceKeyReachesTheBrainOnlyWhenPickedAndAllowed() async throws {
        let saved = ["GEMINI_API_KEY": key]
        let (s, home) = try app(nil) { saved }
        defer { s.ai.link.close(); s.brain.stop(); try? FileManager.default.removeItem(at: home) }
        s.openAISettings()
        #expect(await until { s.ai.link.isOpen && s.ai.route("openrouter")?.has_key == false })
        #expect(s.speechService == nil && s.keysGiven.isEmpty)
        s.speechModel = "gemini:gemini-3.5-flash-lite"
        #expect(await until { s.speechService?.in_use == true && s.ai.link.isOpen }, "log: \(s.brain.logTail())")
        #expect(s.keysGiven.isEmpty, "picked is not allowed")
        let service = try #require(s.speechService)
        s.ai.allow(service.id, receiver: service.receiver)
        #expect(await until { s.keysGiven == ["GEMINI_API_KEY"] && s.speechService?.accepted == true && s.ai.link.isOpen },
                "log: \(s.brain.logTail())")
        s.speechModel = SpeechChoice.thisMac
        #expect(await until { s.keysGiven.isEmpty && s.brain.running && s.ai.link.isOpen })
        #expect(s.speechService == nil && !s.brain.logTail().contains(key))
    }

    /// The first page against the real brain: from the button to the last
    /// sentence, with no key, no consent and no permission.
    @Test(.enabled(if: AIEndToEndTests.hasDemo)) func theSampleFolderDemoWorksOnAFirstRun() async throws {
        var reads = 0
        let (s, home) = try app(nil) { reads += 1; return [:] }
        defer { s.ai.link.close(); s.session?.close(); s.brain.stop(); try? FileManager.default.removeItem(at: home) }
        s.readPermissions = { InputReadiness.Permissions(screenRecording: false, accessibility: false, microphone: .denied, inputMonitoring: false) }
        let start = Date()
        s.runFirstLook()
        #expect(await until(60) { s.firstLookState != .running })
        let took = Date().timeIntervalSince(start)
        print("first success after \(String(format: "%.1f", took)) s: \(s.firstLookLines)")
        guard case .done(let undone, _) = s.firstLookState else { Issue.record("\(s.firstLookState), log: \(s.brain.logTail())"); return }
        #expect(undone > 0 && took < 60)
        let receipt = try #require(s.receipts.receipt)
        // Both sentences, the result and the receipt count the same things.
        #expect(receipt.lines.count == undone && s.firstLookLines.filter { $0.contains("\(undone) changes") }.count == 2)
        #expect(ReceiptModel.isStamped(receipt) && ReceiptModel.ai(receipt) == "No AI used")
        #expect(s.needsDisclosure == false && s.session == nil)
        #expect(await until { s.ai.link.isOpen && s.ai.list != nil }, "the AI page is ready next")
    }
}
