import Foundation

/// Telling the user that there is a new version (Settings > Startup, off until
/// turned on). The brain asks GitHub at most once a day (`openpa update notice`,
/// src/openpa/new_version.py) and answers from memory in between. The app only
/// shows a link: nothing is downloaded or installed.
public struct NewVersion: Equatable, Sendable {
    public let version: String
    /// Our own address with the checked number in it, never one from the answer.
    public var page: URL { URL(string: "https://github.com/ashokram-si/open-pa/releases/tag/v\(version)")! }

    public static func arguments(current: String) -> [String] {
        UpdateCheck.module + ["notice", "--json", "--current", current]
    }

    /// Nil unless the brain found a version that is really newer than `current`.
    public static func parse(_ output: Data, current: String) -> NewVersion? {
        struct Answer: Decodable { var status: String; var version: String? }
        guard let line = String(decoding: output, as: UTF8.self).split(separator: "\n").last(where: { $0.hasPrefix("{") }),
              let answer = try? JSONDecoder().decode(Answer.self, from: Data(line.utf8)), answer.status == "available",
              let version = answer.version.flatMap(UpdateCheck.Version.init), let own = UpdateCheck.Version(current),
              version > own else { return nil }
        return NewVersion(version: version.description)
    }
}
