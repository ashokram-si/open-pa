import OpenPAClient
import OpenPACore
import SwiftUI

/// Settings > Models: the AI in use, the list in its order, the voice
/// services, and the brain. Every change goes to the brain, which keeps the
/// list; the app keeps only the keys.
struct ModelsView: View {
    @ObservedObject var state: AppState
    /// The open row.
    @ViewState var open: String?
    @FocusState private var focused: String?
    @Environment(\.onboardingStatic) var isStatic

    var ai: AISettings { state.ai }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            ActiveAICard(state: state) { open = $0 }
            if let problem = ai.problem {
                Label(problem, systemImage: "exclamationmark.triangle.fill").font(T.callout).foregroundStyle(P.ink)
                    .fixedSize(horizontal: false, vertical: true).obLabel(problem)
            }
            if !state.usesOwnBrain {
                Text("Open PA is using a brain it did not start. That brain has its own AI list and keys, so they can't be changed here.")
                    .font(T.body).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
            } else if let list = ai.list {
                rows(list)
                voice(list)
            } else {
                Text(state.brainNote ?? L("Loading your AI list")).font(T.callout).foregroundStyle(P.ink2)
            }
            if state.usesOwnBrain { Text("Keys stay in your Mac's Keychain. Open PA gives its brain only the keys of the AIs you allowed. They are never in a file, a log or a message.")
                .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true) }
        }
        .onAppear { if !isStatic { state.openAISettings() } }
        .onDisappear { if !isStatic { ai.wanted = false } }
    }

    // MARK: The list

    func rows(_ list: ProvidersState) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Your AIs, in order").font(T.headline).foregroundStyle(P.ink)
                    .obLabel(L("Your AIs, in order")).accessibilityAddTraits(.isHeader)
                Text("Open PA asks the first one that is ready. If it can't start a request, the next one you allowed is asked. Drag to change the order, or select a row and press Option with an arrow key.")
                    .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
            VStack(spacing: 6) {
                ForEach(Array(list.routes.enumerated()), id: \.element.id) { i, r in
                    row(r, place: i, count: list.routes.count)
                }
            }
        }
    }

    func row(_ r: AIRoute, place: Int, count: Int) -> some View {
        let name = AIList.name(r.id)
        let isOpen = open == r.id
        let inUse = ai.active?.id == r.id
        return VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                Image(systemName: "line.3.horizontal").font(.system(size: 11)).foregroundStyle(P.ink3).accessibilityHidden(true)
                Button { withAnimation(Theme.Motion.snappy) { open = isOpen ? nil : r.id } } label: {
                    HStack(spacing: 8) {
                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 6) {
                                Text(name).font(T.headline).foregroundStyle(P.ink)
                                if inUse { AITag(text: L("In use"), strong: true) }
                                if !r.leaves_computer { AITag(text: L("On this Mac")) }
                            }
                            Text(line(r)).font(T.callout).foregroundStyle(P.ink2)
                                .fixedSize(horizontal: false, vertical: true).multilineTextAlignment(.leading)
                        }
                        Spacer(minLength: 4)
                        Image(systemName: isOpen ? "chevron.down" : "chevron.right").font(.system(size: 10, weight: .semibold))
                            .foregroundStyle(P.ink3)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .focused($focused, equals: r.id)
                .obControl("\(place + 1) of \(count): \(name). \(line(r))", hint: L("Shows its settings. Option and an arrow key moves it."),
                           value: isOpen ? L("Open") : L("Closed"))
                Toggle(isOn: Binding(get: { r.enabled }, set: { ai.turn(r.id, on: $0) })) { EmptyView() }
                    .toggleStyle(AISwitch()).obControl(L("Use \(name)"), hint: L("Turns this AI on or off in your list"), value: r.enabled ? L("On") : L("Off"))
            }
            if isOpen {
                HStack(spacing: 10) {
                    Text(r.id == "openrouter" ? "" : Words.screen(AIList.info(r.id)?.about ?? "")).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 4)
                    Button { ai.move(r.id, by: -1) } label: { Image(systemName: "arrow.up") }.disabled(place == 0)
                        .obControl(L("Move \(name) up"), hint: L("It is asked earlier"))
                    Button { ai.move(r.id, by: 1) } label: { Image(systemName: "arrow.down") }.disabled(place == count - 1)
                        .obControl(L("Move \(name) down"), hint: L("It is asked later"))
                }
                AIRouteDetail(state: state, route: r)
            }
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surface))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.card)
            .stroke(focused == r.id || inUse ? P.canopy : P.hairlineStrong, lineWidth: focused == r.id || inUse ? 1.5 : 0.5))
        .onKeyPress(keys: [.upArrow, .downArrow]) { press in
            guard press.modifiers.contains(.option), focused == r.id else { return .ignored }
            ai.move(r.id, by: press.key == .upArrow ? -1 : 1)
            return .handled
        }
        .modifier(AIDrag(id: r.id, off: isStatic) { ai.drop($0, on: r.id) })
        .accessibilityElement(children: .contain)
        .accessibilityAction(named: "Move up") { ai.move(r.id, by: -1) }
        .accessibilityAction(named: "Move down") { ai.move(r.id, by: 1) }
    }

    /// What the row says: ready, off, or what is missing, and what is left today.
    func line(_ r: AIRoute) -> String {
        guard r.enabled else { return L("Off. \(Words.screen(AIList.info(r.id)?.about ?? ""))") }
        let account = AIList.info(r.id)?.keyAccount
        let status: String
        if r.ready {
            status = L("Ready")
        } else if r.needs_key, let account, !state.keyIsSaved(account) {
            status = L("Needs a key")
        } else if r.leaves_computer, !r.accepted {
            status = L("Waiting for you to allow it")
        } else if r.needs_key, !r.has_key {
            status = L("Getting ready")  // the brain restarts with the key
        } else {
            status = r.status
        }
        return [status, AIList.usageLine(r)].compactMap { $0 }.joined(separator: ". ")
    }

    // MARK: Voice services

    /// The picked ones, and any other the user allowed, so a yes can be taken back.
    func voices(_ list: ProvidersState) -> [AIVoice] {
        list.voice.filter { $0.accepted || state.pickedVoices.contains($0.id) }
    }

    @ViewBuilder func voice(_ list: ProvidersState) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Voice services").font(T.headline).foregroundStyle(P.ink)
                .obLabel(L("Voice services")).accessibilityAddTraits(.isHeader)
            Text(voices(list).isEmpty
                 ? L("None is used. Your voice is turned into text on this Mac. To use a company, pick it in Settings > Voice.")
                 : L("A company gets your voice only when you pick it in Settings > Voice and allow it here."))
                .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            ForEach(voices(list)) { v in
                VStack(alignment: .leading, spacing: 4) {
                    HStack {
                        Text(v.job == "live" ? L("Live") : L("Speech to text")).font(T.label).foregroundStyle(P.ink)
                        Spacer()
                        if v.requests_today > 0 { Text("\(v.requests_today) today").font(T.caption).foregroundStyle(P.ink2) }
                    }
                    AIConsentRow(id: v.id, receiver: v.receiver, accepted: v.accepted,
                                 what: v.job == "live" ? L("It hears your voice and sees your screen while Live is on.") : L("It hears what you say while you hold the talk keys."),
                                 ai: ai)
                }
            }
        }
    }
}

