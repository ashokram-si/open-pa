import AppKit
import OpenPAClient
import OpenPACore
import SwiftUI

/// `OpenPAApp --render-onboarding DIR`: every onboarding screen to PNG with
/// SwiftUI's ImageRenderer, light and dark, at 2x. Needs no visible screen,
/// no window server capture, no brain, no microphone. A throwaway Keychain
/// service is used so no real key is read, and settings live in a throwaway suite.
@MainActor
enum OnboardingRender {
    struct Shot {
        let name: String
        let step: OnboardingStep
        var guide: GuidePhase = .idle
        /// Accessibility, Screen Recording, Microphone; nil = this Mac's real state.
        var grants: [Bool]? = [true, false, false]
        /// The speech installer as shown (no brain is asked).
        var speech: SpeechInstall = OnboardingRender.speech()
        /// The agent page's open card.
        var open: String?
        var setup: (AppState) -> Void = { _ in }
    }

    /// `--shot onboarding-<name>`; the old seven-page names still work.
    nonisolated static func step(named n: String) -> OnboardingStep {
        switch n {
        case "", "demo": return .demo
        case "share": return .share
        case "permissions": return .permissions
        case "voice": return .voice
        case "modes", "try", "practice": return .practice
        default: return .agent  // "agent", "model"
        }
    }

    /// A fake installer state: `ready` installed, `downloading` at `progress`.
    nonisolated static func speech(ready: [String] = [], downloading: String? = nil, progress: Double = 0) -> SpeechInstall {
        var s = SpeechInstall()
        for m in LocalSpeechModel.all { s.status(line: "\(m.id) \(ready.contains(m.id) ? "ready" : "missing")") }
        if let downloading, s.begin(downloading) { s.install(line: "progress \(progress)") }
        return s
    }

    /// Ollama found, with one model and a bigger one suggested.
    nonisolated static let ollama = ProvidersChecked(
        id: "ollama", status: "ok", message: "Ollama is running. This computer has 16 GB of memory.", memory_gb: 16,
        models: [OllamaModel(name: "llama3.2:3b", size_gb: 2.0, vision: false, fits: true)],
        suggested: OllamaSuggestion(name: "qwen3-vl:4b-instruct", size_gb: 3.3, installed: false))

    /// The receipt of the sample folder, as the brain writes it.
    nonisolated static func sampleReceipt(_ task: String) -> Receipt {
        let folders = ["Pictures", "Documents", "Spreadsheets", "Music", "Videos", "Archives", "Other"].map { "Created the folder \($0)" }
        let files = (1...12).map { "Moved Sample \($0).txt to Documents" }
        return Receipt(task: task, request: "Tidy a sample folder", outcome: "finished", provider: "none, fixed rules", local: true, sent: [:], started: 0,
                       lines: (folders + files).map { ReceiptLine(text: $0, state: "undone", canUndo: false) })
    }

    static func demoRunning(_ s: AppState) {
        s.firstLookState = .running
        s.firstLookLines = ["Here is a sample folder with 12 mixed files.", "Made 7 folders and moved 12 files, 19 changes in all. Now I undo everything."]
    }

    static func demoDone(_ s: AppState) {
        s.firstLookLines = ["Here is a sample folder with 12 mixed files.", "Made 7 folders and moved 12 files, 19 changes in all. Now I undo everything.",
                            "Undid 19 changes. Every file is back exactly as it was."]
        s.receipts.received(UndoReport(task: "sample", undone: 19, stopped: false, rows: []))
        s.receipts.received(sampleReceipt("sample"))
        s.firstLookState = .done(planned: 19, said: s.firstLookLines[2])
    }

