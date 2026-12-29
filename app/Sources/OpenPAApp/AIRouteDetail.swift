import AppKit
import OpenPAClient
import OpenPACore
import SwiftUI

/// Everything about one AI of the list: who receives the screen and the yes to
/// it, the key and its check, the model, the spending limit, and for Ollama
/// the models on this Mac and downloads. Settings > Models and the first
/// onboarding page show the same view, so both say the same.
struct AIRouteDetail: View {
    @ObservedObject var state: AppState
    let route: AIRoute
    @ViewState var form = OnboardingKeyForm()
    @Environment(\.onboardingStatic) var isStatic

    var ai: AISettings { state.ai }
    var info: AIList.Info { AIList.info(route.id) ?? AIList.Info(id: route.id, name: route.id, about: "") }
    var keySaved: Bool { info.keyAccount.map(state.keyIsSaved) ?? false }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if route.id == "openrouter" { FreeKeySteps(done: keySaved) }
            if ["custom", "ollama-remote"].contains(route.id) { addressRow }
            if let account = info.keyAccount { keySection(account) }
            if route.id == "codex" { codex }
            if route.id == "ollama" { OllamaSection(state: state, route: route) } else if route.id != "codex" { modelRow }
            if route.id == "gemini" { geminiTier }
            if route.kind == "paid" { spending }
            if let training = route.training { trainingRow(training) }
            if !route.warning.isEmpty {
                Label(route.warning, systemImage: "exclamationmark.triangle").font(T.callout).foregroundStyle(P.ink)
                    .fixedSize(horizontal: false, vertical: true).obLabel(route.warning)
            }
            AIConsentRow(id: route.id, receiver: route.receiver, accepted: route.accepted,
                         what: AIList.screenNote, leaves: route.leaves_computer, ai: ai)
        }
    }

    // MARK: Key

    func keySection(_ account: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            if keySaved && !form.draft.replacing {
                HStack(spacing: 10) {
                    Label("Key saved in your Keychain", systemImage: "checkmark.circle.fill")
                        .font(T.label).foregroundStyle(P.ink).labelStyle(.titleAndIcon)
                    Spacer()
                    if route.accepted && route.has_key {
                        Button(ai.checking.contains(route.id) ? L("Checking") : L("Check")) { ai.check(route.id) }
                            .disabled(ai.checking.contains(route.id))
                            .obControl(L("Check the \(info.name) key"), hint: L("Asks \(info.name) whether the key still works. Sends no screen."))
                    }
                    Button("Replace") { form.beginReplacement() }
                        .obControl(L("Replace the \(info.name) key"), hint: L("Paste a new key"))
                    Button("Remove") {
                        state.deleteKey(account)
                        state.keySaved(account: account)
                    }
                    .obControl(L("Remove the \(info.name) key"), hint: L("Deletes it from your Keychain"))
                }
                .buttonStyle(LinkButton(color: P.canopy))
            } else {
                HStack(spacing: 8) {
                    Group {
                        if isStatic {
                            OBFieldLook(text: L("Paste your \(info.name) key"), placeholder: true)
                        } else {
                            SecureField("Paste your \(info.name) key", text: $form.value)
                                .textFieldStyle(.roundedBorder).onSubmit { checkAndSave(account) }.labelsHidden()
                        }
                    }
                    .obControl(L("\(info.name) key"), hint: L("Kept in your Mac's Keychain, never in a file"))
                    Button(form.checking ? "Checking" : "Check and save") { checkAndSave(account) }
                        .buttonStyle(SecondaryButton())
                        .disabled(!form.draft.canSave || form.checking)
                        .obControl(L("Check and save the \(info.name) key"),
                                   hint: L("Asks \(info.name) whether the key works. Sends no screen and costs nothing."))
                }
                if let page = info.keyPage, let url = URL(string: page), route.id != "openrouter" {
                    WebLink(title: L("Get a key"), url: url)
                        .obControl(L("Get a \(info.name) key"), hint: L("Opens \(url.host ?? page) in your browser"))
                }
            }
            verdict(account)
        }
    }

    @ViewBuilder func verdict(_ account: String) -> some View {
        if form.phase == .saveFailed {
            note(L("Could not save the key in your Keychain. Try again."), good: false)
        } else if case .done(let v) = form.phase {
            note(v.message, good: v.saves)
            if !v.saves, form.draft.canSave {
                Button("Save without checking") {
                    if form.saveUnchecked(using: { state.saveKey($0, account) }) { state.keySaved(account: account) }
                }
                .buttonStyle(LinkButton(color: P.canopy))
                .obControl(L("Save without checking"), hint: L("Keeps the key in your Keychain without asking \(info.name)"))
            }
        } else if let c = ai.checked[route.id], keySaved {
            note(c.message, good: c.status == "ok")
        }
    }

    func note(_ text: String, good: Bool) -> some View {
        Label(text, systemImage: good ? "checkmark.circle" : "exclamationmark.triangle.fill")
            .font(T.callout).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true).obLabel(text)
    }

    /// Asks the company whether the key works (one free request without a
    /// screenshot), then saves it. A refused key is not saved.
    func checkAndSave(_ account: String) {
        guard let id = form.beginCheck() else { return }
        let key = form.value
        let base = route.base_url ?? state.brainBaseURL(vendor: info.vendor)
        let cleartext = ProcessInfo.processInfo.environment["OPENPA_ALLOW_CLEARTEXT_BASE_URL"] == "1"
        Task { @MainActor in
            let v = await KeyCheck.check(provider: route.id, key: key, baseURL: base, allowCleartext: cleartext, send: state.sendKeyCheck)
            if form.finish(id, verdict: v, using: { state.saveKey($0, account) }) { state.keySaved(account: account) }
        }
    }

    // MARK: Address, model, tier

    var addressRow: some View {
        AITextSetting(label: L("Address"), value: route.base_url ?? "", placeholder: "https://example.com/v1",
                      hint: L("The service's web address, from its own help pages")) { ai.set(ProvidersSet(id: route.id, baseURL: $0)) }
    }

    @ViewBuilder var modelRow: some View {
        AITextSetting(label: L("Model"), value: route.model, placeholder: L("Model name"), mono: true,
                      hint: L("The usual one is fine")) { ai.set(ProvidersSet(id: route.id, model: $0)) }
        if !route.vision, !route.model.isEmpty {
            Text("This model can't see pictures. It gets the names of buttons and fields instead. If an app doesn't describe those, your Mac reads the words on your screen and sends them.")
                .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
        }
        if ["openai", "anthropic", "gemini", "deepseek"].contains(route.id) {
            ForEach(ModelPicks.shared.lines(vendor: route.id, providerName: info.name, model: route.model), id: \.self) {
                Text($0).font(T.caption).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    var geminiTier: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                Text("Google plan").font(T.label)
                OBSegments(label: L("Google plan"), options: [("free", "Free"), ("paid", "Paid")],
                           selection: Binding(get: { route.tier ?? (route.kind == "paid" ? "paid" : "free") },
                                              set: { ai.set(ProvidersSet(id: "gemini", tier: $0)) }))
            }
            if route.kind != "paid" {
                Text("On the free plan, people at Google may read what you send. Don't use it with private screens. In the EEA, the UK and Switzerland, Google asks apps to use the paid plan.")
                    .font(T.callout).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
                OBSwitch(title: L("I'm not in the EEA, the UK or Switzerland"),
                         isOn: Binding(get: { route.region_ok }, set: { ai.set(ProvidersSet(id: "gemini", regionOK: $0)) }),
                         hint: L("Needed before the free plan can be used"))
            }
        }
    }

    /// The yes itself is the receiver row below; this only turns these models off.
    func trainingRow(_ on: Bool) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            OBSwitch(title: L("Use free models that may train on what I send"),
                     isOn: Binding(get: { on }, set: { ai.set(ProvidersSet(id: route.id, training: $0)) }),
                     hint: L("Off: only free models whose company does not train on it. They are often busy."))
            if let page = URL(string: AIList.privacyPage) {
                WebLink(title: L("Privacy policy"), url: page).obControl(L("Privacy policy"), hint: L("Opens Open PA's privacy policy in your browser"))
            }
        }
    }

    // MARK: Spending

    var spending: some View {
        VStack(alignment: .leading, spacing: 8) {
            AIAmountSetting(label: L("Most to spend in a day"), value: route.usd_per_day,
                            hint: L("Open PA stops asking this AI once the day's estimate reaches it")) {
                ai.set(ProvidersSet(id: route.id, usdPerDay: $0))
            }
            if route.usd_per_day == nil {
                Text("Set a limit first. Without one, this AI stays off.").font(T.callout).foregroundStyle(P.ink)
            }
            if route.price_from == nil {
                Text("We don't know this model's price. Copy it from the company's price page, for one million tokens.")
                    .font(T.callout).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
            }
            if route.price_from != "list" || route.usd_in == nil {
                AIAmountSetting(label: L("Price for what is sent"), value: route.usd_in, hint: L("Dollars for one million tokens in")) {
                    ai.set(ProvidersSet(id: route.id, usdIn: $0))
                }
                AIAmountSetting(label: L("Price for answers"), value: route.usd_out, hint: L("Dollars for one million tokens out")) {
                    ai.set(ProvidersSet(id: route.id, usdOut: $0))
                }
            }
            Text("The amount is an estimate. Your bill comes from \(info.name).").font(T.caption).foregroundStyle(P.ink2)
        }
    }

    // MARK: Codex

    var codex: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Label(state.chatgptSignIn.summary, systemImage: state.chatgptSignIn.usable ? "checkmark.circle.fill" : "info.circle")
                    .font(T.callout).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
                Button("Check again") { state.checkChatGPTPlan() }.buttonStyle(LinkButton(color: P.canopy))
                    .obControl(L("Check Codex again"), hint: L("Asks the Codex app whether you are signed in"))
            }
            ChatGPTSignInControls(state: state)
            if state.chatgptSignIn.usable, route.accepted {
                Button(ai.checking.contains("codex") ? L("Trying") : L("Try it")) { ai.check("codex", ask: true) }
                    .buttonStyle(SecondaryButton()).disabled(ai.checking.contains("codex"))
                    .obControl(L("Try ChatGPT"), hint: L("Sends one short question to ChatGPT, without your screen, to see that your plan has the model"))
                if let c = ai.checked["codex"] { note(c.message, good: c.status == "ok") }
            }
            Text("Codex runs with files, commands and web access turned off. Open PA never reads its sign-in.")
                .font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
        }
        .onAppear { if state.chatgptSignIn == .unchecked, !isStatic { state.checkChatGPTPlan() } }
    }
}

