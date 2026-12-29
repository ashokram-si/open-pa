import Foundation
import OpenPAClient
import OpenPACore
import SwiftUI

/// The trusted `codex` and how it runs: trimmed environment, home folder.
struct CodexLaunch: Equatable {
    var codex: String
    var env: [String: String]
    var home: String
}

/// The ChatGPT plan, for Settings and onboarding: is the Codex CLI here and
/// signed in, and signing in. Using it is one AI of the list ("codex").
extension AppState {
    /// Look for the Codex CLI and ask it whether it is signed in. Runs only
    /// `codex login status`; its output becomes a category and is dropped.
    /// Codex's own credential files are never opened.
    func checkChatGPTPlan(then done: (() -> Void)? = nil) {
        DispatchQueue.global(qos: .utility).async { [weak self] in
            let result: ChatGPTPlan.SignIn
            if let launch = Self.codexLaunch() {
                result = Self.loginStatus(launch.codex, env: launch.env, home: launch.home)
            } else {
                result = .missing
            }
            DispatchQueue.main.async {
                self?.chatgptSignIn = result
                done?()
            }
        }
    }

    /// The trusted `codex` on this Mac and the trimmed environment it runs
    /// with (no keys, trusted PATH folders only); nil when it is not installed.
    static func codexLaunch() -> CodexLaunch? {
        let env = ProcessInfo.processInfo.environment
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let nvm = (try? FileManager.default.contentsOfDirectory(atPath: home + "/.nvm/versions/node"))?
            .map { "\(home)/.nvm/versions/node/\($0)/bin" } ?? []
        guard let codex = ChatGPTPlan.find(path: env["PATH"], home: home, explicit: env["OPENPA_CODEX_BIN"],
                                           nvmBins: nvm, isTrusted: { ChatGPTPlan.trustedExecutable($0) }) else { return nil }
        return CodexLaunch(codex: codex, env: ChatGPTPlan.childEnvironment(env, codex: codex, home: home, nvmBins: nvm),
                           home: home)
    }

    // MARK: - Sign in with ChatGPT

    /// "Sign in with ChatGPT": runs `codex login` for the user (Codex opens
    /// its sign-in page in the browser and keeps its own sign-in; the app
    /// never sees a token), then reads `codex login status`. With a ChatGPT
    /// sign-in the ChatGPT plan goes first in the list, or, when it already was on, the
    /// brain restarts so the next request uses the new sign-in at once.
    func signInToChatGPT() {
        if case .waiting = chatgptSigningIn { return }
        guard let launch = findCodex() else {
            chatgptSignIn = .missing
            chatgptSigningIn = .failed(L("The Codex CLI is not installed. Install it (github.com/openai/codex), then sign in here."))
            return
        }
        chatgptSigningIn = .waiting(page: nil)
        var cancelled = false
        var loginEnded = false
        var abandoned = false  // cancelled while only the status check ran
        let cancel = runCodexLogin(launch, { [weak self] page in
            guard let self, case .waiting = self.chatgptSigningIn else { return }
            self.chatgptSigningIn = .waiting(page: page)
        }, { [weak self] exitCode, timedOut in
            loginEnded = true
            guard let self, !abandoned else { return }
            self.checkCodexSignIn { [weak self] in
                guard let self, !abandoned else { return }
                self.cancelChatGPTSignIn = nil
                let after = self.chatgptSignIn
                if let why = ChatGPTPlan.signInFailure(exitCode: exitCode, timedOut: timedOut, cancelled: cancelled, after: after) {
                    self.chatgptSigningIn = .failed(why)
                    return
                }
                self.chatgptSigningIn = .idle
                self.useNewChatGPTSignIn()
            }
        })
        guard case .waiting = chatgptSigningIn else { return }  // it already ended
        cancelChatGPTSignIn = { [weak self] in
            cancelled = true
            guard loginEnded else { cancel(); return }
            // codex login is over and only `codex login status` runs, which may
            // hang: stop waiting for it now and ignore its late answer.
            abandoned = true
            self?.cancelChatGPTSignIn = nil
            self?.chatgptSigningIn = .failed("Sign-in cancelled.")
        }
    }

    /// The sign-in worked: put the plan first in the list, or restart a brain
    /// already using it, so the Codex app-server it keeps reads the new
    /// sign-in (public #1533). It still needs the user's yes to OpenAI.
    func useNewChatGPTSignIn() {
        if ai.route("codex")?.enabled != true {
            ai.use("codex")
        } else if brainIsRunning() {
            restartBrainForNewSignIn()
        }
    }

