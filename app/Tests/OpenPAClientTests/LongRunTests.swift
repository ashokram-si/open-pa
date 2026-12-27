import Foundation
import Testing
@testable import OpenPAClient
@testable import OpenPACore

/// X06: many steps in a row leave nothing behind in the Mac client. Simulated:
/// dry-run, no screen, no network. A real day is in docs/device-checks.md.
@Suite(.serialized) struct LongRunTests {
    static func memoryMB() -> Double {
        var info = task_vm_info_data_t()
        var n = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
        let ok = withUnsafeMutablePointer(to: &info) {
            $0.withMemoryRebound(to: integer_t.self, capacity: Int(n)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &n) }
        }
        return ok == KERN_SUCCESS ? Double(info.phys_footprint) / 1_048_576 : 0
    }

    /// Everything the session keeps in a list, by name.
    static func lists(_ s: ClientSession) -> [String: Int] {
        var out: [String: Int] = [:]
        for case let (name?, value) in Mirror(reflecting: s).children {
            let m = Mirror(reflecting: value)
            if m.displayStyle == .collection || m.displayStyle == .dictionary || m.displayStyle == .set { out[name] = m.children.count }
        }
        return out
    }

    @MainActor @Test func thousandsOfStepsLeaveNothingBehind() async throws {
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        cfg.captureEnabled = false
        cfg.inputTap = false
        let s = ClientSession(config: cfg, overlay: nil)
        var answered = 0
        s.connection.sentTap = { if $0.type == EventType.commandResults { answered += 1 } }
        func steps(_ n: Int) async throws {
            let want = answered + n
            for i in 0..<n {
                let line = ["click 10 10", "type \"some words\"", "press down", "scroll 0 3 at 5 5"][i % 4]
                let cmds = [WireCommand(cmdID: UUID().uuidString, line: line, mode: "dry-run")]
                s.handle(Envelope(type: EventType.commands, ts: 0, data: try JSONValue.from(CommandsEvent(cmds: cmds))))
                if i % 50 == 49 { try await Task.sleep(nanoseconds: 2_000_000) }
            }
            for _ in 0..<2000 where answered < want { try await Task.sleep(nanoseconds: 5_000_000) }
            #expect(answered == want)
        }
        try await steps(200)
        let lists = Self.lists(s)
        // The memory is the whole process's, and other suites run beside this
        // one: they add to it or free it in some rounds. A leak grows in all of
        // them, so the middle one counts. It is exact when this test runs alone.
        var grown: [Double] = []
        for _ in 0..<5 {
            let before = Self.memoryMB()
            try await steps(1000)
            grown.append(Self.memoryMB() - before)
        }
        let then = Self.lists(s)
        print("5 rounds of 1000 steps, simulated: grown by \(grown) MB, lists \(then)")
        #expect(grown.sorted()[2] < 3)
        for (name, n) in then where n > 0 { #expect(n <= max(lists[name] ?? 0, 256), "\(name) keeps growing") }
        s.close()
    }
}
