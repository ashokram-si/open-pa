import Foundation
import Testing
@testable import OpenPACore

/// freefall 3378: a memory file this version cannot read was replaced by the
/// next request. A copy is kept beside it now.
@Suite struct MemoryKeptTests {
    func folder(_ text: String?) throws -> URL {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("ffmemory-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        if let text { try Data(text.utf8).write(to: dir.appendingPathComponent("memory.json")) }
        return dir
    }

    func kept(_ dir: URL) throws -> [String] {
        try FileManager.default.contentsOfDirectory(atPath: dir.path).filter { $0.hasPrefix("memory.json.kept") }.sorted()
    }

    @Test(arguments: ["{\"version\": 2, \"tasks\": [], \"preferences\": [], \"people\": [\"Ana\"]}", "{ broken", "[]"])
    func aFileThisVersionCannotReadIsKept(text: String) throws {
        let dir = try folder(text)
        let m = MemoryStore(directory: dir)
        #expect(m.contents.isEmpty)
        m.record(task: "I prefer dark mode")
        let names = try kept(dir)
        #expect(names.count == 1)
        let copy = dir.appendingPathComponent(try #require(names.first))
        #expect(try String(contentsOf: copy, encoding: .utf8) == text)
        let mode = try FileManager.default.attributesOfItem(atPath: copy.path)[.posixPermissions] as? NSNumber
        #expect(mode?.intValue == 0o600)
        #expect(MemoryStore(directory: dir).contents.tasks.count == 1)
        m.record(task: "open notes")
        #expect(try kept(dir).count == 1)
        // Clear memory leaves nothing behind.
        try m.clear()
        #expect(try kept(dir).isEmpty && !m.hasFile)
    }

    /// Another Open PA wrote the file after this one started.
    @Test func aFileThatBecomesUnreadableLaterIsKeptToo() throws {
        let dir = try folder(nil)
        let m = MemoryStore(directory: dir)
        m.record(task: "open notes")
        #expect(try kept(dir).isEmpty)
        try Data("{\"version\": 9}".utf8).write(to: m.url)
        m.record(task: "open mail")
        #expect(try kept(dir).count == 1)
    }

    @Test func anOrdinaryFileIsNotCopied() throws {
        let dir = try folder(nil)
        MemoryStore(directory: dir).record(task: "open notes")
        let m = MemoryStore(directory: dir)
        #expect(m.contents.tasks.count == 1)
        m.record(task: "open mail")
        #expect(try kept(dir).isEmpty)
    }
}
