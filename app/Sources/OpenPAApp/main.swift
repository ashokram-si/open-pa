import AppKit
import Carbon
import Combine
import OpenPAClient
import OpenPACore
import SwiftUI
import UniformTypeIdentifiers

// Open PA: menu-bar app. The pointer lives on screen; this shell is the quiet
// utility around it (popover, onboarding, settings, history).
//
//   OpenPA.app                      normal launch
//   OpenPAApp --shot popover|onboarding|settings|history [--theme light|dark] [--frame-file PATH]
//                                     render one window with sample data for screenshots
//                                     (no brain connection, no microphone, no prompts)
//   Open PA --self-test DIR          onboarding to a dry run without an AI, with the
//                                     app's own brain, settings isolated (see SelfTest.swift)
//   OpenPAApp --render-onboarding DIR
//                                     every onboarding screen to PNG (ImageRenderer, light
//                                     and dark); needs no visible screen

final class AppDelegate: NSObject, NSApplicationDelegate, NSPopoverDelegate {
    let state = AppState.shared
    var statusItem: NSStatusItem?
    let popover = NSPopover()
    var windows: [String: NSWindow] = [:]
    var hotkey: Hotkey?
    var stopHotkey: Hotkey?
    var openHotkey: Hotkey?
    var undoHotkey: Hotkey?
    var dictateHotkey: Hotkey?
    /// The command box as a floating window, when the menu-bar icon cannot hold the popover.
    var commandPanel: NSPanel?
    /// Notes each app other than Open PA that becomes active (AppState.appActivated).
    var activationWatch: NSObjectProtocol?
    private var indicatorObserver: AnyCancellable?
    private var questionWatch: AnyCancellable?  // a question on screen, for the notification
    /// Built-in updates (design: src/openpa/update.py): nothing is asked until the user clicks
    /// "Check for Updates…" or turns on the daily check.
    var updates: UpdateController?
    var newVersions: NewVersionWatch?
    let updateItem = NSMenuItem(title: "Check for Updates…", action: nil, keyEquivalent: "")

    /// An accessory app shows no menu bar, but AppKit still finds the editing shortcuts
    /// (Cmd+V, Cmd+C, Cmd+A, Cmd+Z) through the main menu's key equivalents. Without one,
    /// nothing sends them to the focused field, so a key could not be pasted.
    func installMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        if updates?.enabled == true {
            updateItem.target = updates
            updateItem.action = #selector(UpdateController.menuAction)
            appMenu.addItem(updateItem)
            appMenu.addItem(.separator())
        }
        appMenu.addItem(withTitle: "Quit Open PA", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        main.addItem(appItem)
        let editItem = NSMenuItem()
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit
        main.addItem(editItem)
        NSApp.mainMenu = main
    }

