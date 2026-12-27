import AppKit
import OpenPAClient
import OpenPACore
import SwiftUI
import Testing
@testable import OpenPAApp

/// Draws the AI screens in light and dark without opening a window: Settings >
/// Models, the first onboarding page and the popover. With OPENPA_RENDER_DIR
/// set the pictures are kept, to look at. Every control must have a label and
/// a hint for VoiceOver.
@MainActor @Suite(.serialized) struct AIScreensRenderTests {
    struct Shot {
        let name: String
        var width: CGFloat = 520
        let view: () -> AnyView
    }

    func state(_ list: ProvidersState?, saved: Bool = true) -> AppState {
        let s = onboardingState()
        s.quietSessions = true
        s.keyIsSaved = { _ in saved }
        if let list { s.ai.received(list) }
        return s
    }

    func models(_ s: AppState, open: String? = nil) -> AnyView {
        AnyView(ModelsView(state: s, open: open).toggleStyle(CanopySwitch()).padding(20))
    }

    func shots() -> [Shot] {
        let ready = Shots.aiList(on: ["openrouter", "ollama"])
        let ollama = state(Shots.aiList(accepted: [], keys: [], on: ["ollama"]))
        ollama.ai.received(OnboardingRender.ollama)
        let download = state(Shots.aiList(accepted: [], keys: [], on: ["ollama"]))
        download.ai.received(OnboardingRender.ollama)
        download.ai.received(OllamaProgress(model: "qwen3-vl:4b-instruct", state: "downloading", doing: "1.4 of 3.3 GB", share: 0.42))
        let refused = state(Shots.aiList(accepted: [], keys: []))
        refused.ai.problem = "Read who receives your screen, then press Allow again."
        func page(_ s: AppState, _ open: String?) -> AnyView {
            AnyView(OnboardingView(state: s, flow: .walked(to: .agent), agentOpen: open))
        }
        func setup(_ name: String, _ step: OnboardingStep, _ grants: [Bool]? = nil, _ change: (AppState) -> Void = { _ in }) -> Shot {
            let s = state(Shots.aiList(accepted: [], keys: []), saved: false)
            s.autoStartBrain = true
            change(s)
            return Shot(name: name, width: 720) { AnyView(OnboardingView(state: s, flow: .walked(to: step), previewGrants: grants)) }
        }
        func popover(_ s: AppState) -> AnyView { AnyView(PopoverView(state: s).background(P.surface)) }
        let codex = state(Shots.aiList(accepted: [], keys: [], on: ["codex"]))
        let external = state(nil)
        external.autoStartBrain = false
        return [
            Shot(name: "models-ready") { models(state(ready)) },
            Shot(name: "models-openrouter") { models(state(Shots.aiList(accepted: [], keys: [])), open: "openrouter") },
            Shot(name: "models-no-key") { models(state(Shots.aiList(accepted: [], keys: []), saved: false), open: "openrouter") },
            Shot(name: "models-ollama") { models(ollama, open: "ollama") },
            Shot(name: "models-download") { models(download, open: "ollama") },
            Shot(name: "models-paid") { models(state(Shots.aiList(accepted: ["openai"], keys: ["openai"], on: ["openai"])), open: "openai") },
            Shot(name: "models-paid-new") { models(state(Shots.aiList(accepted: [], keys: [], on: ["openai"]), saved: false), open: "openai") },
            Shot(name: "models-gemini") { models(state(Shots.aiList(accepted: [], keys: [], on: ["gemini"])), open: "gemini") },
            Shot(name: "models-codex") { models(codex, open: "codex") },
            Shot(name: "models-refused") { models(refused) },
            Shot(name: "models-external") { models(external) },
            setup("onboarding-demo", .demo),
            setup("onboarding-demo-running", .demo, nil, OnboardingRender.demoRunning),
            setup("onboarding-demo-done", .demo, nil, OnboardingRender.demoDone),
            setup("onboarding-permissions", .permissions, [false, false, false, false]),
            setup("onboarding-permissions-one", .permissions, [true, false, false, false]),
            setup("onboarding-share", .share),
            setup("onboarding-voice", .voice) { $0.voiceOn = false },
            Shot(name: "onboarding-free", width: 720) { page(state(Shots.aiList(accepted: [], keys: []), saved: false), nil) },
            Shot(name: "onboarding-paid", width: 720) { page(state(Shots.aiList(accepted: [], keys: [], on: ["openai"]), saved: false), "paid") },
            Shot(name: "onboarding-ollama", width: 720) { page(ollama, "ollama") },
            Shot(name: "popover-ready", width: 380) { popover(state(ready)) },
            Shot(name: "popover-allow", width: 380) { popover(state(Shots.aiList(accepted: [], keys: []))) },
            Shot(name: "popover-setup", width: 380) { popover(state(Shots.aiList(accepted: [], keys: []), saved: false)) },
        ]
    }

