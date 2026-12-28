import AppKit
import Combine
import OpenPAClient
import OpenPACore
import WebKit

/// The overview: what Open PA did in the last 30 days. The page is one file in
/// the app (`Resources/overview.html`, made by clients/app/ui), shown in a web
/// view that can load nothing else, and gets the numbers from the brain on this
/// Mac. The window and its web process exist only while it is open.
final class OverviewWindow: NSObject, NSWindowDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    /// The numbers as one line of JSON, or nil when they could not be read.
    typealias Load = (@escaping (String?) -> Void) -> Void

    private let load: Load
    private let changes: AnyPublisher<Void, Never>
    private(set) var window: NSWindow?
    private(set) var web: WKWebView?
    private var watch: AnyCancellable?

    init(changes: AnyPublisher<Void, Never>, load: @escaping Load = OverviewWindow.fromBrain) {
        self.changes = changes
        self.load = load
    }

    static var page: URL? { Bundle.main.url(forResource: "overview", withExtension: "html") }

    func show(page: URL? = OverviewWindow.page) {
        if window == nil { make(page) }
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate()  // macOS 14 cooperative activation
    }

    func make(_ page: URL?) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        // Held weakly: the web view keeps its handlers for as long as it lives.
        config.userContentController.add(Weak(self), name: "overview")
        let web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1180, height: 800), configuration: config)
        web.navigationDelegate = self
        web.allowsMagnification = false
        let w = NSWindow(contentRect: web.frame, styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                         backing: .buffered, defer: false)
        w.title = "Overview"
        w.titleVisibility = .hidden
        w.titlebarAppearsTransparent = true
        w.isReleasedWhenClosed = false
        w.minSize = NSSize(width: 620, height: 560)
        w.contentView = web
        w.delegate = self
        w.center()
        (self.web, window) = (web, w)
        if let html = page.flatMap({ try? String(contentsOf: $0, encoding: .utf8) }) {
            web.loadHTMLString(html, baseURL: nil)
        }
        // A task can change its receipt several times in a moment: one count for all.
        watch = changes.debounce(for: .milliseconds(400), scheduler: DispatchQueue.main).sink { [weak self] in self?.refresh() }
    }

    func refresh() {
        load { [weak self] json in self?.web?.evaluateJavaScript(Self.call(json)) }
    }

    /// JSON is a JavaScript value as it is; anything else becomes "could not be read".
    static func call(_ json: String?) -> String {
        let ok = json.flatMap { try? JSONSerialization.jsonObject(with: Data($0.utf8)) as? [String: Any] }?["days"] is [Any]
        return "window.openpa.show(\(ok ? json! : "null")\(Words.isEnglish ? "" : ", '\(Words.table.code)'"))"
    }

    func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) { refresh() }

    /// Only the page itself: no link, no address.
    func webView(_ web: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping @MainActor (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url?.absoluteString == "about:blank" && action.navigationType == .other ? .allow : .cancel)
    }

    func windowWillClose(_ note: Notification) {
        watch = nil
        web?.configuration.userContentController.removeAllScriptMessageHandlers()
        window?.contentView = nil
        (web, window) = (nil, nil)
    }

    private final class Weak: NSObject, WKScriptMessageHandler {
        weak var to: OverviewWindow?
        init(_ to: OverviewWindow) { self.to = to }
        func userContentController(_ c: WKUserContentController, didReceive message: WKScriptMessage) {
            to?.userContentController(c, didReceive: message)
        }
    }

    static func fromBrain(_ done: @escaping (String?) -> Void) {
        let arguments = ["-m", "openpa.cli", "overview"]
        guard let cmd = try? BrainLaunch.pythonCommand(
            arguments, install: BrainProcess.readInstall(), bundlePath: Bundle.main.bundleURL.path,
            uvCandidates: BrainProcess.uvCandidates, exists: { FileManager.default.fileExists(atPath: $0) })
        else { return done(nil) }
        DispatchQueue.global(qos: .userInitiated).async {
            let out = UpdateCheck.Runner(command: cmd).run(arguments, timeout: 30).map { String(decoding: $0, as: UTF8.self) }
            DispatchQueue.main.async { done(out?.trimmingCharacters(in: .whitespacesAndNewlines)) }
        }
    }
}
