import OpenPAClient
import OpenPACore
import SwiftUI

/// After a task in Private mode: keep its steps, to run them again without an AI planning them.
struct RoutineOffer: View {
    @ObservedObject var state: AppState
    let plan: RoutinePlan
    @ViewState private var name = ""
    @ViewState private var open = false
    @ViewState private var problem: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Button(open ? "Save these steps as a routine" : "Save as a routine") { open = true }
                    .buttonStyle(LinkButton(color: P.canopy)).disabled(open)
                Spacer()
                Button("Not now") { state.routineOffer = nil }.buttonStyle(LinkButton()).accessibilityLabel("Don't save a routine")
            }
            if open {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(RoutineRules.steps(plan).enumerated()), id: \.offset) { n, step in
                        Text("\(n + 1). \(step)").font(T.callout).foregroundStyle(P.ink2)
                    }
                }
                HStack {
                    TextField("Name", text: $name, prompt: Text("weekly report")).textFieldStyle(.roundedBorder).onSubmit(save)
                    Button("Save", action: save).buttonStyle(PaperButton(strong: true)).accessibilityLabel("Save the routine")
                }
                Text(problem ?? L("Say or type \u{201C}run\u{201D} and the name. It works in \(plan.target), and risky steps still ask."))
                    .font(T.caption).foregroundStyle(problem == nil ? P.ink2 : P.cutaway).fixedSize(horizontal: false, vertical: true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .contain)
    }

    private func save() { problem = state.saveRoutine(name: name) }
}

/// Settings > Routines.
struct RoutinesPane: View {
    @ObservedObject var state: AppState
    @ViewState private var deleting: SavedRoutine?

    static var empty: String { L("None yet. Turn on Private mode for one app, run a task there, then choose Save as a routine under the result.") }
    static var timed: String { L("At its time a routine runs only while you are signed in with the screen unlocked, in Background mode and in Private mode for its app. It stops at the first question. A missed time is skipped, never made up later.") }

    var body: some View {
        Form {
            Section(header: FormHeader(L("Your routines"))) {
                if state.routines.isEmpty { Text(Self.empty).font(T.callout).foregroundStyle(P.ink2) }
                ForEach(state.routines) { row($0) }
            }
            Section(header: FormHeader(L("At a set time"))) { Text(Self.timed).font(T.callout).foregroundStyle(P.ink2) }
        }
        .confirmationDialog("Delete \u{201C}\(deleting?.name ?? "")\u{201D}?", isPresented: Binding(get: { deleting != nil }, set: { if !$0 { deleting = nil } })) {
            Button("Delete", role: .destructive) {
                state.routines.removeAll { $0.name == deleting?.name }
                deleting = nil
            }
        }
    }

    private func row(_ r: SavedRoutine) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(r.name).font(T.headline)
                    Text("In \(r.plan.target), steps: \(r.plan.steps.count)").font(T.callout).foregroundStyle(P.ink2)
                }
                Spacer()
                Button("Run") { state.run(r) }.accessibilityLabel("Run \(r.name)")
                Button("Delete") { deleting = r }.accessibilityLabel("Delete \(r.name)")
            }
            HStack {
                Toggle("Every day at", isOn: Binding(get: { r.minute != nil }, set: { state.setTime($0 ? 9 * 60 : nil, for: r.name) }))
                    .accessibilityLabel("Run \(r.name) every day at a set time")
                if let m = r.minute {
                    DatePicker("Time", selection: Binding(get: { Self.date(m) }, set: { state.setTime(Self.minute($0), for: r.name) }),
                               displayedComponents: .hourAndMinute)
                        .labelsHidden().accessibilityLabel("Time for \(r.name)")
                }
            }
            if let note = r.note { Text(note).font(T.caption).foregroundStyle(P.ink2) }
        }
    }

    static func date(_ minute: Int) -> Date {
        Calendar.current.date(bySettingHour: minute / 60, minute: minute % 60, second: 0, of: Date()) ?? Date()
    }

    static func minute(_ date: Date) -> Int {
        let c = Calendar.current.dateComponents([.hour, .minute], from: date)
        return (c.hour ?? 0) * 60 + (c.minute ?? 0)
    }
}