    static let shots: [Shot] = [
        Shot(name: "0-demo", step: .demo),
        Shot(name: "0-demo-running", step: .demo, setup: demoRunning),
        Shot(name: "0-demo-done", step: .demo, setup: demoDone),
        Shot(name: "1-agent", step: .agent) { $0.chatgptSignIn = .chatgpt },
        Shot(name: "1-agent-key-saved", step: .agent) { s in
            s.keyIsSaved = { _ in true }
            s.ai.received(Shots.aiList(accepted: [], keys: ["openrouter"]))
        },
        Shot(name: "1-agent-ready", step: .agent) { s in
            s.keyIsSaved = { _ in true }
            s.ai.received(Shots.aiList())
        },
        Shot(name: "1-agent-codex", step: .agent, open: "codex") { s in
            s.chatgptSignIn = .chatgpt
            s.ai.received(Shots.aiList(accepted: [], keys: [], on: ["codex"]))
        },
        Shot(name: "1-agent-ollama", step: .agent, open: "ollama") { s in
            s.ai.received(Shots.aiList(accepted: [], keys: [], on: ["ollama"]))
            s.ai.received(ollama)
        },
        Shot(name: "1-agent-paid", step: .agent, open: "paid") { s in
            s.ai.received(Shots.aiList(accepted: [], keys: [], on: ["openai"]))
        },
        Shot(name: "1-share", step: .share),
        Shot(name: "1-share-private", step: .share) { s in s.captureMode = .app; s.privateApp = "Safari" },
        Shot(name: "2-permissions", step: .permissions),
        Shot(name: "2-permissions-none", step: .permissions, grants: [false, false, false]),
        Shot(name: "2-permissions-all", step: .permissions, grants: [true, true, true]),
        Shot(name: "3-voice", step: .voice),
        Shot(name: "3-voice-downloading", step: .voice,
             speech: speech(ready: ["whisper:small"], downloading: LocalSpeechModel.defaultID, progress: 0.68)),
        Shot(name: "3-voice-ready", step: .voice, speech: speech(ready: [LocalSpeechModel.defaultID])) { s in
            s.speechModel = LocalSpeechModel.defaultID
            s.voiceOn = true
        },
        Shot(name: "4-practice", step: .practice),
        Shot(name: "4-practice-typing", step: .practice, guide: .typing),
        Shot(name: "4-practice-done", step: .practice, guide: .done),
    ]

    /// A fresh state shaped like a first launch: OpenRouter on, no key, Live
    /// off, consent given (so the later steps show their normal state).
    static func reset(_ s: AppState) {
        s.keyIsSaved = { _ in false }  // a first launch: no key saved, no Keychain read
        s.quietSessions = true  // no brain is started
        s.ai.received(Shots.aiList(accepted: [], keys: []))
        s.chatgptSignIn = .missing
        s.speechModel = ""
        s.captureMode = .screen
        s.privateApp = ""
        s.mode = .background
        s.voiceOn = false
        s.voiceLocal = false
        s.confirmRisky = true
        s.demo = .idle
        s.firstLookState = .idle
        s.firstLookLines = []
        s.consent = Disclosure.Consent(accepted: Set(s.recipients(includeLive: false)))
    }

    static func run(to dir: String) -> Bool {
        KeychainStore.service = "io.github.ashokram-si.openpa.onboarding-render"
        let app = NSApplication.shared
        app.setActivationPolicy(.prohibited)
        let out = URL(fileURLWithPath: dir)
        try? FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        // Settings in a throwaway suite, removed afterwards: the user's own are never read or written.
        guard let store = UserDefaults(suiteName: suite) else { return false }
        store.removePersistentDomain(forName: suite)
        AppState.store = store
        HistoryStore.enabled = false
        defer { store.removePersistentDomain(forName: suite) }
        let state = AppState.shared
        var ok = true
        for shot in shots {
            for scheme in [ColorScheme.light, .dark] {
                reset(state)
                shot.setup(state)
                let appearance = NSAppearance(named: scheme == .dark ? .darkAqua : .aqua)
                app.appearance = appearance
                let view = OnboardingView(state: state, flow: .walked(to: shot.step), guide: shot.guide,
                                          previewGrants: shot.grants, speechPreview: shot.speech,
                                          agentOpen: shot.open)
                    .environment(\.onboardingStatic, true)
                    .environment(\.colorScheme, scheme)
                let r = ImageRenderer(content: view)
                r.scale = 2
                var image: CGImage?
                (appearance ?? NSAppearance.currentDrawing()).performAsCurrentDrawingAppearance { image = r.cgImage }
                let file = out.appendingPathComponent("\(shot.name)-\(scheme == .dark ? "dark" : "light").png")
                guard let image, let png = NSBitmapImageRep(cgImage: image).representation(using: .png, properties: [:]),
                      (try? png.write(to: file)) != nil else {
                    print("failed \(file.path)")
                    ok = false
                    continue
                }
                print(file.path)
            }
        }
        return ok
    }

    static let suite = "io.github.ashokram-si.openpa.onboarding-render"
}
