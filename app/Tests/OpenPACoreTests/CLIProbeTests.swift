import Foundation
import Testing
@testable import OpenPACore

/// The one status command the app runs (`codex login status`), with fake
/// programs in a throwaway home folder. No real codex is ever run.
@Suite struct CLIProbeTests {
    let root: String
    let bin: String

    init() throws {
        root = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("ffagents-\(UUID().uuidString)")
            .resolvingSymlinksInPath().path
        bin = root + "/.local/bin"
        try FileManager.default.createDirectory(atPath: bin, withIntermediateDirectories: true)
    }

    /// A fake CLI. It is run once first (`--ff-warm`, which exits at once): the
    /// first run of a new file can take seconds while macOS checks it on a busy
    /// machine, which must not count against the deadlines under test.
    func fake(_ name: String, _ script: String) throws {
        let path = bin + "/" + name
        try ("#!/bin/sh\n[ \"$1\" = --ff-warm ] && exit 0\n" + script + "\n").write(toFile: path, atomically: true, encoding: .utf8)
        try FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: path)
        _ = CLIProbe.run(path, ["--ff-warm"], environment: [:], directory: root, timeout: 30)
    }

    /// True once no process has this id (a stopped child is reaped by launchd soon after).
    func gone(_ pidFile: String, within seconds: Double = 8) -> Bool {
        guard let text = try? String(contentsOfFile: pidFile, encoding: .utf8),
              let pid = pid_t(text.trimmingCharacters(in: .whitespacesAndNewlines)) else { return false }
        let end = Date().addingTimeInterval(seconds)
        while Date() < end {
            if kill(pid, 0) != 0 && errno == ESRCH { return true }
            Thread.sleep(forTimeInterval: 0.05)
        }
        return false
    }

    @Test func aTimeoutStopsTheWholeProcessGroup() throws {
        let pidFile = root + "/child.pid"
        try fake("codex", "sleep 30 &\necho $! > \(pidFile)\nwait")
        var leader: pid_t = 0
        let r = CLIProbe.run(bin + "/codex", [], environment: ["PATH": "/usr/bin:/bin"], directory: root, timeout: 1,
                             onStart: { leader = $0 })
        #expect(r == nil)
        #expect(leader > 0 && getpgid(leader) == -1)  // the CLI itself is gone
        #expect(gone(pidFile), "the child the CLI left behind is still running")
    }

    @Test func aChildLeftBehindAfterANormalExitIsStoppedToo() throws {
        let pidFile = root + "/child.pid"
        try fake("codex", "sleep 30 &\necho $! > \(pidFile)\necho 'Logged in using ChatGPT'\nexit 0")
        let start = Date()
        let r = CLIProbe.run(bin + "/codex", ["login", "status"], environment: ["PATH": "/usr/bin:/bin"],
                             directory: root, timeout: 5)
        #expect(r?.exitCode == 0)
        #expect(r?.output.contains("Logged in using ChatGPT") == true)
        #expect(Date().timeIntervalSince(start) < 3)
        #expect(gone(pidFile))
    }

    @Test func exitCodesAndOutputComeBack() throws {
        try fake("agy", "echo out; echo err >&2; exit 7")
        let r = CLIProbe.run(bin + "/agy", [], environment: [:], directory: root, timeout: 5)
        #expect(r?.exitCode == 7)
        #expect(r?.output.contains("out") == true && r?.output.contains("err") == true)
        #expect(CLIProbe.run(root + "/missing", [], environment: [:], directory: root, timeout: 1) == nil)
    }

    /// OPA-ai-13: on hold until Anthropic confirms it, so no source file may
    /// name the Claude command line as a program to look for or run.
    @Test func theClaudeCLIIsNeverStarted() throws {
        let sources = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().appendingPathComponent("Sources")
        let files = try #require(FileManager.default.enumerator(at: sources, includingPropertiesForKeys: nil))
        var seen = 0
        for case let f as URL in files where f.pathExtension == "swift" {
            seen += 1
            for line in try String(contentsOf: f, encoding: .utf8).split(separator: "\n") where line.contains("claude\"") {
                // The one allowed line maps a brain spec's vendor to its company's name.
                #expect(line.contains("return \"Anthropic\""), "\(f.lastPathComponent): \(line)")
            }
        }
        #expect(seen > 50)
    }
}