    @Test func everyAIScreenDrawsInLightAndDarkWithLabelsAndHints() async throws {
        try? await Task.sleep(nanoseconds: 2_000_000)
        _ = NSApplication.shared
        let out = ProcessInfo.processInfo.environment["OPENPA_RENDER_DIR"].map { URL(fileURLWithPath: $0) }
        if let out { try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true) }
        for shot in shots() {
            for dark in [false, true] {
                OBAccessibilityLog.entries = []
                OBAccessibilityLog.recording = true
                defer { OBAccessibilityLog.recording = false }
                let look = NSAppearance(named: dark ? .darkAqua : .aqua)!
                let r = ImageRenderer(content: shot.view().frame(width: shot.width).fixedSize(horizontal: false, vertical: true)
                    .background(Color(nsColor: .windowBackgroundColor))
                    .environment(\.onboardingStatic, true).environment(\.colorScheme, dark ? .dark : .light))
                r.scale = 2
                var image: CGImage?
                NSApp.appearance = look
                look.performAsCurrentDrawingAppearance { image = r.cgImage }
                let picture = try #require(image, "\(shot.name) did not draw")
                #expect(picture.height > 200, "\(shot.name)")
                for e in OBAccessibilityLog.entries {
                    #expect(!e.label.isEmpty, "\(shot.name): an element with no label")
                    if e.control { #expect(!(e.hint ?? "").isEmpty, "\(shot.name): \"\(e.label)\" has no hint") }
                }
                if let out {
                    let png = try #require(NSBitmapImageRep(cgImage: picture).representation(using: .png, properties: [:]))
                    try png.write(to: out.appendingPathComponent("\(shot.name)-\(dark ? "dark" : "light").png"))
                }
            }
        }
        // The whole Settings window, with AppKit's own controls.
        let s = state(Shots.aiList())
        func window(_ name: String, _ view: some View, _ size: CGSize) throws {
            let host = NSHostingView(rootView: view.background(Color(nsColor: .windowBackgroundColor)))
            host.appearance = NSAppearance(named: .aqua)
            host.frame.size = size
            host.layoutSubtreeIfNeeded()
            let rep = try #require(host.bitmapImageRepForCachingDisplay(in: host.bounds))
            host.cacheDisplay(in: host.bounds, to: rep)
            if let out { try #require(rep.representation(using: .png, properties: [:])).write(to: out.appendingPathComponent("\(name).png")) }
        }
        for pane in [SettingsView.Pane.models, .general] {
            s.settingsPane = pane
            try window("settings-\(pane.rawValue.lowercased())", SettingsView(state: s), CGSize(width: 700, height: 520))
        }
        try window("settings-models-whole", SettingsView(state: s).models.formStyle(.grouped).toggleStyle(CanopySwitch()), CGSize(width: 530, height: 1700))
        NSApp.appearance = nil
    }
}
