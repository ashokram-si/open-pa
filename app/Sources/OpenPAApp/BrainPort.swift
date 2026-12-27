import Darwin
import Foundation

/// Which program listens on a port of this Mac, as macOS says, never as the
/// program says.
enum BrainPort {
    /// The listener's process and start time (a process number alone is used
    /// again). nil when macOS does not show it to us (another user's program),
    /// when several listen there, or for a name such as localhost, which can
    /// mean two addresses.
    static func program(at url: URL) -> String? {
        guard let host = url.host, host == "127.0.0.1" || host == "::1" || host == "[::1]" else { return nil }
        let port = url.port ?? 8765
        var pids = [pid_t](repeating: 0, count: Int(proc_listallpids(nil, 0)) + 64)
        let n = proc_listallpids(&pids, Int32(pids.count * MemoryLayout<pid_t>.stride))
        guard n > 0 else { return nil }
        let found = pids.prefix(Int(n)).filter { $0 > 0 && listens($0, port) }
        guard found.count == 1, let pid = found.first else { return nil }
        var info = proc_bsdinfo()
        let size = Int32(MemoryLayout<proc_bsdinfo>.stride)
        guard proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &info, size) == size else { return nil }
        return "pid \(pid) at \(info.pbi_start_tvsec).\(info.pbi_start_tvusec)"
    }

    private static func listens(_ pid: pid_t, _ port: Int) -> Bool {
        let one = MemoryLayout<proc_fdinfo>.stride
        let bytes = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, nil, 0)
        guard bytes > 0 else { return false }
        var fds = [proc_fdinfo](repeating: proc_fdinfo(), count: Int(bytes) / one + 16)
        let got = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, &fds, Int32(fds.count * one))
        guard got > 0 else { return false }
        return fds.prefix(Int(got) / one).contains { fd in
            guard fd.proc_fdtype == UInt32(PROX_FDTYPE_SOCKET) else { return false }
            var s = socket_fdinfo()
            let size = Int32(MemoryLayout<socket_fdinfo>.stride)
            guard proc_pidfdinfo(pid, fd.proc_fd, PROC_PIDFDSOCKETINFO, &s, size) == size,
                  s.psi.soi_kind == Int32(SOCKINFO_TCP) else { return false }
            let tcp = s.psi.soi_proto.pri_tcp
            return tcp.tcpsi_state == Int32(TSI_S_LISTEN)
                && Int(UInt16(bigEndian: UInt16(truncatingIfNeeded: tcp.tcpsi_ini.insi_lport))) == port
        }
    }
}
