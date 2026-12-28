import Foundation
import Testing

@testable import OpenPAApp

@Test func theWeekCountsEachTaskOnItsOwnDay() throws {
    let cal = Calendar.current
    let now = try #require(cal.date(from: DateComponents(year: 2026, month: 12, day: 28, hour: 9)))
    func task(_ daysAgo: Int, hour: Int = 0, _ state: String, asks: Bool? = nil) throws -> TaskRecord {
        let day = try #require(cal.date(byAdding: .day, value: -daysAgo, to: cal.startOfDay(for: now)))
        return TaskRecord(id: UUID().uuidString, title: "x", state: state, started: try #require(cal.date(byAdding: .hour, value: hour, to: day)), mode: "guide", needsAnswer: asks)
    }
    let days = WeekView.week([
        try task(0, "done"), try task(0, hour: 8, "stopped"), try task(0, "done", asks: true),
        try task(6, "done"), try task(6, hour: 23, "done"), try task(7, hour: 23, "done"),
    ], now: now)
    #expect(days.count == 7)
    #expect(days.map(\.total) == [2, 0, 0, 0, 0, 0, 3])  // the eighth day back is left out
    #expect(days[6].done == 1 && days[6].stopped == 1 && days[6].other == 1)
    #expect(WeekView.says(days[6]).hasSuffix("3 tasks, 1 done, 1 stopped, 1 other"))
}
