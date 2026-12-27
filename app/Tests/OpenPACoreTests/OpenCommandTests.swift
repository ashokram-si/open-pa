import Foundation
import Testing
@testable import OpenPACore

/// `open "name"`: the line instant commands send for "open Safari" and
/// "open the Downloads folder" (src/openpa/instant.py).
@Suite struct OpenCommandTests {
    @Test func parses() throws {
        #expect(CommandParser.parse("open \"Safari\"")?.command == .open(target: "Safari"))
        #expect(CommandParser.parse("open \"~/Projects\"")?.command == .open(target: "~/Projects"))
        #expect(CommandParser.parse("open \"\"")?.command == nil)
        #expect(CommandParser.parse("Open the app and click Send") == nil)  // prose
        let c = Command.open(target: "Safari")
        #expect(c.verb == "open" && c.isMutating && c.point == nil)
        var held = HeldState()
        #expect(try EventPlanner.plan(c, mapping: nil, held: &held).isEmpty)  // no input events
    }

    let home = "/Homes/me"
    let folders: Set<String> = ["/Homes/me", "/Homes/me/Downloads", "/Homes/me/Desktop", "/Homes/me/Projects", "/Applications"]
    let apps: [String: [String]] = [
        "/Applications": ["Safari.app", "Visual Studio Code.app", "Notes.txt"],
        "/System/Applications": ["System Settings.app", "Notes.app"],
        "/System/Applications/Utilities": ["Terminal.app"],
    ]

    func resolve(_ name: String) -> OpenTarget? {
        OpenTarget.resolve(name, home: home, isFolder: { folders.contains($0) }, list: { apps[$0] ?? [] })
    }

    @Test func resolvesFoldersAndApps() {
        #expect(resolve("downloads") == .folder(path: "/Homes/me/Downloads"))
        #expect(resolve("Desktop") == .folder(path: "/Homes/me/Desktop"))
        #expect(resolve("home") == .folder(path: "/Homes/me"))
        #expect(resolve("applications") == .folder(path: "/Applications"))
        #expect(resolve("~/Projects") == .folder(path: "/Homes/me/Projects"))
        #expect(resolve("~") == .folder(path: "/Homes/me"))
        #expect(resolve("safari") == .app(path: "/Applications/Safari.app"))
        #expect(resolve("visual studio code") == .app(path: "/Applications/Visual Studio Code.app"))
        #expect(resolve("System Settings") == .app(path: "/System/Applications/System Settings.app"))
        #expect(resolve("terminal.app") == .app(path: "/System/Applications/Utilities/Terminal.app"))
        #expect(resolve("Notes") == .app(path: "/System/Applications/Notes.app"))  // never Notes.txt
    }

    @Test func refusesFilesMissingThingsAndTraversal() {
        #expect(resolve("Nonexistent") == nil)
        #expect(resolve("") == nil)
        #expect(resolve("~/Projects/../../../etc") == nil)  // standardized, not a known folder
        #expect(resolve("/etc/passwd") == nil)  // only plain folders, never files
        #expect(resolve("~/Downloads/../Desktop") == .folder(path: "/Homes/me/Desktop"))
        #expect(resolve("Utilities/Terminal") == nil)  // app names have no slash
        #expect(resolve("~someone") == nil)
    }

    /// freefall 2051: a model writes the whole path of an app.
    @Test func theFullPathOfAnInstalledAppOpensIt() {
        #expect(resolve("/System/Applications/Notes.app") == .app(path: "/System/Applications/Notes.app"))
        #expect(resolve("/applications/safari.APP/") == .app(path: "/Applications/Safari.app"))
        // Only an app right inside an application folder, as with a name.
        #expect(resolve("/Homes/me/Downloads/Safari.app") == nil)
        #expect(resolve("/Applications/Missing.app") == nil)
        #expect(resolve("/Applications/Safari.app/Contents/Helper.app") == nil)
        #expect(resolve("/Applications/../Homes/me/Downloads/Safari.app") == nil)
        #expect(resolve("/Applications/Notes.txt") == nil)
    }

    /// freefall 3384: text that is not ASCII in the path or the query.
    @Test func aLinkWithOtherLettersOpensAndKeepsItsEscapes() throws {
        #expect(try OpenTarget.linkURL("https://www.google.com/search?q=智谱+after%3A2026")?.absoluteString
            == "https://www.google.com/search?q=%E6%99%BA%E8%B0%B1+after%3A2026")
        #expect(try OpenTarget.linkURL("https://fr.wikipedia.org/wiki/Été")?.absoluteString
            == "https://fr.wikipedia.org/wiki/%C3%89t%C3%A9")
        for bad in ["https://аpple.com/", "https://é@example.com/é", "https://example.com/é x", "https://example.com/é%zz",
                    "https://example.com/é\"", "https://example.com/é<b>", "https://example.com/\u{202e}é"] {
            #expect(throws: OpenTarget.LinkError.invalid) { try OpenTarget.linkURL(bad) }
        }
    }
}

/// A look at such a folder connects to the computer it names (OPA-sec-61).
@Test func openNeverLooksAtAnotherComputer() {
    var looked: [String] = []
    for name in ["/net/files.example.com/a", "/Network/Servers/x", "/System/Volumes/Data/net/x", "//files.example.com/a", "/NET/x"] {
        let t = OpenTarget.resolve(name, home: "/Homes/me", isFolder: { looked.append($0); return true }, list: { _ in [] })
        #expect(t == nil, "\(name)")
    }
    #expect(looked.isEmpty)
    #expect(OpenTarget.resolve("/Homes/me/net", home: "/Homes/me", isFolder: { _ in true }, list: { _ in [] }) == .folder(path: "/Homes/me/net"))
}