/// Opens a web page in the user's browser.
struct WebLink: View {
    let title: String
    let url: URL
    var body: some View {
        Button { NSWorkspace.shared.open(url) } label: { Label(title, systemImage: "arrow.up.right").labelStyle(.titleAndIcon) }
            .buttonStyle(LinkButton(color: P.canopy))
    }
}

/// How to get the free OpenRouter key, one step at a time.
struct FreeKeySteps: View {
    let done: Bool
    static var steps: [String] { [L("Open openrouter.ai and make a free account."),
                        L("On the Keys page, press Create key. Give it any name."),
                        L("Copy the key, paste it below and press Check and save.")] }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            if !done {
                ForEach(Array(Self.steps.enumerated()), id: \.offset) { i, text in
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text("\(i + 1).").font(T.label.monospacedDigit()).foregroundStyle(P.ink)
                        Text(text).font(T.body).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
                    }
                    .accessibilityElement(children: .ignore).obLabel(L("Step \(i + 1). \(text)"))
                }
                if let page = AIList.info("openrouter")?.keyPage, let url = URL(string: page) {
                    WebLink(title: L("Open the Keys page"), url: url)
                        .obControl(L("Open the Keys page"), hint: L("Opens openrouter.ai in your browser"))
                }
            }
            Text(AIList.freeModelsNote).font(T.callout).foregroundStyle(P.ink2)
                .fixedSize(horizontal: false, vertical: true).obLabel(AIList.freeModelsNote)
        }
    }
}

