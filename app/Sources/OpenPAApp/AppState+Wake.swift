import AppKit
import OpenPAClient
import OpenPACore
import SwiftUI

/// Hands-free: say "Open PA", then what you want. Off until it is turned on.
extension AppState {
    static let wakeWaits: Double = 8
    static let wakeSign = "Listening for \u{201C}Open PA\u{201D}"
    static let wakeReply = "Yes?"

    /// Why it can't be on now, or nil. The words must be made by this app: the
    /// microphone's sound never goes to a company or to the brain.
    var wakeProblem: String? {
        if speechModel != SpeechChoice.thisMac || !transcribesHere { return "It needs On this Mac under Speech recognition." }
        if dictation == nil { return "It needs macOS dictation." }
        if !disclosureAccepted { return "Finish the welcome steps first." }
        if !confirmRisky { return "It needs questions before risky steps (Settings > Safety): anyone in the room can say \u{201C}Open PA\u{201D}." }
        if readPermissions().microphone != .allowed { return "Allow the microphone for Open PA in System Settings > Privacy & Security." }
        return nil
    }

    func setWake(_ on: Bool) {
        wakeOn = on
        defaults.set(on, forKey: "wakeWord")
        updateWake()
    }

    /// Opens or closes the microphone for it. Called whenever something it depends on changes.
    func updateWake() {
        wakeNote = nil
        let problem = wakeProblem
        guard wakeOn, problem == nil, !isAway(), let dictation else {
            wake?.stop()
            wakeListening = false
            if wakeOn, !isAway() { wakeNote = problem }
            return
        }
        if wakeListening { return }
        let w = wake ?? WakeListener(mic: wakeMicrophone(), make: { [weak self] in
            self.flatMap { $0.dictation?.begin($0.speechLocale) }
        }, busy: { [weak self] in self?.wakeMustWait ?? true })
        wake = w
        w.onWake = { [weak self] in self?.woke($0) }
        w.onLost = { [weak self] in
            self?.wakeListening = false
            self?.wakeNote = "The microphone went away. Turn this off and on again."
        }
        let locale = speechLocale
        Task { @MainActor [weak self] in
            let ready = await dictation.prepare(locale)
            guard let self, self.wakeOn, self.wake === w, !w.isOn, !self.isAway() else { return }
            guard ready else { self.wakeNote = "macOS has no speech file for this language yet. Get it under Speech recognition."; return }
            do {
                try w.start(device: self.chosenMicrophone, choose: { [weak self] in self?.chosenMicrophone })
                self.wakeListening = true
            } catch { self.wakeNote = Self.micProblem(error) }
        }
    }

    /// Open PA talks, or the user talks to it with the keys.
    var wakeMustWait: Bool { listening || live || talkWork != nil || heardWaiting != nil || session?.isSpeaking == true }

    func woke(_ h: Heard) {
        guard wakeOn, !isAway() else { return }
        if h.text.isEmpty {
            wake?.armed = true
            overlay.model.set(state: .listening, text: Self.wakeReply)
            questionTimer(Self.wakeWaits) { [weak self] in
                guard let self, self.wake?.armed == true else { return }
                self.wake?.armed = false
                if self.overlay.model.labelText == Self.wakeReply { self.overlay.model.set(state: .idle) }
            }
            return
        }
        if overlay.model.confirm != nil, !WakeWords.stops(h.text) {
            return  // the question stays; only a click, a key or the talk keys can say yes
        }
        if WakeWords.agrees(h.text) || (tasks.first?.question != nil && !WakeWords.stops(h.text)) {
            // The last task ended with a question of the AI: words from the
            // room must not answer it.
            return notify(CompanionNotice(short: "Not answered hands-free", full: "Answer a question with the talk key, or type it."), state: .error)
        }
        if let problem = checkReadiness(for: .spoken) {
            return notify(CompanionNotice(short: problem.short, full: problem.full), state: .error)
        }
        sendWoken(h)
    }
}

/// Settings > Voice.
struct WakeSection: View {
    @ObservedObject var state: AppState

    static let what = "The microphone stays open while this is on. macOS turns what it hears into words on this Mac, and Open PA drops everything that does not start with \u{201C}Open PA\u{201D}: it is not kept, shown or sent. It closes when the screen locks."
    static let limits = "It never answers yes to a question. It uses some battery, and Bluetooth headphones can sound worse while their microphone is open."

    var body: some View {
        Section(header: FormHeader(L("Hands-free"))) {
            Toggle("Listen for \u{201C}Open PA\u{201D}", isOn: Binding(get: { state.wakeOn }, set: { state.setWake($0) }))
            Text(Self.what).font(T.callout).foregroundStyle(P.ink2)
            Text(Self.limits).font(T.callout).foregroundStyle(P.ink2)
            if let note = state.wakeNote { Text(note).font(T.callout).foregroundStyle(P.cutaway) }
        }
    }
}

/// In the command box while the microphone is open for it.
struct WakeRow: View {
    @ObservedObject var state: AppState

    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: "mic.fill").font(.system(size: 10)).foregroundStyle(P.canopy).accessibilityHidden(true)
            Text(AppState.wakeSign).font(T.caption).foregroundStyle(P.ink2)
            Spacer(minLength: 4)
            Button("Turn off") { state.setWake(false) }.buttonStyle(LinkButton()).accessibilityLabel("Stop listening for Open PA")
        }
    }
}