/// Which AI is used now, where it runs, and the one thing that is missing.
struct ActiveAICard: View {
    @ObservedObject var state: AppState
    var show: (String) -> Void = { _ in }

    var body: some View {
        let ai = state.ai
        let own = state.usesOwnBrain
        let r = own ? ai.active : nil
        HStack(alignment: .top, spacing: 10) {
            let missing = own && r == nil
            Image(systemName: missing ? "exclamationmark.triangle.fill" : r?.leaves_computer == false ? "desktopcomputer" : "cloud.fill")
                .font(.system(size: 14)).foregroundStyle(missing ? P.hold : P.canopy).frame(width: 20).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text("AI in use").font(T.caption).foregroundStyle(P.ink2)
                Text(own ? ai.activeLine : L("Chosen by the other brain")).font(T.headline).foregroundStyle(P.ink)
                if let r {
                    Text(r.leaves_computer ? "Your screen goes to \(r.receiver)." : L("Your screen stays on this Mac."))
                        .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                    if let use = AIList.usageLine(r) { Text(use).font(T.callout).foregroundStyle(P.ink2) }
                } else if own {
                    Text(AINextCard.words(AIList.next(ai.list, keySaved: state.keyIsSaved)) ?? L("Turn one on below."))
                        .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                }
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 0)
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surfaceSunken))
    }
}