/// The user's yes for one company: its name word for word, then Allow. The
/// button never says less than who receives what.
struct AIConsentRow: View {
    let id: String
    let receiver: String
    let accepted: Bool
    let what: String
    var leaves = true
    let ai: AISettings

    var body: some View {
        if !leaves {
            Label("Your screen stays on this Mac. Nothing is sent.", systemImage: "lock.fill")
                .font(T.label).foregroundStyle(P.ink).obLabel(L("Your screen stays on this Mac. Nothing is sent."))
        } else {
            VStack(alignment: .leading, spacing: 6) {
                Text(accepted ? "You allowed" : "Who receives it").font(T.caption).foregroundStyle(P.ink2)
                Text(receiver).font(T.headline).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
                    .obLabel(L("\(accepted ? "You allowed" : "Who receives it"): \(receiver)"))
                Text(what).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                if accepted {
                    Button("Stop allowing") { ai.withdraw(id) }.buttonStyle(SecondaryButton())
                        .obControl(L("Stop allowing \(receiver)"), hint: L("Nothing more is sent to it"))
                } else {
                    Button("Allow") { ai.allow(id, receiver: receiver) }.buttonStyle(PrimaryButton())
                        .obControl(L("Allow \(receiver)"), hint: what)
                }
            }
            .padding(10).frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surfaceSunken))
        }
    }
}

