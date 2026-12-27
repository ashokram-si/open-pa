import AppKit
import OpenPACore

/// Reads the target app's element table (`ax.elements`) with the same walk
/// `ax.query` uses (`AXSearch`), and re-reads one element before acting.
///
/// Privacy: only the app the capture is bound to (pid plus start time) is
/// read, never another app; password fields are listed by role and frame
/// only and nothing under them is read; elements whose top-left is not on the frame are skipped.
public enum ElementReader {
    /// Roles the model acts on directly (listed first).
    static let actionable: Set<String> = AXNode.textRoles.union(AXNode.pressRoles).union(["AXCell", "AXRow", "AXSecureTextField"])

    static let snapshotAttributes = [kAXRoleAttribute, kAXPositionAttribute, kAXSizeAttribute, kAXTitleAttribute,
                                     kAXDescriptionAttribute, "AXPlaceholderValue", kAXIdentifierAttribute, kAXEnabledAttribute]

    /// What an element is now, in one batched read (no value: typing into a
    /// field does not make it stale).
    public static func snapshot(_ n: AXNode) -> ElementSnapshot? {
        snapshot(values: n.attrs(snapshotAttributes), pid: n.pid)
    }

    static func snapshot(values v: [CFTypeRef?], pid: pid_t) -> ElementSnapshot? {
        let role = AXNode.text(v[0]) ?? ""
        guard !role.isEmpty, let f = AXNode.rect(position: v[1], size: v[2]) else { return nil }  // gone, or not on screen
        let name = (3...6).map { AXNode.text(v[$0]) ?? "" }.joined(separator: "\u{1F}")
        return ElementSnapshot(role: role, name: name, frame: [Double(f.minX), Double(f.minY), Double(f.width), Double(f.height)],
                               enabled: (v[7] as? Bool) ?? true, pid: pid)
    }

    /// The numbered table for one frame: actionable and enabled first, at most `limit`.
    public static func table(of app: NSRunningApplication?, mapping: Mapping?, limit: Int = ElementOrdering.defaultLimit)
        -> (entries: [ElementEntry<AXNode>], truncated: Bool)
    {
        let (_, found) = AXSearch.collect(of: app, mapping: mapping, limit: limit * 3, maxNodes: 4000)
        let entries: [ElementEntry<AXNode>] = found.compactMap { node, info in
            guard let snap = snapshot(node) else { return nil }
            return ElementEntry(info: info, actionable: actionable.contains(info.role), snapshot: snap, ref: node)
        }
        let (numbered, cut) = ElementOrdering.numbered(entries, limit: limit)
        return (numbered, cut || found.count >= limit * 3)
    }

    /// How long one read of the app in front may take: the brain waits 0.3 s
    /// for a table before it plans without one.
    static let frontBudget = 0.25

    /// The table of the app in front on a shared screen: only what the
    /// picture shows too (`FrontWindows`).
    static func frontTable(of app: NSRunningApplication?, mapping: Mapping, hidesPasswordManagers: Bool,
                           limit: Int = ElementOrdering.defaultLimit)
        -> (entries: [ElementEntry<AXNode>], truncated: Bool)
    {
        guard let app else { return ([], false) }
        let until = Date().addingTimeInterval(frontBudget)
        let (_, found) = AXSearch.collect(of: app, mapping: mapping, limit: limit * 3, maxNodes: 4000, until: until)
        // Read after the elements: a window that opened meanwhile counts.
        let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
        let bundle = app.bundleIdentifier
        let d = mapping.display
        let entries: [ElementEntry<AXNode>] = found.compactMap { node, info in
            let a = mapping.toGlobal(Double(info.x), Double(info.y))
            let b = mapping.toGlobal(Double(info.x + info.w), Double(info.y + info.h))
            guard FrontWindows.shows(CGRect(x: a.x, y: a.y, width: b.x - a.x, height: b.y - a.y), of: app.processIdentifier,
                                     in: windows, display: CGRect(x: d.x, y: d.y, width: d.widthPt, height: d.heightPt),
                                     hidden: { w in
                                         hidesPasswordManagers && PasswordManagers.matches(
                                             bundleID: bundle, appName: w[kCGWindowOwnerName as String] as? String,
                                             title: w[kCGWindowName as String] as? String)
                                     }),
                  let snap = snapshot(node) else { return nil }
            return ElementEntry(info: info, actionable: actionable.contains(info.role), snapshot: snap, ref: node)
        }
        let (numbered, cut) = ElementOrdering.numbered(entries, limit: limit)
        return (numbered, cut || found.count >= limit * 3 || Date() >= until)
    }
}
