import Foundation

/// Strict decoding for the undo messages: an unknown field, a missing one, a
/// wrong type or an unknown word refuses the whole message. These messages
/// decide what is put back, so nothing in them is guessed.
struct StrictFields {
    struct Key: CodingKey {
        var stringValue: String
        var intValue: Int? { nil }
        init(_ s: String) { stringValue = s }
        init?(stringValue: String) { self.init(stringValue) }
        init?(intValue: Int) { nil }
    }

    let box: KeyedDecodingContainer<Key>

    init(_ decoder: Decoder, only allowed: Set<String>) throws {
        box = try decoder.container(keyedBy: Key.self)
        if let extra = box.allKeys.first(where: { !allowed.contains($0.stringValue) }) {
            throw DecodingError.dataCorruptedError(forKey: extra, in: box, debugDescription: "unknown field")
        }
    }

    func need<T: Decodable>(_ key: String) throws -> T { try box.decode(T.self, forKey: Key(key)) }
    /// Missing or null is nil; anything else must be a `T`.
    func maybe<T: Decodable>(_ key: String) throws -> T? { try box.decodeIfPresent(T.self, forKey: Key(key)) }
    func word(_ key: String, _ allowed: Set<String>) throws -> String {
        let v: String = try need(key)
        guard allowed.contains(v) else {
            throw DecodingError.dataCorruptedError(forKey: Key(key), in: box, debugDescription: "unknown word")
        }
        return v
    }
    /// A name used to match an answer to its question.
    func name(_ key: String) throws -> String {
        let v: String = try need(key)
        guard !v.isEmpty, v.count <= 200 else {
            throw DecodingError.dataCorruptedError(forKey: Key(key), in: box, debugDescription: "bad name")
        }
        return v
    }
}

/// Writes every field, with null for one that has no value: the brain reads
/// "nothing" and "not told" apart.
private func writeAll(_ encoder: Encoder, _ fields: KeyValuePairs<String, JSONValue>) throws {
    var c = encoder.container(keyedBy: StrictFields.Key.self)
    for (k, v) in fields { try c.encode(v, forKey: StrictFields.Key(k)) }
}

private func text(_ s: String?) -> JSONValue { s.map(JSONValue.string) ?? .null }
private func number(_ n: Double?) -> JSONValue { n.map(JSONValue.number) ?? .null }
private func flag(_ b: Bool?) -> JSONValue { b.map(JSONValue.bool) ?? .null }

extension UndoPrepare {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["id", "cmd"])
        id = try f.name("id")
        cmd = try f.need("cmd")
    }
}

extension UndoTarget {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["app", "bundle", "pid", "started", "window", "role", "label", "identifier", "path"])
        app = try f.need("app")
        bundle = try f.need("bundle")
        pid = try f.maybe("pid")
        started = try f.maybe("started")
        window = try f.need("window")
        role = try f.need("role")
        label = try f.need("label")
        identifier = try f.need("identifier")
        path = try f.need("path")
    }

    public func encode(to encoder: Encoder) throws {
        try writeAll(encoder, ["app": text(app), "bundle": text(bundle), "pid": number(pid.map(Double.init)), "started": number(started),
                               "window": text(window), "role": text(role), "label": text(label), "identifier": text(identifier),
                               "path": text(path)])
    }
}

extension UndoFacts {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["role", "label", "password", "rich", "search", "editor", "was_running"])
        role = try f.need("role")
        label = try f.need("label")
        password = try f.need("password")
        rich = try f.need("rich")
        search = try f.need("search")
        editor = try f.need("editor")
        was_running = try f.maybe("was_running")
    }

    public func encode(to encoder: Encoder) throws {
        try writeAll(encoder, ["role": text(role), "label": text(label), "password": .bool(password), "rich": .bool(rich),
                               "search": .bool(search), "editor": .bool(editor), "was_running": flag(was_running)])
    }
}

extension UndoPrepared {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["id", "restorable", "reason", "before", "target", "facts"])
        id = try f.name("id")
        restorable = try f.need("restorable")
        reason = try f.maybe("reason")
        before = try f.maybe("before")
        target = try f.maybe("target")
        facts = try f.maybe("facts")
    }

    public func encode(to encoder: Encoder) throws {
        try writeAll(encoder, ["id": text(id), "restorable": .bool(restorable), "reason": text(reason), "before": before ?? .null,
                               "target": try target.map(JSONValue.from) ?? .null, "facts": try facts.map(JSONValue.from) ?? .null])
    }
}