    /// Runs `codex login` in the background with the trimmed environment,
    /// its output read only for the sign-in link (never kept), stopped
    /// after `ChatGPTPlan.signInTimeout`. The output buffer and flags are
    /// shared by the pipe reader, the timer and the exit handler, so they sit
    /// behind a lock; the last read never blocks, so a child that keeps the
    /// pipe open cannot hang the exit.
    static func codexLogin(_ launch: CodexLaunch, page: @escaping (URL) -> Void,
                           done: @escaping (Int32?, Bool) -> Void) -> () -> Void {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: launch.codex)
        p.arguments = ChatGPTPlan.signInArguments
        p.environment = launch.env
        p.currentDirectoryURL = URL(fileURLWithPath: launch.home)
        p.standardInput = FileHandle.nullDevice
        let out = Pipe()
        p.standardOutput = out
        p.standardError = out
        let state = LoginOutput()
        out.fileHandleForReading.readabilityHandler = { h in
            let chunk = PipeRead.available(h)  // never availableData: it raises on EAGAIN (#591)
            guard !chunk.isEmpty, let url = state.add(chunk) else { return }
            DispatchQueue.main.async { page(url) }
        }
        let timer = DispatchWorkItem { [weak p] in  // never keeps the process for the whole timeout
            guard let p, p.isRunning else { return }
            state.markTimedOut()
            stop(p)
        }
        p.terminationHandler = { proc in
            timer.cancel()
            out.fileHandleForReading.readabilityHandler = nil
            // Whatever it printed last (it may exit before the handler read it).
            let url = state.add(Self.readAvailable(out.fileHandleForReading), last: true)
            try? out.fileHandleForReading.close()
            let code = proc.terminationStatus
            let timedOut = state.timedOut
            DispatchQueue.main.async {
                if let url { page(url) }
                done(code, timedOut)
            }
        }
        do {
            try p.run()
        } catch {
            out.fileHandleForReading.readabilityHandler = nil
            try? out.fileHandleForReading.close()
            DispatchQueue.main.async { done(nil, false) }
            return {}
        }
        DispatchQueue.global().asyncAfter(deadline: .now() + ChatGPTPlan.signInTimeout, execute: timer)
        return { stop(p) }
    }

    /// SIGTERM, then SIGKILL when the process still runs after `grace`
    /// seconds, so a Codex that ignores SIGTERM cannot keep running.
    static func stop(_ p: Process, grace: TimeInterval = 3) {
        guard p.isRunning else { return }
        p.terminate()
        let pid = p.processIdentifier
        DispatchQueue.global().asyncAfter(deadline: .now() + grace) {
            if p.isRunning { kill(pid, SIGKILL) }
        }
    }

    /// What is in the pipe now, at most 8 KB, without waiting for its end.
    static func readAvailable(_ h: FileHandle, limit: Int = 8 * 1024) -> Data {
        let fd = h.fileDescriptor
        let flags = fcntl(fd, F_GETFL)
        guard flags >= 0, fcntl(fd, F_SETFL, flags | O_NONBLOCK) == 0 else { return Data() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 4096)
        while data.count < limit {
            let n = read(fd, &buffer, min(buffer.count, limit - data.count))
            if n <= 0 { break }  // end, nothing more yet (EAGAIN), or an error
            data.append(buffer, count: n)
        }
        return data
    }

    private static func loginStatus(_ codex: String, env: [String: String], home: String) -> ChatGPTPlan.SignIn {
        // The trimmed environment: no keys, trusted PATH folders only.
        guard let r = CLIProbe.run(codex, ["login", "status"], environment: env, directory: home, timeout: 10) else { return .unknown }
        return ChatGPTPlan.classify(exitCode: r.exitCode, output: r.output)
    }
}

/// "Sign in with ChatGPT" and what happens next, for Settings and onboarding.
/// Shown only while Codex is installed and not signed in with ChatGPT, or
/// while a sign-in runs or just failed.
struct ChatGPTSignInControls: View {
    @ObservedObject var state: AppState

    var body: some View {
        switch state.chatgptSigningIn {
        case .waiting(let page):
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Finish signing in on the page Codex opened in your browser.").font(T.callout).foregroundStyle(P.ink2)
                    Button("Cancel") { state.cancelChatGPTSignIn?() }.buttonStyle(LinkButton())
                }
                if let page {
                    Button("No page opened? Open the sign-in page") { NSWorkspace.shared.open(page) }
                        .buttonStyle(LinkButton())
                        .help(page.absoluteString)
                }
            }
        case .failed(let why):
            HStack(spacing: 8) {
                Text(why).font(T.callout).foregroundStyle(P.cutaway).fixedSize(horizontal: false, vertical: true)
                if state.chatgptSignIn != .missing {
                    Button("Try again") { state.signInToChatGPT() }.buttonStyle(LinkButton())
                }
            }
        case .idle:
            if state.chatgptSignIn.canSignIn {
                Button("Sign in with ChatGPT") { state.signInToChatGPT() }
                    .buttonStyle(SecondaryButton())
                    .help("Runs codex login for you, then puts your ChatGPT plan first in the list. Codex opens its sign-in page and keeps its own sign-in; Open PA never sees it.")
            }
        }
    }
}

/// `codex login`'s output while it runs: the last 8 KB, searched for the
/// sign-in link, which is offered once. Thread-safe.
final class LoginOutput: @unchecked Sendable {
    private let lock = NSLock()
    private var seen = ""
    private var offered = false
    private var didTimeOut = false

    /// Adds output; returns the sign-in link the first time one appears.
    /// While codex runs only finished lines are searched, so a link cut
    /// between two reads is never offered half; `last` searches the rest.
    func add(_ chunk: Data, last: Bool = false) -> URL? {
        lock.lock()
        defer { lock.unlock() }
        guard !offered else { return nil }
        seen = String((seen + String(decoding: chunk, as: UTF8.self)).suffix(8 * 1024))
        let lines = last ? Substring(seen) : seen[..<(seen.lastIndex(where: \.isNewline) ?? seen.startIndex)]
        guard let url = ChatGPTPlan.signInPage(in: String(lines)) else { return nil }
        offered = true
        seen = ""
        return url
    }

    func markTimedOut() {
        lock.lock()
        didTimeOut = true
        lock.unlock()
    }

    var timedOut: Bool {
        lock.lock()
        defer { lock.unlock() }
        return didTimeOut
    }
}
