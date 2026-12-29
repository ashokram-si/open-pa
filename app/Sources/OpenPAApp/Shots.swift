import AppKit
import OpenPAClient
import OpenPACore
import SwiftUI

/// `OpenPAApp --shot NAME`: render one window with sample data so the
/// design can be checked against the mock. No brain, no microphone, no prompts.
enum Shots {
    static var keep: [AnyObject] = []
    static let suite = "io.github.ashokram-si.openpa.shots"

    /// Sample settings go to a throwaway suite. They used to go to the user's
    /// own settings: a shot of the dry-run page left the real install on
    /// sample choices.
    static func isolateSettings(store given: UserDefaults? = nil) {
        guard let store = given ?? UserDefaults(suiteName: suite) else { exit(2) }
        if given == nil { store.removePersistentDomain(forName: suite) }
        AppState.store = store
        HistoryStore.enabled = false
    }

    static func run(name: String, argv: [String]) {
        isolateSettings()
        let app = NSApplication.shared
        app.setActivationPolicy(.accessory)
        if let i = argv.firstIndex(of: "--theme"), i + 1 < argv.count {
            app.appearance = NSAppearance(named: argv[i + 1] == "dark" ? .darkAqua : .aqua)
        }
        let state = sample()
        if let i = argv.firstIndex(of: "--language"), i + 1 < argv.count { state.language = argv[i + 1] }
        if let i = argv.firstIndex(of: "--pane"), i + 1 < argv.count { state.settingsPane = SettingsView.Pane(rawValue: argv[i + 1]) }
        let w: NSWindow
        switch name {
        case "popover", "popover-setup", "popover-live-error":
            if name == "popover-live-error" {  // Live turned itself off: no Gemini key (public #119)
                state.liveError = "Live needs a Gemini API key: add one in Settings > Models (GEMINI_API_KEY), then turn Live on again"
            }
            if name == "popover-setup" {  // no AI ready yet
                state.ai.received(aiList(accepted: [], keys: []))
                state.status = .off
                state.tasks = []
                state.keyIsSaved = { _ in false }
            }
            let host = NSHostingView(rootView: PopoverView(state: state)
                .background(P.surface)
                .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.popover))
                .overlay(RoundedRectangle(cornerRadius: Theme.Radius.popover).stroke(P.hairline, lineWidth: 0.5)))
            let size = host.fittingSize
            w = NSWindow(contentRect: NSRect(origin: .zero, size: size), styleMask: [.borderless], backing: .buffered, defer: false)
            w.isOpaque = false
            w.backgroundColor = .clear
            w.contentView = host
        case _ where name == "onboarding" || name.hasPrefix("onboarding-"):
            // onboarding (agent), onboarding-share, -permissions, -voice, -practice (old names still work)
            let step = OnboardingRender.step(named: String(name.dropFirst("onboarding".count).drop { $0 == "-" }))
            w = AppWindows.make("onboarding", state: state)
            w.contentViewController = NSHostingController(rootView: OnboardingView(state: state, flow: .walked(to: step)))
            w.titlebarAppearsTransparent = true
            w.titleVisibility = .hidden
        default:
            w = AppWindows.make(name, state: state)
        }
        w.level = .floating
        w.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        w.center()
        w.orderFrontRegardless()
        keep.append(w)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
            let mainH = CGDisplayBounds(CGMainDisplayID()).height
            let f = w.frame
            let s = String(format: "%.0f,%.0f,%.0f,%.0f", f.minX, mainH - f.maxY, f.width, f.height)
            // Window id for `screencapture -l` (captures only this window).
            if let i = argv.firstIndex(of: "--frame-file"), i + 1 < argv.count {
                try? String(w.windowNumber).write(toFile: argv[i + 1], atomically: true, encoding: .utf8)
            }
            // The window draws itself, so this needs no Screen Recording permission.
            if let i = argv.firstIndex(of: "--png"), i + 1 < argv.count, let v = w.contentView,
               let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds) {
                v.cacheDisplay(in: v.bounds, to: rep)
                try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: argv[i + 1]))
            }
            print("window \(w.windowNumber) \(s)")
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { exit(0) }
        app.run()
    }

    /// The list as a brain with OpenRouter allowed and ready sends it.
    static func aiList(accepted: Set<String> = ["openrouter"], keys: Set<String> = ["openrouter"],
                       on: Set<String> = ["openrouter"], voice: Bool = false) -> ProvidersState {
        func route(_ id: String, _ receiver: String, _ kind: String, model: String, local: Bool = false) -> AIRoute {
            let needsKey = !["codex", "ollama"].contains(id)
            let ready = on.contains(id) && (local || accepted.contains(id)) && (!needsKey || keys.contains(id))
            let limit = kind == "paid" && ready
            return AIRoute(id: id, receiver: receiver, kind: kind, enabled: on.contains(id), ready: ready,
                           status: ready ? "ready" : kind == "paid" ? "Set a daily limit first." : "off",
                           accepted: accepted.contains(id), leaves_computer: !local, model: model, vision: id != "openrouter",
                           needs_key: needsKey, has_key: keys.contains(id), requests_today: id == "openrouter" ? 12 : 0,
                           requests_per_day: id == "openrouter" ? 50 : nil, usd_today: limit ? 0.12 : 0, usd_per_day: limit ? 2 : nil,
                           usd_in: kind == "paid" ? 1 : nil, usd_out: kind == "paid" ? 5 : nil,
                           price_from: kind == "paid" ? "list" : nil, base_url: nil, tier: id == "gemini" ? "free" : nil,
                           region_ok: false, warning: "")
        }
        return ProvidersState(active: true, routes: [
            route("openrouter", "OpenRouter, and the company that runs the free model it picks", "free", model: "a-free/model:free"),
            route("codex", "OpenAI, through your ChatGPT plan", "plan", model: "default"),
            route("ollama", "This computer", "local", model: "qwen3-vl:4b-instruct", local: true),
            route("openai", "OpenAI", "paid", model: "gpt-6-luna"),
            route("anthropic", "Anthropic", "paid", model: "claude-haiku-5-5"),
            route("gemini", "Google", "free", model: "gemini-3.1-flash-lite"),
        ], voice: [
            AIVoice(id: "speech:openai", job: "speech", receiver: "OpenAI", accepted: voice, in_use: voice, key_env: "OPENAI_API_KEY", requests_today: 0),
            AIVoice(id: "live:gemini", job: "live", receiver: "Google Gemini", accepted: voice, in_use: true, key_env: "GEMINI_API_KEY", requests_today: 0),
        ], usual_requests: 2, spending_unknown: false)
    }

    /// Sample tasks shaped like the design mock. Never saved to disk.
    static func sample() -> AppState {
        let s = AppState.shared
        s.keyIsSaved = { _ in true }  // no Keychain read
        s.quietSessions = true  // and no brain is started for the settings page
        s.ai.received(aiList())
        s.chatgptSignIn = .missing  // and the Codex CLI is never run for a shot
        s.status = .connected
        s.label = .waiting
        s.mode = .background
        let now = Date()
        func step(_ id: String, _ line: String, _ text: String, _ st: Step.Status, _ c: [Double], waited: Double? = nil) -> Step {
            var x = Step(id: id, line: line, text: text, status: st)
            if c.count == 6 { (x.see, x.send, x.think, x.act, x.app, x.check) = (c[0], c[1], c[2], c[3], c[4], c[5]) }
            x.waitedMs = waited
            return x
        }
        s.brainSession = "s_shots"  // the sample's active task belongs to this session
        var current = TaskRecord(id: "9", run: TaskBook.run(session: s.brainSession, task: "9"), title: "Search for Jev", state: "active",
                                 started: now.addingTimeInterval(-6), mode: "background")
        current.steps = [
            step("c1", "say \"search for Jev\"", "Heard \"search for Jev\"", .done, [120, 60, 520, 40, 80, 80]),
            step("c2", "click 712 116", "Clicked the search field", .done, [90, 40, 610, 60, 210, 130]),
            step("c3", "type \"Jev\"", "Typed \"Jev\"", .done, [80, 40, 430, 90, 120, 80]),
            step("c4", "click 852 116", "Press Search", .waiting, []),
            step("c5", "done \"Check the results\"", "Check the results", .todo, []),
        ]
        var t1 = TaskRecord(id: "8", title: "Search for Jev", state: "done", started: now.addingTimeInterval(-600), ended: now.addingTimeInterval(-591.6), mode: "background",
                            notes: ["Typed Jev in Directory and pressed Search after the 3 s confirm. One result, Jev Lindqvist."])
        t1.steps = [
            step("a1", "click 712 116", "Clicked the search field", .done, [90, 40, 610, 120, 180, 100]),
            step("a2", "type \"Jev\"", "Typed into the field", .done, [80, 40, 430, 90, 120, 80]),
            step("a3", "click 852 116", "Pressed Search", .done, [90, 40, 410, 3260, 120, 100], waited: 3000),
            step("a4", "check \"Results for Jev\"", "Confirmed one result", .done, [60, 30, 300, 0, 0, 70]),
        ]
        let t2 = TaskRecord(id: "7", title: "Rename the Q4 deck in Finder", state: "done", started: now.addingTimeInterval(-7200), ended: now.addingTimeInterval(-7186), mode: "background")
        let t3 = TaskRecord(id: "6", title: "Find the Kitehouse invoice in Mail", state: "done", started: now.addingTimeInterval(-14400), ended: now.addingTimeInterval(-14378), mode: "dry-run")
        let t4 = TaskRecord(id: "5", title: "Book Thursday 3 pm with Sam", state: "stopped", started: now.addingTimeInterval(-90000), ended: now.addingTimeInterval(-89991), mode: "background")
        s.tasks = [current, t1, t2, t3, t4]
        return s
    }
}

struct VisualEffect: NSViewRepresentable {
    let material: NSVisualEffectView.Material
    func makeNSView(context: Context) -> NSVisualEffectView {
        let v = NSVisualEffectView()
        v.material = material
        v.blendingMode = .behindWindow
        v.state = .active
        return v
    }
    func updateNSView(_ v: NSVisualEffectView, context: Context) {}
}