extension UndoOutcome {
    static let words: Set<String> = ["done", "failed", "unknown"]

    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["id", "after", "outcome", "target"])
        id = try f.name("id")
        after = try f.maybe("after")
        outcome = try f.word("outcome", Self.words)
        target = try f.maybe("target")
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: StrictFields.Key.self)
        try c.encode(id, forKey: .init("id"))
        try c.encode(after ?? .null, forKey: .init("after"))
        try c.encode(outcome, forKey: .init("outcome"))
        try c.encodeIfPresent(target, forKey: .init("target"))
    }
}

extension UndoRestore {
    static let kinds: Set<String> = ["text", "toggle", "choice", "app"]

    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["id", "target", "kind", "expect", "value"])
        id = try f.name("id")
        target = try f.need("target")
        kind = try f.word("kind", Self.kinds)
        let e: JSONValue = try f.need("expect"), v: JSONValue = try f.need("value")
        // The values must be of the kind: text and names are strings, a
        // checkbox and an app are true or false.
        for x in [e, v] {
            let fits = kind == "text" || kind == "choice" ? x.string != nil : x.bool != nil
            guard fits else {
                throw DecodingError.dataCorruptedError(forKey: StrictFields.Key("value"), in: f.box, debugDescription: "wrong value for \(kind)")
            }
        }
        expect = e
        value = v
    }
}

extension UndoRestored {
    static let words: Set<String> = ["undone", "conflict", "gone", "failed"]

    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["id", "outcome", "now"])
        id = try f.name("id")
        outcome = try f.word("outcome", Self.words)
        now = try f.maybe("now")
    }

    public func encode(to encoder: Encoder) throws {
        try writeAll(encoder, ["id": text(id), "outcome": text(outcome), "now": now ?? .null])
    }
}

extension UndoRequest {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["scope", "task", "ask_old"])
        scope = try f.word("scope", ["last", "task"])
        task = try f.maybe("task")
        ask_old = try f.maybe("ask_old")
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: StrictFields.Key.self)
        try c.encode(scope, forKey: .init("scope"))
        try c.encode(text(task), forKey: .init("task"))
        try c.encodeIfPresent(ask_old, forKey: .init("ask_old"))
    }
}

extension UndoReportRow {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["action", "kind", "outcome", "reason", "say", "ours", "now"])
        action = try f.need("action")
        kind = try f.need("kind")
        outcome = try f.word("outcome", ["undone", "conflict", "not_possible", "unknown"])
        reason = try f.maybe("reason")
        say = try f.maybe("say")
        ours = try f.maybe("ours")
        now = try f.maybe("now")
    }
}

extension UndoReport {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["task", "undone", "stopped", "rows"])
        task = try f.name("task")
        undone = try f.need("undone")
        stopped = try f.need("stopped")
        rows = try f.need("rows")
    }
}

extension ReceiptLine {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["text", "state", "can_undo", "approved", "say"])
        text = try f.need("text")
        state = try f.word("state", ["done", "undone", "not done", "unclear"])
        can_undo = try f.need("can_undo")
        approved = try f.need("approved")
        say = try f.maybe("say")
    }
}

extension Receipt {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["task", "request", "outcome", "provider", "local", "sent", "started", "lines", "can_undo", "file", "cost", "again", "again_in"])
        task = try f.name("task")
        request = try f.need("request")
        outcome = try f.need("outcome")
        provider = try f.need("provider")
        local = try f.need("local")
        sent = try f.maybe("sent")
        started = try f.need("started")
        lines = try f.need("lines")
        can_undo = try f.need("can_undo")
        file = try f.maybe("file")
        cost = try f.maybe("cost")
        again = try f.maybe("again")
        again_in = try f.maybe("again_in")
    }
}

extension ReceiptCost {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["usd", "reported", "plan", "unknown"])
        usd = try f.need("usd")
        reported = try f.need("reported")
        plan = try f.need("plan")
        unknown = try f.need("unknown")
    }
}

extension ReceiptFile {
    public init(from decoder: Decoder) throws {
        let f = try StrictFields(decoder, only: ["name", "text", "holds"])
        name = try f.name("name")
        text = try f.need("text")
        holds = try f.need("holds")
    }
}

extension ReceiptShow {
    public init(from decoder: Decoder) throws {
        receipt = try StrictFields(decoder, only: ["receipt"]).need("receipt")
    }
}

extension UndoRecover {
    public init(from decoder: Decoder) throws {
        tasks = try StrictFields(decoder, only: ["tasks"]).need("tasks")
    }
}