/// A text setting kept in a draft until Return or Save.
struct AITextSetting: View {
    let label: String
    let value: String
    var placeholder = ""
    var mono = false
    var hint: String
    let save: (String) -> Void
    @ViewState private var draft: String?
    @Environment(\.onboardingStatic) var isStatic

    private var changed: Bool { draft.map { !$0.trimmingCharacters(in: .whitespaces).isEmpty && $0 != value } ?? false }
    private func commit() {
        guard changed, let d = draft else { return }
        save(d.trimmingCharacters(in: .whitespaces))
        draft = nil
    }

    var body: some View {
        HStack(spacing: 8) {
            Text(label).font(T.label).foregroundStyle(P.ink)
            Spacer(minLength: 4)
            Group {
                if isStatic {
                    OBFieldLook(text: value.isEmpty ? placeholder : value, placeholder: value.isEmpty, mono: mono)
                } else {
                    TextField(placeholder, text: Binding(get: { draft ?? value }, set: { draft = $0 }))
                        .font(mono ? T.mono : T.body).textFieldStyle(.roundedBorder).labelsHidden().onSubmit(commit)
                }
            }
            .frame(maxWidth: 260).obControl(label, hint: hint)
            if changed { Button("Save", action: commit).obControl(L("Save \(label.lowercased())"), hint: L("Keeps the new value")) }
        }
    }
}

/// A dollar amount.
struct AIAmountSetting: View {
    let label: String
    let value: Double?
    var hint: String
    let save: (Double) -> Void
    @ViewState private var draft: String?
    @Environment(\.onboardingStatic) var isStatic

    private var shown: String { value.map { String(format: $0 == ($0 * 100).rounded() / 100 ? "%.2f" : "%.4g", $0) } ?? "" }
    /// "2", "2.50" and "2,50" are amounts; anything else is not saved.
    static func amount(_ text: String) -> Double? {
        let t = text.replacingOccurrences(of: ",", with: ".").trimmingCharacters(in: CharacterSet(charactersIn: "$ "))
        guard let v = Double(t), v.isFinite, v >= 0, v <= 10_000 else { return nil }
        return v
    }

    private func commit() {
        guard let v = draft.flatMap(Self.amount), v != value else { return }
        save(v)
        draft = nil
    }

    var body: some View {
        HStack(spacing: 6) {
            Text(label).font(T.label).foregroundStyle(P.ink)
            Spacer(minLength: 4)
            Text("$").font(T.mono).foregroundStyle(P.ink2).accessibilityHidden(true)
            Group {
                if isStatic {
                    OBFieldLook(text: value == nil ? "0.00" : shown, placeholder: value == nil, mono: true)
                } else {
                    TextField("0.00", text: Binding(get: { draft ?? shown }, set: { draft = $0 }))
                        .font(T.mono).textFieldStyle(.roundedBorder).labelsHidden().onSubmit(commit)
                }
            }
            .frame(width: 80).obControl(L("\(label), in dollars"), hint: hint)
            if let d = draft, Self.amount(d) != value {
                Button("Save", action: commit).disabled(Self.amount(d) == nil)
                    .obControl(L("Save \(label.lowercased())"), hint: L("Keeps the new amount"))
            }
        }
    }
}

/// Ollama: is it here, which models it has, which one fits this Mac, and a
/// download that starts only after the size was shown.
struct OllamaSection: View {
    @ObservedObject var state: AppState
    let route: AIRoute
    @ViewState var asking: OllamaSuggestion?
    @Environment(\.onboardingStatic) var isStatic

