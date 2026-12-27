import Foundation
import Testing
@testable import OpenPACore

/// A tool that is done is done, whoever still holds its output (OPA-ai-60).
@Suite struct ToolRunTests {
    /// Leaves a child behind that keeps the output open for 8 s.
    static let leavesAStranger = "printf 'one\\ntwo'; sleep 8 & exit 3"

    func run(_ script: String, until: Date? = nil) throws -> (over: Bool, status: Int32?, out: String, err: String, seconds: Double) {
        let p = Process(), out = Pipe(), err = Pipe()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", script]
        p.standardOutput = out
        p.standardError = err
        var got = [Data(), Data()]
        let start = Date()
        try p.run()
        let over = ToolRun.follow(p, [out, err], until: until) { got[$0].append($1) }
        let seconds = Date().timeIntervalSince(start)
        if !over { p.terminate() }
        return (over, over ? p.terminationStatus : nil, String(decoding: got[0], as: UTF8.self), String(decoding: got[1], as: UTF8.self), seconds)
    }

    @Test func aStrangerHoldingTheOutputDoesNotKeepIt() throws {
        let r = try run(Self.leavesAStranger)
        #expect(r.over && r.status == 3 && r.out == "one\ntwo" && r.seconds < 4)
    }

    @Test func everythingIsReadAlsoMoreThanAPipeHolds() throws {
        let r = try run("head -c 300000 /dev/zero | tr '\\0' a; head -c 200000 /dev/zero | tr '\\0' b >&2")
        #expect(r.over && r.status == 0 && r.out.count == 300_000 && r.err.count == 200_000)
    }

    @Test func aToolThatClosesItsOutputIsStillWaitedFor() throws {
        let r = try run("exec >&- 2>&-; sleep 0.5; exit 4")
        #expect(r.over && r.status == 4 && r.seconds > 0.4)
    }

    @Test func aSlowToolIsFollowedAndALimitIsKept() throws {
        let slow = try run("echo a; sleep 0.6; echo b")
        #expect(slow.over && slow.out == "a\nb\n")
        let late = try run("echo a; sleep 8", until: Date().addingTimeInterval(0.4))
        #expect(!late.over && late.out == "a\n" && late.seconds < 3)
    }

    @Test func theUpdateCheckEndsToo() {
        let r = UpdateCheck.Runner(executable: "/bin/sh", prefix: ["-c", "echo hi; sleep 8 & exit 0"], environment: [:])
        let start = Date()
        #expect(r.run([], timeout: 20) == Data("hi\n".utf8) && Date().timeIntervalSince(start) < 4)
    }

    /// Process.waitUntilExit() now and then never returns although the tool
    /// is gone (about 1 in 1500 beside other programs, macOS 27), and reading
    /// to the end waits for strangers. Nothing in the app may use either.
    @Test func nothingWaitsInTheWaysThatHang() throws {
        let sources = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources")
        let files = try #require(FileManager.default.enumerator(at: sources, includingPropertiesForKeys: nil))
        for case let f as URL in files where f.pathExtension == "swift" {
            for line in try String(contentsOf: f, encoding: .utf8).split(separator: "\n") where !line.trimmingCharacters(in: .whitespaces).hasPrefix("//") {
                #expect(!line.contains(".waitUntilExit()") && !line.contains("readDataToEndOfFile()"), "\(f.lastPathComponent): \(line)")
            }
        }
    }

    /// macOS 27.2 has no `>=` for Date, and an app built with a newer SDK stops
    /// there (#1167). A comparison of times uses `<` only.
    @Test func datesAreComparedWithLessThanOnly() throws {
        let sources = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("Sources")
        let files = try #require(FileManager.default.enumerator(at: sources, includingPropertiesForKeys: nil))
        for case let f as URL in files where f.pathExtension == "swift" {
            for line in try String(contentsOf: f, encoding: .utf8).split(separator: "\n") {
                for bad in ["Date() >=", "Date() <=", "Date() >", "now >= until"] { #expect(!line.contains(bad), "\(f.lastPathComponent): \(line)") }
            }
        }
    }
}