/// The popover's card while no AI is ready: what is missing, and one button.
struct AINextCard: View {
    @ObservedObject var state: AppState
    let next: AIList.Next
    var openSettings: () -> Void

    static func words(_ n: AIList.Next?) -> String? {
        switch n {
        case .setUp?: return L("Set up an AI to get work done. A free OpenRouter key is the quickest. Simple commands like \u{201C}scroll down\u{201D} work without one.")
        case .allow(let id, let receiver)?:
            return L("\(AIList.name(id)) is waiting for your yes. If you allow it, your screen and what you ask go to: \(receiver).")
        case .fix(let id, let why)?: return L("\(AIList.name(id)) is not ready. \(why)")
        case nil: return nil
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 11)).foregroundStyle(P.hold)
                Text(Self.words(next) ?? "").font(T.callout).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .accessibilityElement(children: .combine)
            HStack(spacing: 10) {
                if case .allow(let id, let receiver) = next {
                    Button("Allow") { state.ai.allow(id, receiver: receiver) }.buttonStyle(PrimaryButton())
                        .obControl(L("Allow \(receiver)"), hint: L("Your screen and what you ask go to it while it works"))
                    Button("Other AIs") { openSettings() }.buttonStyle(LinkButton())
                        .obControl(L("Other AIs"), hint: L("Opens Settings, Models"))
                } else {
                    Button("Set up your AI") { openSettings() }.buttonStyle(PrimaryButton())
                        .obControl(L("Set up your AI"), hint: L("Opens Settings, Models"))
                }
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surfaceSunken))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radius.card).stroke(P.hold.opacity(0.6), lineWidth: 1))
    }
}

struct AITag: View {
    let text: String
    var strong = false
    var body: some View {
        Text(text).font(T.caption).foregroundStyle(strong ? P.onCanopy : P.ink)
            .padding(.horizontal, 6).padding(.vertical, 1)
            .background(Capsule().fill(strong ? P.canopyFill : P.surfaceSunken))
    }
}

/// The switch alone, without a label that would push it apart.
struct AISwitch: ToggleStyle {
    func makeBody(configuration: Configuration) -> some View {
        Button { configuration.isOn.toggle() } label: {
            ZStack(alignment: configuration.isOn ? .trailing : .leading) {
                Capsule().fill(configuration.isOn ? P.canopyFill : P.ink.opacity(0.18)).frame(width: 32, height: 19)
                Circle().fill(.white).shadow(color: .black.opacity(0.2), radius: 1, y: 0.5).frame(width: 17, height: 17).padding(1)
            }
        }
        .buttonStyle(.plain)
    }
}

/// Drag a row onto another to take its place.
struct AIDrag: ViewModifier {
    let id: String
    let off: Bool
    let dropped: (String) -> Void
    func body(content: Content) -> some View {
        if off {
            content
        } else {
            content.draggable(id).dropDestination(for: String.self) { ids, _ in
                guard let from = ids.first, from != id else { return false }
                dropped(from)
                return true
            }
        }
    }
}
