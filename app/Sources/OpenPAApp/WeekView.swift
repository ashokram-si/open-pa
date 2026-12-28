import OpenPAClient
import SwiftUI

/// The last seven days at a glance, today last. A day is a button: it shows
/// only that day. The Windows app has the same one (WeekView.vue).
struct WeekView: View {
    struct Day: Equatable, Identifiable {
        var start: Date
        var done = 0
        var stopped = 0
        /// Running, waiting, or ended on a question.
        var other = 0
        var total: Int { done + stopped + other }
        var id: Date { start }
    }

    let days: [Day]
    @Binding var day: Date?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ViewState private var risen = false
    @ViewState private var over: Date?

    static func week(_ tasks: [TaskRecord], now: Date = Date(), calendar: Calendar = .current) -> [Day] {
        let today = calendar.startOfDay(for: now)
        var days = (0..<7).compactMap { calendar.date(byAdding: .day, value: $0 - 6, to: today) }.map { Day(start: $0) }
        for t in tasks {
            let start = calendar.startOfDay(for: t.started)
            guard let i = days.firstIndex(where: { $0.start == start }) else { continue }
            switch t.historyStatus.glyph {
            case .done: days[i].done += 1
            case .failed: days[i].stopped += 1
            default: days[i].other += 1
            }
        }
        return days
    }

    static func says(_ d: Day) -> String {
        "\(d.start.formatted(.dateTime.weekday(.wide))): \(d.total) \(d.total == 1 ? "task" : "tasks"), \(d.done) done, \(d.stopped) stopped, \(d.other) other"
    }

    var body: some View {
        let most = max(1, days.map(\.total).max() ?? 1)
        VStack(alignment: .leading, spacing: 6) {
            Text("Last 7 days").font(T.caption).foregroundStyle(P.ink2)
            HStack(alignment: .bottom, spacing: 3) {
                ForEach(Array(days.enumerated()), id: \.1.id) { i, d in
                    Button { day = day == d.start ? nil : d.start } label: { bar(d, most: most, at: i) }
                        .buttonStyle(.plain)
                        .disabled(d.total == 0)
                        .onHover { over = $0 ? d.start : over == d.start ? nil : over }
                        .help(Self.says(d))
                        .accessibilityLabel(Self.says(d))
                        .accessibilityAddTraits(day == d.start ? .isSelected : [])
                }
            }
        }
        .padding(.horizontal, 10).padding(.vertical, 8)
        .onAppear { risen = true }
    }

    private func bar(_ d: Day, most: Int, at i: Int) -> some View {
        let high: CGFloat = 44
        func part(_ n: Int, _ color: Color) -> some View {
            Rectangle().fill(color).frame(height: high * CGFloat(n) / CGFloat(most))
        }
        return VStack(spacing: 3) {
            VStack(spacing: 0) {
                part(d.other, P.ink3)
                part(d.stopped, P.cutaway)
                part(d.done, P.canopy)
                if d.total == 0 { Rectangle().fill(P.hairline).frame(height: 2) }
            }
            .frame(width: 14)
            .clipShape(RoundedRectangle(cornerRadius: 2))
            .scaleEffect(x: over == d.start && !reduceMotion ? 1.2 : 1, y: risen || reduceMotion ? 1 : 0, anchor: .bottom)
            .animation(reduceMotion ? nil : .spring(response: 0.45, dampingFraction: 0.65).delay(Double(i) * 0.04), value: risen)
            .animation(reduceMotion ? nil : .spring(response: 0.25, dampingFraction: 0.7), value: over)
            .frame(height: high, alignment: .bottom)
            Text(d.start.formatted(.dateTime.weekday(.narrow))).font(.system(size: 9.5)).foregroundStyle(d.total == 0 ? P.ink3 : P.ink2)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 4)
        .background(RoundedRectangle(cornerRadius: 6).fill(day == d.start ? P.canopy.opacity(0.22) : over == d.start ? P.ink3.opacity(0.14) : .clear))
        .contentShape(Rectangle())
    }
}
