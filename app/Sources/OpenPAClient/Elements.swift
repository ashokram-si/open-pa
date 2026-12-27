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

    /// A password manager, an app the user added to that list, or System Settings with its passwords open.
    static func isVault(_ app: NSRunningApplication?) -> Bool {
        guard let app else { return false }
        func matches(_ title: String?) -> Bool {
            PasswordManagers.matches(bundleID: app.bundleIdentifier, appName: app.localizedName, title: title)
        }
        guard app.bundleIdentifier == PasswordManagers.settingsBundle else { return matches(nil) || isPart(app.processIdentifier) }
        return AXNode.application(pid: app.processIdentifier).allWindows.contains { matches($0.title) }
    }

    /// A program of an app on the list: a helper inside it, or its file dialog.
    static func isPart(_ pid: pid_t) -> Bool {
        PasswordManagers.isPart(path: SecureFieldMask.processPath(pid),
                                bundleID: NSRunningApplication(processIdentifier: pid)?.bundleIdentifier) {
            guard let front = Apps.frontmost, front.processIdentifier != pid else { return false }
            return isVault(front)
        }
    }

    /// How long one read of the app in front may take: the brain waits 0.3 s
    /// for a table before it plans without one.
    static let frontBudget = 0.25

    /// The table of the app in front on a shared screen: only what the
    /// picture shows too (`FrontWindows`). `view`: the screen as that picture
    /// was taken; without one, or with another app in front since, nothing.
    static func frontTable(of app: NSRunningApplication?, mapping: Mapping, view: FrontView?, hidesPasswordManagers: Bool,
                           limit: Int = ElementOrdering.defaultLimit)
        -> (entries: [ElementEntry<AXNode>], truncated: Bool)
    {
        guard let app, let view, view.front == app.processIdentifier else { return ([], false) }
        let pid = app.processIdentifier
        let until = Date().addingTimeInterval(frontBudget)
        let (_, roots, found) = AXSearch.walk(of: app, mapping: mapping, limit: limit * 3, maxNodes: 4000, until: until)
        // Read after the elements: a window that opened meanwhile counts.
        let windows = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
        let bundle = app.bundleIdentifier
        let d = mapping.display
        let display = CGRect(x: d.x, y: d.y, width: d.widthPt, height: d.heightPt)
        let hidden = { (w: [String: Any]) in
            hidesPasswordManagers && PasswordManagers.matches(bundleID: bundle, appName: w[kCGWindowOwnerName as String] as? String,
                                                              title: w[kCGWindowName as String] as? String)
        }
        // On the screen as the picture was taken, and still as it was read.
        let screens = [view.windows, windows].map { list in
            (list, FrontWindows.match(roots.filter { !$0.transient }.map { ($0.frame, $0.title) }, of: pid, in: list))
        }
        let root = AXNode.application(pid: pid), dock = DockProcess.pid()
        let entries: [ElementEntry<AXNode>] = found.compactMap { e in
            guard Date() < until.addingTimeInterval(0.1) else { return nil }
            var info = e.info
            let secure = info.role == "AXSecureTextField", from = roots[e.root]
            var seen = e.frame, ask = e.loose, covered = false
            for (list, own) in screens {
                let place = FrontWindows.Place(box: from.frame, window: from.transient ? nil : own[e.root], transient: from.transient, clip: e.clip)
                guard let part = FrontWindows.visible(e.frame, of: pid, at: place, in: list, display: display,
                                                      masks: secure ? [] : view.masks,
                                                      listed: Set(own.compactMap { $0 }), dock: dock, hidden: hidden) else { return nil }
                seen = seen.intersection(part.rect)
                ask = ask || part.ask
                covered = covered || part.covered
            }
            AXUIElementSetMessagingTimeout(e.node.element, 0.1)
            defer { AXUIElementSetMessagingTimeout(e.node.element, 0) }
            let centre = CGPoint(x: e.frame.midX, y: e.frame.midY)
            if ask, !isOnTop(e.node, at: centre, in: root) { return nil }
            // Behind a cover the app would still say yes; the system would not.
            if covered, !isOnTop(e.node, at: centre, in: .systemWide) { return nil }
            info.title = info.title.map { FrontWindows.name($0, seen: seen) }
            info.label = info.label.map { FrontWindows.name($0, seen: seen) }
            info.placeholder = info.placeholder.map { FrontWindows.name($0, seen: seen) }
            info.help = info.help.map { FrontWindows.name($0, seen: seen) }
            let editable = AXNode.textRoles.contains(info.role)
            let range = editable && !e.value.isEmpty ? visibleRange(e.node) : nil
            info.value = FrontWindows.value(e.value, frame: e.frame, seen: seen, editable: editable, range: range).nilIfEmpty
            if info.role == "AXStaticText" {
                // Its name is the text itself, not a control's name.
                info.title = info.title.map { FrontWindows.value($0, frame: e.frame, seen: seen, editable: false, range: nil) }?.nilIfEmpty
                info.label = info.label.map { FrontWindows.value($0, frame: e.frame, seen: seen, editable: false, range: nil) }?.nilIfEmpty
            }
            if info.role == "AXStaticText", info.title == nil, info.label == nil, info.value == nil { return nil }
            guard let snap = snapshot(e.node) else { return nil }
            return ElementEntry(info: info, actionable: actionable.contains(info.role), snapshot: snap, ref: e.node)
        }
        let (numbered, cut) = ElementOrdering.numbered(entries, limit: limit)
        return (numbered, cut || found.count >= limit * 3 || !(Date() < until))  // `<` only: see #1167
    }

    /// The characters a text field says are visible (`AXVisibleCharacterRange`).
    static func visibleRange(_ n: AXNode) -> NSRange? {
        guard let v = n.attr(kAXVisibleCharacterRangeAttribute), CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
        var r = CFRange()
        guard AXValueGetValue(v as! AXValue, .cfRange, &r), r.location >= 0, r.length >= 0 else { return nil }
        return NSRange(location: r.location, length: r.length)
    }

    /// `app` (or the system) says this element, or something in it, is at `p`.
    static func isOnTop(_ n: AXNode, at p: CGPoint, in app: AXNode) -> Bool {
        AXUIElementSetMessagingTimeout(app.element, 0.1)
        var hit = AXSearch.timed(app.element(at: p))
        for _ in 0..<8 {
            guard let h = hit else { return false }
            if CFEqual(h.element, n.element) { return true }
            hit = AXSearch.timed(h.parent)
        }
        return false
    }
}