    var ai: AISettings { state.ai }
    var answer: ProvidersChecked? { ai.checked["ollama"] }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let a = answer {
                Text(a.message).font(T.callout).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true).obLabel(a.message)
                let models = a.models ?? []
                ForEach(models, id: \.name) { m in modelRow(m) }
                if models.contains(where: { !$0.vision }) {
                    Text(Self.blind).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
                }
                if a.status != "ok", let url = URL(string: "https://ollama.com/download") {
                    WebLink(title: L("Get Ollama"), url: url)
                        .obControl(L("Get Ollama"), hint: L("Opens ollama.com in your browser. Install it, open it, then press Look again."))
                }
                if let s = a.suggested, !s.installed, !ai.busy { suggestion(s) }
            } else {
                Text(ai.checking.contains("ollama") ? L("Looking for Ollama on this Mac") : L("Not checked yet"))
                    .font(T.callout).foregroundStyle(P.ink2)
            }
            if let d = ai.download { progress(d) }
            Button("Look again") { ai.check("ollama") }.buttonStyle(LinkButton(color: P.canopy))
                .disabled(ai.checking.contains("ollama"))
                .obControl(L("Look for Ollama again"), hint: L("Looks only on this Mac"))
        }
        .onAppear { if answer == nil, !isStatic { ai.check("ollama") } }
    }

    static var blind: String { L("Open PA works from a picture of your screen, so a model that can't see pictures can't be used. Pick one that can, such as qwen3-vl.") }

    func modelRow(_ m: OllamaModel) -> some View {
        let picked = route.model == m.name
        let detail = Self.gb(m.size_gb) + (m.fits ? "" : ", " + L("too big for this Mac's memory")) + (m.vision ? "" : ", " + L("can't see pictures"))
        return Button { ai.set(ProvidersSet(id: "ollama", model: m.name)) } label: {
            HStack(spacing: 8) {
                Image(systemName: picked ? "largecircle.fill.circle" : "circle").foregroundStyle(picked ? P.canopy : P.ink3)
                Text(m.name).font(T.mono).foregroundStyle(P.ink).lineLimit(1)
                Spacer()
                Text(detail).font(T.caption).foregroundStyle(P.ink2)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(!m.vision)
        .obControl(m.name, hint: m.vision ? L("Use this model. \(detail)") : Self.blind, value: picked ? L("Selected") : L("Not selected"))
    }

    @ViewBuilder func suggestion(_ s: OllamaSuggestion) -> some View {
        if asking?.name == s.name {
            VStack(alignment: .leading, spacing: 6) {
                Text("Download \(s.name)? It is \(Self.gb(s.size_gb)) and stays on this Mac until you delete it in Ollama.")
                    .font(T.body).foregroundStyle(P.ink).fixedSize(horizontal: false, vertical: true)
                HStack {
                    Button("Download \(Self.gb(s.size_gb))") {
                        ai.startDownload(s.name, gb: s.size_gb)
                        asking = nil
                    }
                    .buttonStyle(PrimaryButton())
                    .obControl(L("Download \(s.name), \(Self.gb(s.size_gb))"), hint: L("You can cancel while it runs"))
                    Button("Not now") { asking = nil }.buttonStyle(SecondaryButton())
                        .obControl(L("Not now"), hint: L("Downloads nothing"))
                }
            }
        } else {
            Button("Download \(s.name) (\(Self.gb(s.size_gb)))") { asking = s }.buttonStyle(SecondaryButton())
                .obControl(L("Download \(s.name), \(Self.gb(s.size_gb))"), hint: L("Asks once more before it starts"))
        }
    }

    @ViewBuilder func progress(_ d: OllamaProgress) -> some View {
        if d.running {
            let percent = d.share.map { "\(Int(($0 * 100).rounded()))%" }
            VStack(alignment: .leading, spacing: 4) {
                HStack {
                    Text("Downloading \(d.model)").font(T.label).foregroundStyle(P.ink)
                    Spacer()
                    if let percent { Text(percent).font(T.mono.monospacedDigit()).foregroundStyle(P.ink2) }
                    Button("Cancel") { ai.cancelDownload() }.buttonStyle(LinkButton(color: P.canopy))
                        .obControl(L("Cancel the download"), hint: L("Stops downloading \(d.model)"))
                }
                AIBar(share: d.share ?? 0)
                Text(d.doing).font(T.caption).foregroundStyle(P.ink2).lineLimit(1)
            }
            .accessibilityElement(children: .contain)
            .accessibilityValue(percent ?? d.doing)
        } else if d.state == "failed" {
            Label(d.doing, systemImage: "exclamationmark.triangle.fill").font(T.callout).foregroundStyle(P.ink)
                .fixedSize(horizontal: false, vertical: true).obLabel(d.doing)
        } else if d.state == "cancelled" {
            Text("Download cancelled.").font(T.callout).foregroundStyle(P.ink2)
        }
    }

    static func gb(_ v: Double) -> String { String(format: v < 10 ? "%.1f GB" : "%.0f GB", v) }
}

/// A plain progress bar (SwiftUI only, so it renders to a picture too).
struct AIBar: View {
    let share: Double
    var body: some View {
        GeometryReader { g in
            ZStack(alignment: .leading) {
                Capsule().fill(P.surfaceSunken)
                Capsule().fill(P.canopy).frame(width: g.size.width * min(1, max(0, share)))
            }
        }
        .frame(height: 6)
        .accessibilityHidden(true)
    }
}
