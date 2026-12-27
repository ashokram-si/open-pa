import Darwin
import Foundation

/// Runs a short status command and keeps at most `limit` bytes of its output.
///
/// The CLI starts in a process group of its own (posix_spawn with
/// POSIX_SPAWN_SETPGROUP), so a timeout stops the whole group: a child it
/// left behind is stopped too, as `run_status` does in src/openpa/accounts.py.
/// No other descriptor of this app reaches it (POSIX_SPAWN_CLOEXEC_DEFAULT).
public enum CLIProbe {
    public struct Result: Equatable, Sendable {
        public var exitCode: Int32
        public var output: String
    }

    /// nil when it could not start or ran past `timeout` (its whole process
    /// group is then stopped). `onStart` gets the process id (tests).
    public static func run(_ executable: String, _ arguments: [String], environment: [String: String],
                           directory: String, timeout: TimeInterval, limit: Int = 64 * 1024,
                           onStart: (pid_t) -> Void = { _ in }) -> Result? {
        var fds: [Int32] = [-1, -1]
        guard pipe(&fds) == 0 else { return nil }
        let (readEnd, writeEnd) = (fds[0], fds[1])

        var actions: posix_spawn_file_actions_t?
        posix_spawn_file_actions_init(&actions)
        defer { posix_spawn_file_actions_destroy(&actions) }
        posix_spawn_file_actions_addopen(&actions, 0, "/dev/null", O_RDONLY, 0)
        posix_spawn_file_actions_adddup2(&actions, writeEnd, 1)
        posix_spawn_file_actions_adddup2(&actions, writeEnd, 2)
        posix_spawn_file_actions_addchdir_np(&actions, directory)

        var attr: posix_spawnattr_t?
        posix_spawnattr_init(&attr)
        defer { posix_spawnattr_destroy(&attr) }
        posix_spawnattr_setpgroup(&attr, 0)  // a new group led by the CLI
        var none = sigset_t(), all = sigset_t()
        sigemptyset(&none)
        sigfillset(&all)
        posix_spawnattr_setsigmask(&attr, &none)
        posix_spawnattr_setsigdefault(&attr, &all)
        posix_spawnattr_setflags(&attr, Int16(POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_SETSIGMASK
                                                | POSIX_SPAWN_SETSIGDEF | POSIX_SPAWN_CLOEXEC_DEFAULT))

        let argv = ([executable] + arguments).map { strdup($0) } + [nil]
        let envp = environment.map { strdup("\($0.key)=\($0.value)") } + [nil]
        defer { (argv + envp).forEach { free($0) } }
        var pid: pid_t = 0
        let spawned = posix_spawn(&pid, executable, &actions, &attr, argv, envp)
        close(writeEnd)
        guard spawned == 0 else {
            close(readEnd)
            return nil
        }
        onStart(pid)

        // Read until EOF (every holder of the pipe gone), and wait for the exit, on their own threads.
        let lock = NSLock()
        var buffer = Data()
        let eof = DispatchSemaphore(value: 0), ended = DispatchSemaphore(value: 0)
        var status: Int32 = 0
        Thread.detachNewThread {
            var chunk = [UInt8](repeating: 0, count: 4096)
            while true {
                let n = read(readEnd, &chunk, chunk.count)
                if n > 0 {
                    lock.lock()
                    if buffer.count < limit { buffer.append(contentsOf: chunk[0..<min(n, limit - buffer.count)]) }
                    lock.unlock()
                } else if n < 0 && errno == EINTR {
                    continue
                } else {
                    break
                }
            }
            close(readEnd)
            eof.signal()
        }
        Thread.detachNewThread {
            var s: Int32 = 0
            while waitpid(pid, &s, 0) == -1 && errno == EINTR {}
            lock.lock()
            status = s
            lock.unlock()
            ended.signal()
        }

        if ended.wait(timeout: .now() + timeout) == .timedOut {
            stopGroup(pid, waitingFor: ended)
            _ = eof.wait(timeout: .now() + 1)
            return nil
        }
        // Exited. A child it left behind may still hold the pipe: give it a
        // moment, then stop the group so nothing stays running.
        if eof.wait(timeout: .now() + 0.3) == .timedOut {
            killpg(pid, SIGKILL)
            _ = eof.wait(timeout: .now() + 1)
        }
        lock.lock()
        defer { lock.unlock() }
        let exited = status & 0x7f == 0
        return Result(exitCode: exited ? (status >> 8) & 0xff : 128 + (status & 0x7f),
                      output: String(decoding: buffer, as: UTF8.self))
    }

    /// SIGKILL to the whole group while its leader is not reaped yet (so the
    /// group id cannot belong to anything else), then wait for the leader.
    static func stopGroup(_ pid: pid_t, waitingFor ended: DispatchSemaphore) {
        if killpg(pid, SIGKILL) != 0 { kill(pid, SIGKILL) }
        _ = ended.wait(timeout: .now() + 1)
    }
}