    func applicationDidFinishLaunching(_ n: Notification) {
        // Apps a crashed or killed run asked for their accessibility tree go back first.
        try? FileManager.default.createDirectory(at: UpdateController.profile, withIntermediateDirectories: true)
        SecureFieldMask.manualStateFile = UpdateController.profile.appendingPathComponent("manual-accessibility.json")
        SecureFieldMask.restoreAfterCrash()
        state.watchLock()
        if state.wakeOn { state.updateWake() }
        state.away.center = .system()
        state.away.check()
        state.reminders.center = .system()
        questionWatch = state.overlay.model.$confirm.map { $0 != nil }.removeDuplicates().dropFirst().sink { [weak self] asks in
            if asks { self?.state.questionShown() } else { self?.state.questionOver() }
        }
        let u = UpdateController(state: state)
        u.changed = { [weak self] in self?.refreshUpdateItem() }
        state.openUpdate = { [weak self, weak u] in
            self?.popover.performClose(nil)
            u?.menuAction()
        }
        updates = u
        installMenu()
        u.start()
        newVersions = NewVersionWatch(state: state, current: u.current) { [weak u] in u?.runner() }
        newVersions?.start()
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        item.button?.image = StatusIcon.image(running: false)
        item.button?.target = self
        item.button?.action = #selector(togglePopover)
        item.button?.sendAction(on: [.leftMouseUp, .rightMouseUp])
        item.button?.setAccessibilityLabel("Open PA")
        statusItem = item

        popover.behavior = .transient
        popover.delegate = self

        state.overlay.model.visible = state.showBuddy
        state.overlay.model.followPointer = state.followCursor
        state.overlay.show()
        indicatorObserver = state.$status.combineLatest(state.$live, state.$captureMode, state.$privateApp)
            .combineLatest(state.$label, state.$listening, state.$wakeListening)
            .sink { [weak self] _ in
                // Published emits before the properties are set.
                DispatchQueue.main.async { self?.refreshIndicator() }
            }
        state.showDisclosure = { [weak self] in
            guard let self, self.windows["onboarding"]?.isVisible != true else { return }
            self.show("disclosure")
        }

        state.askAboutBrain = { [weak self] place in
            // Return and Space press Don't use it: a yes needs a click.
            self?.updates?.alert("Use the brain at \(place)?",
                        "Open PA did not start this brain. Another program did, and what it says about itself can't be "
                            + "checked. It gets your screen, your voice and what you type, and it can control the app "
                            + "you use. Allow it only if you started it yourself.",
                        buttons: ["Use it", "Don't use it"], safeDefault: 1) == .alertFirstButtonReturn
        }

        state.receipts.show = { [weak self] in
            if self?.state.firstLook != true { self?.receiptPanel.show() }  // the first page shows its own receipt
        }
        state.receipts.save = { [weak self] file, warning in self?.saveReceipt(file, warning) }
        state.receipts.focus = { [weak self] in self?.receiptPanel.show(key: true) }
        state.receipts.hide = { [weak self] in self?.receiptPanel.hide() }
        state.runOnboarding = { [weak self] in self?.rerunOnboarding() }
        // Drive: an ask closes the box and gives the keyboard back (AppState.returnFocus)
        // to the last app other than Open PA that became active.
        state.noteBoxOpening()
        activationWatch = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main) { [weak self] note in
            let pid = (note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication)?.processIdentifier
            MainActor.assumeIsolated {
                if let pid { self?.state.appActivated(pid) }
            }
        }
        state.closeCommandBox = { [weak self] in
            self?.popover.performClose(nil)
            self?.commandPanel?.close()
        }
        state.openCommandBox = { [weak self] in self?.openCommandBox() }
        state.prepareDictation()
        state.shortcutsChanged = { [weak self] in self?.registerShortcuts() }
        registerShortcuts()
        state.recordStatus()  // what `openpa-client doctor` reports for this app, not for a terminal
        // An install that never picked a mode: the one-time Drive step first;
        // its answer (or closing it) connects.
        if !state.onboarded { show("onboarding") } else if state.offersDriveStep { show("drive") } else { state.connect() }
    }

    /// Settings > General > Run onboarding again: a fresh flow from the welcome.
    /// The consent already given stays; the disclosure page asks again only for a new company.
    func rerunOnboarding() {
        windows["settings"]?.close()
        windows["onboarding"]?.close()
        windows["onboarding"] = nil
        show("onboarding")
    }

    /// Opening Open PA again (Dock, Finder, Spotlight) opens the command box,
    /// so it is reachable even when the menu-bar icon hides behind the notch.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if !state.onboarded { show("onboarding") } else { openCommandBox() }
        return false
    }

    /// The open shortcut (and a reopen from the Dock or Finder): the floating
    /// command box, a non-activating panel, so the app in front stays in
    /// front and the box still takes the keyboard. Activating Open PA here
    /// lost the keyboard to VS Code, which took the front back within 0.4 s.
    /// A menu-bar click still opens the popover (`showCommandBox`).
    func openCommandBox() {
        state.noteBoxOpening()
        showCommandPanel()
    }

    /// The menu-bar click and the open shortcut both come here. The popover
    /// is sized for the screen of the icon before it is shown, and checked
    /// once shown: if any of it is outside that screen's visible frame
    /// (under the menu bar, behind the notch, past an edge), the floating
    /// window opens on that screen instead (public #1007, #854).
    func showCommandBox() {
        guard !popover.isShown else { return }
        state.noteBoxOpening()  // a menu-bar click leaves the user's app in front until here
        if let p = commandPanel, p.isVisible {  // already open, maybe because the popover did not fit
            p.makeKeyAndOrderFront(nil)
            CommandBoxFocus.focusWhenReady(p, activates: false, missed: { [weak self] in self?.state.keyboardMissed() })
            return
        }
        guard commandBoxPresentation == .popover, let b = statusItem?.button, let screen = b.window?.screen else {
            showCommandPanel()
            return
        }
        commandPanel?.close()
        // A menu-bar click does not make Open PA the active app; without it
        // the popover cannot take the keyboard and typing goes elsewhere.
        NSApp.activate()  // macOS 14 cooperative activation
        popover.contentViewController = commandView(on: screen).makeController()
        popover.show(relativeTo: b.bounds, of: b, preferredEdge: .minY)
        if let w = popover.contentViewController?.view.window {
            CommandBoxFocus.focusWhenReady(w, missed: { [weak self] in self?.state.keyboardMissed() })
        }
    }

    func commandView(on screen: NSScreen) -> PopoverView {
        commandView(maximumHeight: CommandBox.maxHeight(visibleFrame: screen.visibleFrame))
    }

    func commandView(maximumHeight: CGFloat) -> PopoverView {
        PopoverView(state: state, openSettings: { [weak self] in self?.show("settings") },
                    openHistory: { [weak self] in self?.showHistory() },
                    openOverview: { [weak self] in self?.showOverview() },
                    openShortcuts: { [weak self] in self?.showShortcuts() }, openModels: { [weak self] in self?.showModels() },
                    maximumHeight: maximumHeight)
    }

    /// Watches the shown popover's window; AppKit can move or grow it after
    /// it opens (the opening animation, content that grows).
    private var popoverWatch: [NSObjectProtocol] = []

    func popoverDidShow(_ notification: Notification) {
        guard let w = popover.contentViewController?.view.window else { return }
        let check: @Sendable (Notification) -> Void = { [weak self] _ in
            MainActor.assumeIsolated { self?.keepPopoverOnScreen() }
        }
        popoverWatch = [NSWindow.didResizeNotification, NSWindow.didMoveNotification].map {
            NotificationCenter.default.addObserver(forName: $0, object: w, queue: .main, using: check)
        }
        keepPopoverOnScreen()
    }

    func popoverDidClose(_ notification: Notification) {
        popoverWatch.forEach(NotificationCenter.default.removeObserver)
        popoverWatch = []
    }

    /// The popover's content (the box under its arrow) must lie inside the
    /// visible frame of its screen; otherwise it gives way to the floating
    /// window there, which is always placed inside it.
    func keepPopoverOnScreen() {
        guard popover.isShown, let v = popover.contentViewController?.view, let w = v.window,
              let screen = w.screen ?? statusItem?.button?.window?.screen else { return }
        let content = w.convertToScreen(v.convert(v.bounds, to: nil))
        if CommandBox.fits(content, in: screen.visibleFrame) { return }
        popover.performClose(nil)
        showCommandPanel(on: screen)
    }

    /// macOS acts on this shortcut itself: an input-source shortcut
    /// (symbolic hotkeys 60 and 61) with more than one keyboard input source.
    func systemHolds(_ s: Shortcut) -> Bool {
        SystemShortcuts.holds(s, symbolicHotKeys: AppState.symbolicHotKeys, keyboardSources: AppState.keyboardSources)
    }

    var commandBoxPresentation: CommandBox.Presentation {
        guard let b = statusItem?.button, let w = b.window else { return .floating }
        let frame = w.convertToScreen(b.convert(b.bounds, to: nil))
        let screen = w.screen
        let notch = screen.flatMap { CommandBox.notch(leftArea: $0.auxiliaryTopLeftArea, rightArea: $0.auxiliaryTopRightArea) }
        return CommandBox.presentation(button: frame, visible: w.occlusionState.contains(.visible),
                                       screen: screen?.frame, notch: notch)
    }

    /// Keeps the floating window inside its screen's visible frame as its
    /// content grows (an NSWindow grows up from its bottom edge) or it moves
    /// to another display; dropped when the window closes.
    private var panelFit: CommandPanelFit?
    private var panelWatch: [NSObjectProtocol] = []

    /// The floating command box, on `screen` or else the screen the pointer
    /// is on, sized for it and placed inside its visible frame. It is a
    /// non-activating panel (`CommandBoxPanel`): it becomes the key window,
    /// so typing and Esc go to it, while the app in front stays in front.
    func showCommandPanel(on screen: NSScreen? = nil) {
        state.noteBoxOpening()
        popover.performClose(nil)
        if let p = commandPanel, p.isVisible, screen == nil || p.screen == screen {
            p.makeKeyAndOrderFront(nil)
            CommandBoxFocus.focusWhenReady(p, activates: false, missed: { [weak self] in self?.state.keyboardMissed() })
            return
        }
        commandPanel?.close()
        let screens = NSScreen.screens
        let pointer = CommandBox.visibleFrame(at: NSEvent.mouseLocation, screens: screens.map { ($0.frame, $0.visibleFrame) })
        guard let screen = screen ?? screens.first(where: { $0.visibleFrame == pointer }) ?? NSScreen.main else { return }
        stopPanelWatch()
        let fit = CommandPanelFit(initial: screen.visibleFrame,
                                  visibleFrame: { w in (w.screen ?? screen).visibleFrame },
                                  makeBox: { [weak self, state] limit in
                                      self?.commandView(maximumHeight: limit) ?? PopoverView(state: state, maximumHeight: limit)
                                  })
        let p = fit.panel
        panelFit = fit
        let center = NotificationCenter.default
        panelWatch = [
            center.addObserver(forName: NSWindow.willCloseNotification, object: p, queue: .main) { [weak self] note in
                MainActor.assumeIsolated {
                    // Only this window's close: a replaced window's close must not drop the new one's watch.
                    guard let self, (note.object as? NSWindow) === self.commandPanel else { return }
                    self.stopPanelWatch()
                }
            },
        ]
        // Drive keys must not type into the box while it has the keyboard
        // with another app in front (CommandBoxKeyboard).
        panelWatch += [NSWindow.didBecomeKeyNotification, NSWindow.didResignKeyNotification].map { name in
            center.addObserver(forName: name, object: p, queue: .main) { note in
                let key = note.name == NSWindow.didBecomeKeyNotification
                MainActor.assumeIsolated { CommandBoxKeyboard.shared.held = key }
            }
        }
        commandPanel = p
        p.makeKeyAndOrderFront(nil)
        CommandBoxKeyboard.shared.held = p.isKeyWindow
        CommandBoxFocus.focusWhenReady(p, activates: false, missed: { [weak self] in self?.state.keyboardMissed() })
    }

    func stopPanelWatch() {
        CommandBoxKeyboard.shared.held = false
        panelWatch.forEach(NotificationCenter.default.removeObserver)
        panelWatch = []
        panelFit?.stop()
        panelFit = nil
    }

    /// Talk (hold), open the command box, and the optional extra stop
    /// shortcut, from Settings. Esc twice is separate (the input tap) and always on.
    func registerShortcuts() {
        hotkey = nil
        stopHotkey = nil
        openHotkey = nil
        undoHotkey = nil
        dictateHotkey = nil
        var taken: [String] = []
        let talk = state.companion.talk
        refreshIndicator()  // the tooltip names the chosen talk shortcut
        let h = Hotkey(id: 1, keyCode: UInt32(talk.keyCode), modifiers: talk.carbonModifiers,
                       down: { [weak self] in self?.state.startListening(byKey: true) },
                       up: { [weak self] in self?.state.stopListening() })
        if h.registered { hotkey = h } else { taken.append(talk.display) }
        if let stop = state.companion.stop {
            let s = Hotkey(id: 2, keyCode: UInt32(stop.keyCode), modifiers: stop.carbonModifiers,
                           down: { [weak self] in self?.state.stop() }, up: {})
            if s.registered { stopHotkey = s } else { taken.append(stop.display) }
        }
        // The open shortcut: refused when it is the talk or stop shortcut, or
        // one macOS holds itself; said so in Settings and onboarding.
        let c = state.companion
        var openProblem = CommandBox.openShortcutProblem(open: c.open, talk: c.talk, stop: c.stop,
                                                         systemHeld: c.open.map(systemHolds) ?? false)
        if let open = c.open, openProblem == nil {
            let o = Hotkey(id: 3, keyCode: UInt32(open.keyCode), modifiers: open.carbonModifiers,
                           down: { [weak self] in self?.openCommandBox() }, up: {})
            if o.registered {
                openHotkey = o
            } else {
                openProblem = CommandBox.openShortcutProblem(open: open, talk: c.talk, stop: c.stop,
                                                             systemHeld: false, registered: false)
            }
        }
        state.openShortcutNote = openProblem
        // The undo shortcut only shows what would be undone.
        var undoProblem: String?
        if let undo = c.undo {
            let fix = "Pick another in Settings > Shortcuts > Undo the last task."
            if [c.talk, c.stop, c.open].contains(undo) {
                undoProblem = "\(undo.display) is another Open PA shortcut. \(fix)"
            } else if systemHolds(undo) {
                undoProblem = "\(undo.display) switches the keyboard input source on this Mac. \(fix)"
            } else {
                let u = Hotkey(id: 4, keyCode: UInt32(undo.keyCode), modifiers: undo.carbonModifiers,
                               down: { [weak self] in self?.state.undoShortcutPressed() }, up: {})
                if u.registered { undoHotkey = u } else { undoProblem = "\(undo.display) is already used by another app. \(fix)" }
            }
        }
        state.undoShortcutNote = undoProblem
        var dictateProblem: String?
        if let keys = c.dictate {
            let fix = "Pick another in Settings > Shortcuts > Type what I say."
            if [c.talk, c.stop, c.open, c.undo].contains(keys) {
                dictateProblem = "\(keys.display) is another Open PA shortcut. \(fix)"
            } else if systemHolds(keys) {
                dictateProblem = "\(keys.display) switches the keyboard input source on this Mac. \(fix)"
            } else {
                let d = Hotkey(id: 5, keyCode: UInt32(keys.keyCode), modifiers: keys.carbonModifiers,
                               down: { [weak self] in self?.state.startListening(byKey: true, dictate: true) },
                               up: { [weak self] in self?.state.stopListening() })
                if d.registered { dictateHotkey = d } else { dictateProblem = "\(keys.display) is already used by another app. \(fix)" }
            }
        }
        state.dictateShortcutNote = dictateProblem
        let held = systemHolds(talk)
        state.shortcutNote = !taken.isEmpty
            ? "\(taken.joined(separator: " and ")) is already used by another app. Pick another shortcut."
            : (held ? SystemShortcuts.note(talk) : nil)
    }

    func applicationWillTerminate(_ n: Notification) {
        state.session?.close()
        state.cancelChatGPTSignIn?()  // a `codex login` still waiting stops with the app
        state.brain.stop()  // only stops a brain this app started
        SecureFieldMask.restoreManualAccessibility()  // Electron apps and browsers go back as they were
    }

    /// "Screen → OpenAI" next to the icon while frames stream, with the full
    /// sentence as tooltip and accessibility label; the bare icon otherwise.
    func refreshIndicator() {
        guard let item = statusItem, let b = item.button else { return }
        let activity = state.menuBarActivity
        b.image = StatusIcon.image(running: activity.isActive || state.wakeListening)
        let label = activity.displayLabel
        let word = label == .idle ? "" : ", \(label.word)"
        if state.status == .connected {
            item.length = NSStatusItem.variableLength
            b.imagePosition = .imageLeading
            b.title = " " + state.menuBarTitle
            b.toolTip = "\(state.sendingText). Hold \(state.companion.talk.display) to talk."
            b.setAccessibilityLabel("Open PA\(word). \(state.sendingText)")
        } else {
            item.length = NSStatusItem.squareLength
            b.title = ""
            b.imagePosition = .imageOnly
            let sign = state.wakeListening ? " \(AppState.wakeSign)." : ""
            b.toolTip = "Open PA: hold \(state.companion.talk.display) to talk.\(sign) Not sending anything."
            b.setAccessibilityLabel("Open PA\(word)\(sign.isEmpty ? "" : "." + sign)")
        }
    }

    @objc func togglePopover() {
        guard let b = statusItem?.button else { return }
        if let e = NSApp.currentEvent, e.type == .rightMouseUp || e.modifierFlags.contains(.control) {
            popover.performClose(nil)
            statusMenu().popUp(positioning: nil, at: NSPoint(x: 0, y: b.bounds.height + 4), in: b)
            return
        }
        if popover.isShown {
            popover.performClose(nil)
        } else if let p = commandPanel, p.isVisible {
            p.close()
        } else {
            showCommandBox()
        }
    }

    /// Right-click (or Control-click) on the menu-bar icon.
    func statusMenu() -> NSMenu {
        let m = NSMenu()
        m.autoenablesItems = false
        if let u = updates, u.enabled {
            let check = NSMenuItem(title: u.menuTitle, action: #selector(UpdateController.menuAction), keyEquivalent: "")
            check.target = u
            check.isEnabled = u.menuEnabled
            m.addItem(check)
            if let old = u.installer.rollbackVersion {
                let back = NSMenuItem(title: "Go back to Open PA \(old)…", action: #selector(UpdateController.rollbackAction),
                                      keyEquivalent: "")
                back.target = u
                m.addItem(back)
            }
            m.addItem(.separator())
        }
        if state.taskPaused {
            for (title, action) in [("Continue the paused task", #selector(continueTask)), ("Stop the paused task", #selector(stopTask))] {
                let i = NSMenuItem(title: title, action: action, keyEquivalent: "")
                i.target = self
                m.addItem(i)
            }
            m.addItem(.separator())
        }
        UndoMenu.items(state.receipts, target: self, showReceipt: #selector(showReceipt), undoLast: #selector(undoLast),
                       undoEverything: #selector(undoEverything), demo: #selector(startUndoDemo)).forEach(m.addItem)
        let seen = NSMenuItem(title: "Overview", action: #selector(showOverview), keyEquivalent: "")
        seen.target = self
        m.addItem(seen)
        let settings = NSMenuItem(title: "Settings…", action: #selector(openSettingsWindow), keyEquivalent: ",")
        settings.target = self
        m.addItem(settings)
        m.addItem(withTitle: "Quit Open PA", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        return m
    }

    /// The user picks the place; macOS asks before it replaces a file.
    func saveReceipt(_ file: ReceiptFile, _ warning: String) {
        NSApp.activate()
        let p = NSSavePanel()
        p.title = "Save the receipt"
        p.message = warning
        p.nameFieldStringValue = ReceiptModel.fileName(file)
        p.allowedContentTypes = [.plainText]
        guard p.runModal() == .OK, let url = p.url else { return }
        do { try Data(file.text.utf8).write(to: url, options: .atomic) } catch {
            updates?.alert("The receipt could not be saved", error.localizedDescription, buttons: ["OK"])
        }
    }

    lazy var receiptPanel = ReceiptPanel(state.receipts)
    @objc func showReceipt() { receiptPanel.show(key: true) }
    @objc func continueTask() { state.continueTask() }
    @objc func stopTask() { state.stop() }
    @objc func undoLast() { state.receipts.undoLast(); receiptPanel.show() }
    @objc func undoEverything() { state.receipts.undoEverything(); receiptPanel.show() }
    @objc func startUndoDemo() { state.receipts.startDemo() }

    @objc func openSettingsWindow() { show("settings") }

    lazy var overview = OverviewWindow(changes: state.receipts.$receipt.dropFirst().map { _ in () }.eraseToAnyPublisher())
    @objc func showOverview() {
        popover.performClose(nil)
        overview.show()
    }

    /// Settings, on the Models page (from the popover's AI line and card).
    func showModels() {
        state.settingsPane = .models
        show("settings")
    }

    /// Settings, on the Shortcuts page (Change next to a shortcut conflict).
    func showShortcuts() {
        state.settingsPane = .shortcuts
        show("settings")
    }

    /// History from the command box: every task, not the last search.
    func showHistory() {
        state.clearHistorySearch()
        show("history")
    }

    /// The app menu's update item follows the update phase (title, progress, enabled).
    func refreshUpdateItem() {
        guard let u = updates else { return }
        updateItem.title = u.menuTitle
        updateItem.isEnabled = u.menuEnabled
    }

    func show(_ name: String) {
        popover.performClose(nil)
        if let w = windows[name] {
            w.makeKeyAndOrderFront(nil)
            NSApp.activate()  // macOS 14 cooperative activation
            return
        }
        let w = AppWindows.make(name, state: state) { [weak self] in
            guard let self else { return }
            self.windows[name]?.close()
            // Setup done on an install that never picked a mode: the one-time
            // Drive step before tasks start.
            if name == "onboarding", self.state.offersDriveStep { self.show("drive"); return }
            // The Drive step connects from its close (below), answered or not.
            if name != "disclosure" && name != "drive" { self.state.connect() }  // accepting connects by itself
        }
        if name == "drive" {
            // Every close (a button, or the close button unanswered: Background,
            // no Drive consent, not asked again) connects once, if nothing did.
            _ = NotificationCenter.default.addObserver(forName: NSWindow.willCloseNotification, object: w, queue: .main) {
                [weak self] _ in
                MainActor.assumeIsolated {
                    guard let self else { return }
                    self.state.driveStepClosed()
                    if self.state.connectsAfterDriveStep { self.state.connect() }
                }
            }
        }
        w.isReleasedWhenClosed = false
        w.center()
        windows[name] = w
        if name == "drive" {
            // The one-time Drive step must be seen: macOS 14 cooperative
            // activation leaves a new window behind the app in front (seen on
            // a test Mac with TextEdit and Finder in front), so it floats
            // above other windows until it is answered or closed.
            w.level = .floating
        }
        w.makeKeyAndOrderFront(nil)
        NSApp.activate()  // macOS 14 cooperative activation
        if name == "drive" { w.orderFrontRegardless() }
    }
}

enum AppWindows {
    static func make(_ name: String, state: AppState, onboardingDone: @escaping () -> Void = {}) -> NSWindow {
        let view: AnyView
        var style: NSWindow.StyleMask = [.titled, .closable, .miniaturizable]
        var title = "Open PA"
        switch name {
        case "onboarding":
            // A first run picks up where it left off (a relaunch for Screen
            // Recording); Run onboarding again starts from the agent page.
            let flow = state.onboarded ? OnboardingFlow()
                : OnboardingFlow.resume(saved: state.onboardingResumeStep,
                                        .init(consentCovered: state.disclosureAccepted,
                                              permissionsGranted: PermissionsModel.allGranted))
            view = AnyView(OnboardingView(state: state, flow: flow, finish: onboardingDone))
            style.insert(.fullSizeContentView)
        case "settings":
            view = AnyView(SettingsView(state: state))
            title = "Settings"
            style.insert(.fullSizeContentView)
        case "history":
            view = AnyView(HistoryView(state: state))
            title = "History"
            style.insert(.fullSizeContentView)
        case "disclosure":
            view = AnyView(DisclosureView(state: state, done: onboardingDone))
            title = "What Open PA sends"
        case "drive":
            view = AnyView(DriveStepView(state: state, done: onboardingDone))
            title = "Drive"
        default:
            view = AnyView(PopoverView(state: state).background(.regularMaterial))
        }
        let host = NSHostingController(rootView: view)
        let w = NSWindow(contentViewController: host)
        w.styleMask = style
        w.title = title
        if name == "onboarding" {
            w.titlebarAppearsTransparent = true
            w.titleVisibility = .hidden
        }
        if name == "settings" || name == "history" {
            // Quiet chrome like the mock: no visible title, content runs under the bar.
            w.titleVisibility = .hidden
            w.titlebarAppearsTransparent = true
        }
        return w
    }
}

/// Menu-bar icon: template outline, with an orange dot during tasks or microphone capture.
enum StatusIcon {
    static func image(running: Bool) -> NSImage {
        let img = NSImage(size: NSSize(width: 18, height: 18), flipped: true) { _ in
            guard let ctx = NSGraphicsContext.current?.cgContext else { return false }
            let k: CGFloat = 18 / 28
            ctx.scaleBy(x: k, y: k)
            ctx.setStrokeColor(NSColor.black.cgColor)
            ctx.setFillColor(NSColor.black.cgColor)
            ctx.setLineJoin(.round)
            ctx.setLineWidth(2)
            ctx.addPath(Mark.receipt.cgPath)
            ctx.strokePath()
            ctx.addPath(Mark.arrow.cgPath)
            ctx.strokePath()
            ctx.addPath(Mark.arrowHead.cgPath)
            ctx.fillPath()
            ctx.scaleBy(x: 1 / k, y: 1 / k)
            if running {
                NSColor(srgbRed: 1, green: 0.384, blue: 0.2, alpha: 1).setFill()
                NSBezierPath(ovalIn: NSRect(x: 13, y: 13, width: 4, height: 4)).fill()
            }
            return true
        }
        img.isTemplate = !running
        return img
    }
}

/// Global hotkey with press and release (push to talk), via Carbon.
final class Hotkey {
    var ref: EventHotKeyRef?
    var handler: EventHandlerRef?
    let id: UInt32
    let down: () -> Void
    let up: () -> Void
    /// False when another app already registered the same shortcut.
    private(set) var registered = false

    init(id: UInt32, keyCode: UInt32, modifiers: UInt32, down: @escaping () -> Void, up: @escaping () -> Void) {
        self.id = id
        self.down = down
        self.up = up
        var types = [EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed)),
                     EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyReleased))]
        let me = Unmanaged.passUnretained(self).toOpaque()
        InstallEventHandler(GetApplicationEventTarget(), { _, event, data in
            guard let data, let event else { return OSStatus(eventNotHandledErr) }
            let hk = Unmanaged<Hotkey>.fromOpaque(data).takeUnretainedValue()
            var hid = EventHotKeyID()
            GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), nil,
                              MemoryLayout<EventHotKeyID>.size, nil, &hid)
            // Each shortcut has its own handler: pass the others' events on.
            guard hid.id == hk.id else { return OSStatus(eventNotHandledErr) }
            if GetEventKind(event) == UInt32(kEventHotKeyPressed) { hk.down() } else { hk.up() }
            return noErr
        }, 2, &types, me, &handler)
        let status = RegisterEventHotKey(keyCode, modifiers, EventHotKeyID(signature: OSType(0x4F50_5041), id: id),
                                         GetApplicationEventTarget(), 0, &ref)
        registered = status == noErr
    }

    deinit {
        if let ref { UnregisterEventHotKey(ref) }
        if let handler { RemoveEventHandler(handler) }
    }
}

// MARK: - Entry

let argv = CommandLine.arguments
let app = NSApplication.shared
if let i = argv.firstIndex(of: "--render-onboarding"), i + 1 < argv.count {
    exit(MainActor.assumeIsolated { OnboardingRender.run(to: argv[i + 1]) } ? 0 : 1)
} else if let i = argv.firstIndex(of: "--shot"), i + 1 < argv.count {
    Shots.run(name: argv[i + 1], argv: argv)
} else if let i = argv.firstIndex(of: "--self-test"), i + 1 < argv.count {
    SelfTest.run(outDir: argv[i + 1])
} else {
    let delegate = AppDelegate()
    app.delegate = delegate
    app.setActivationPolicy(.accessory)
    withExtendedLifetime(delegate) { app.run() }
}
