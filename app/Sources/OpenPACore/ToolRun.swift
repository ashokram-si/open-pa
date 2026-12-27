import Foundation

/// Follows a short tool to its end. It is over when it has exited, whoever
/// still holds its output: a program it left behind, or one that was starting
/// at that moment, would otherwise keep a finished download waiting.
///
/// Never `Process.waitUntilExit()`: beside other programs it sometimes sleeps
/// on although the process is gone and `isRunning` is false (Plane OPA-ai-60).
public enum ToolRun {
    /// Output still on its way when the tool exits gets this long, and at most `lastRead` in all.
    static let quiet = 0.2, lastRead = 2.0

    /// Blocks: call it off the main thread, after `run()`. `chunk` gets what
    /// each of `outs` said, by its place in the list. False when `until` came
    /// first; the tool may still run then.
    public static func follow(_ p: Process, _ outs: [Pipe], until: Date? = nil, chunk: (Int, Data) -> Void) -> Bool {
        var open = outs.enumerated().map { ($0.offset, $0.element.fileHandleForReading) }
        var exited: Date?, heard = Date()
        while true {
            let now = Date()
            if exited == nil, !p.isRunning { (exited, heard) = (now, now) }
            if let exited, open.isEmpty || now.timeIntervalSince(heard) > quiet || now.timeIntervalSince(exited) > lastRead { return true }
            if exited == nil, let until, !(now < until) { return false }  // `<` only: see #1167
            if open.isEmpty {
                usleep(20_000)
                continue
            }
            var fds = open.map { pollfd(fd: $0.1.fileDescriptor, events: Int16(POLLIN), revents: 0) }
            guard poll(&fds, nfds_t(fds.count), 50) > 0 else { continue }
            var ended: Set<Int> = []
            for ((i, h), fd) in zip(open, fds) where fd.revents != 0 {
                switch PipeRead.next(h) {
                case .data(let d): heard = Date(); chunk(i, d)
                case .end: ended.insert(i)
                case .notYet: break
                }
            }
            open.removeAll { ended.contains($0.0) }
        }
    }

    /// After `terminate()`: true once it is gone.
    public static func ends(_ p: Process, within seconds: Double) -> Bool {
        let end = Date().addingTimeInterval(seconds)
        while p.isRunning, Date() < end { usleep(20_000) }
        return !p.isRunning
    }
}
