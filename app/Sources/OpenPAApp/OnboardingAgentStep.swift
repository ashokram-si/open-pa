import OpenPAClient
import OpenPACore
import SwiftUI

/// Step 1, Agent: the four ways to get an AI, in the order they are offered.
/// A free OpenRouter key comes first, then Codex when it is on this Mac,
/// Ollama, and a key the user pays for. The open card shows the same settings
/// as Settings > Models (`AIRouteDetail`).
extension OnboardingView {
    static let paidIDs = ["openai", "anthropic", "gemini", "deepseek", "vercel"]

    struct AgentChoice: Equatable {
        let id, icon, title, line: String
    }

    /// Codex is offered only when it is installed.
    var agentChoices: [AgentChoice] {
        var out = [AgentChoice(id: "openrouter", icon: "key.fill", title: "Free key from OpenRouter",
                               line: "No payment. About two minutes to set up. Can be slow or busy.")]
        if ![.missing, .unchecked].contains(state.chatgptSignIn) {
            out.append(AgentChoice(id: "codex", icon: "bubble.left.and.text.bubble.right.fill", title: "Your ChatGPT plan",
                                   line: "Uses the Codex app that is on this Mac. No key."))
        }
        out.append(AgentChoice(id: "ollama", icon: "desktopcomputer", title: "Ollama, on this Mac",
                               line: "Free and private. Your screen never leaves this Mac. Needs memory and a large download."))
        out.append(AgentChoice(id: "paid", icon: "creditcard.fill", title: "Your own paid key",
                               line: "OpenAI, Anthropic, Google and others. The most dependable. You set a daily limit."))
        return out
    }

    /// The card that is open: the user's pick, else the AI in use, else the free key.
    var openChoice: String {
        if let agentOpen { return agentOpen }
        guard let id = state.ai.active?.id else { return "openrouter" }
        return Self.paidIDs.contains(id) ? "paid" : id
    }

    var openRouteID: String { openChoice == "paid" ? paidID : openChoice }

    static let firstLookHint = "A dry run with no AI, no key and no permission: Open PA turns the words into a "
        + "scroll and shows it. Nothing moves, nothing is captured and nothing leaves this Mac."

    /// What the first look did, in one line; nil before it ran.
    var firstLookLine: String? {
        switch state.firstLookState {
        case .idle: return nil
        case .running: return state.brainNote ?? "Starting Open PA on this Mac"
        case .done:
            let time = state.firstLookMS.map { " in \($0) ms" } ?? ""
            return "Done\(time): \u{201C}\(AppState.instantDemoText)\u{201D} became a scroll, with no AI. Dry run, nothing moved."
        case .failed(let why): return why
        }
    }

    /// "See it work first", before any choice: the instant dry run (OnboardingFlow.firstLookAllowed).
    @ViewBuilder var firstLookSection: some View {
        if state.firstLookAvailable || state.firstLookState != .idle {
            HStack(spacing: 10) {
                Button(state.firstLookState == .idle ? "See it work first: try \u{201C}\(AppState.instantDemoText)\u{201D}"
                                                     : "Try \u{201C}\(AppState.instantDemoText)\u{201D} again") {
                    state.runFirstLook()
                }
                .buttonStyle(OBTextButton(accent: true))
                .disabled(state.firstLook || !state.firstLookAvailable)
                .obControl("See it work first: try \(AppState.instantDemoText)", hint: Self.firstLookHint)
                if let line = firstLookLine {
                    Text(line).font(.callout).foregroundStyle(OB.ink2).lineLimit(2)
                        .obLabel(line)
                }
            }
        }
    }

    @ViewBuilder var agentStep: some View {
        VStack(alignment: .leading, spacing: 10) {
            firstLookSection
            if !state.usesOwnBrain {
                Text("Open PA is set to use a brain it did not start. That brain has its own AI settings. To choose here, turn on Start the brain automatically in Settings > Models.")
                    .font(.callout).foregroundStyle(OB.ink).fixedSize(horizontal: false, vertical: true)
            }
            ForEach(agentChoices, id: \.id) { choiceCard($0) }
            if let problem = state.ai.problem {
                Label(problem, systemImage: "exclamationmark.triangle.fill").font(.callout).foregroundStyle(OB.ink)
                    .fixedSize(horizontal: false, vertical: true).obLabel(problem)
            }
            Text("You can add more, or change the order, later in Settings > Models.")
                .font(.caption).foregroundStyle(OB.ink2)
        }
        .onAppear {
            guard !isStatic else { return }
            state.openAISettings()
            if state.chatgptSignIn == .unchecked { state.checkChatGPTPlan() }
        }
        .onDisappear { if !isStatic { state.ai.wanted = false } }
    }

    func choiceCard(_ c: AgentChoice) -> some View {
        let open = openChoice == c.id
        let id = c.id == "paid" ? paidID : c.id
        let inUse = state.ai.active.map { $0.id == id || (c.id == "paid" && Self.paidIDs.contains($0.id)) } ?? false
        return VStack(alignment: .leading, spacing: 10) {
            Button { withAnimation(pageAnimation) { agentOpen = c.id } } label: {
                HStack(spacing: 12) {
                    Image(systemName: c.icon).font(.system(size: 14, weight: .semibold))
                        .foregroundStyle(open ? OB.actionText : OB.ink).frame(width: 30, height: 30)
                        .background(RoundedRectangle(cornerRadius: 8).fill(open ? OB.action : OB.surface))
                    VStack(alignment: .leading, spacing: 1) {
                        Text(c.title).font(.system(.body, weight: .semibold)).foregroundStyle(OB.ink)
                        Text(c.line).font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
                            .multilineTextAlignment(.leading)
                    }
                    Spacer(minLength: 6)
                    if inUse { OBStatusTag(on: true, onText: "Ready") }
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .obControl(c.title, hint: c.line, value: open ? "Open" : "Closed")
            if open { choiceDetail(c, id) }
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 14).fill(open ? OB.cardOn : OB.card))
        .overlay(RoundedRectangle(cornerRadius: 14).stroke(open ? OB.action : OB.line, lineWidth: open ? 2 : 1))
    }

    @ViewBuilder func choiceDetail(_ c: AgentChoice, _ id: String) -> some View {
        if c.id == "paid" {
            OBSegments(label: "Company", options: Self.paidIDs.map { ($0, AIList.name($0)) }, selection: $paidID)
            Text(AIList.info(id)?.about ?? "").font(.callout).foregroundStyle(OB.ink2)
                .fixedSize(horizontal: false, vertical: true)
        }
        if let r = state.ai.route(id) {
            if r.enabled {
                AIRouteDetail(state: state, route: r).id(id)
            } else {
                Button("Use \(AIList.name(id))") { state.ai.use(id) }
                    .buttonStyle(OBSecondaryButton())
                    .obControl("Use \(AIList.name(id))", hint: "Puts it first in your list. Nothing is sent until you allow it.")
            }
        } else if state.usesOwnBrain {
            Text(state.brainNote ?? "Getting ready").font(.callout).foregroundStyle(OB.ink2)
        }
    }
}
