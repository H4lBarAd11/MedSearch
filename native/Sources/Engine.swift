// Copyright 2026 Riccardo Nevoso. Licensed under the Apache License, Version 2.0.
import Foundation

/// A value to send the engine.
enum JSONValue: Codable, Sendable, Hashable {
    case text(String), number(Double), flag(Bool), list([JSONValue]), object([String: JSONValue]), null

    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if let v = try? c.decode(Bool.self) { self = .flag(v) }
        else if let v = try? c.decode(Double.self) { self = .number(v) }
        else if let v = try? c.decode(String.self) { self = .text(v) }
        else if let v = try? c.decode([JSONValue].self) { self = .list(v) }
        else if let v = try? c.decode([String: JSONValue].self) { self = .object(v) }
        else { self = .null }
    }

    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .text(let v): try c.encode(v)
        case .number(let v): if v == v.rounded(), abs(v) < 1e15 { try c.encode(Int(v)) } else { try c.encode(v) }
        case .flag(let v): try c.encode(v)
        case .list(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        case .null: try c.encodeNil()
        }
    }

    var string: String? { if case .text(let v) = self { v.isEmpty ? nil : v } else { nil } }
    var int: Int? { if case .number(let v) = self { Int(v) } else { nil } }
    var double: Double? { if case .number(let v) = self { v } else { nil } }
    var bool: Bool { if case .flag(let v) = self { v } else { false } }
    var strings: [String] { if case .list(let v) = self { v.compactMap(\.string) } else { [] } }
    var list: [JSONValue] { if case .list(let v) = self { v } else { [] } }
    subscript(key: String) -> JSONValue { if case .object(let v) = self { v[key] ?? .null } else { .null } }
    static func optional(_ s: String?) -> JSONValue { s.map(JSONValue.text) ?? .null }
}

/// The Python engine, spoken to over its own address on this device.
actor Engine {
    static let shared = Engine()
    private var address: (port: String, token: String)?
    private var started = false
    /// Python starts once per launch: after a failed start, its first reason is the true one.
    private var startFailure: String?

    struct Failure: LocalizedError {
        let text: String
        var errorDescription: String? { text }
    }

    /// Python's home, its search paths, and the data folder: "" for the user's own.
    nonisolated static func python(_ resources: URL) -> (String, [String], String) {
        #if os(macOS)
        let home = Bundle.main.privateFrameworksURL!.appending(path: "Python.framework/Versions/Current")
        #else
        let home = resources.appending(path: "python")
        #endif
        let lib = home.appending(path: "lib/python3.14")
        let paths = [lib, lib.appending(path: "lib-dynload"),
                     resources.appending(path: "app"), resources.appending(path: "app_packages")]
        // A trial build keeps its own data and no keys; the app itself uses the user's own.
        let trial = Bundle.main.object(forInfoDictionaryKey: "MedSearchDataHome") as? String ?? ""
        let data = trial.isEmpty ? "" : URL.applicationSupportDirectory.appending(path: trial).path
        return (home.path, paths.map(\.path), data)
    }

    private func start() throws -> (port: String, token: String) {
        if let address { return address }
        if let startFailure { throw Failure(text: startFailure) }
        guard let resources = Bundle.main.resourceURL else { throw Failure(text: "The app has no resources.") }
        var problem: NSString?
        let answer: String?
        if started {
            answer = MSServeAgain(&problem)
        } else {
            let (home, paths, data) = Self.python(resources)
            answer = MSStartEngine(home, paths, data, &problem)
            started = answer != nil
            if answer == nil { startFailure = (problem as String?) ?? "The search engine didn't start." }
        }
        guard let answer else { throw Failure(text: (problem as String?) ?? "The search engine didn't start.") }
        let parts = answer.split(separator: " ").map(String.init)
        guard parts.count == 2 else { throw Failure(text: "The search engine gave no address.") }
        address = (parts[0], parts[1])
        return (parts[0], parts[1])
    }

    private func request(_ path: String, _ body: JSONValue?, method: String? = nil) throws -> URLRequest {
        let (port, token) = try start()
        guard let url = URL(string: "http://127.0.0.1:\(port)\(path)") else { throw Failure(text: "The search engine can't be asked that.") }
        var r = URLRequest(url: url, timeoutInterval: 600)
        r.httpMethod = method ?? (body == nil ? "GET" : "POST")
        r.setValue(token, forHTTPHeaderField: "X-MedSearch-Token")
        if let body {
            r.setValue("application/json", forHTTPHeaderField: "Content-Type")
            r.httpBody = try JSONEncoder().encode(body)
        }
        return r
    }

    /// Asked again once at a new address if the engine's socket has gone, as after iOS suspends the app.
    private func twice<T>(_ ask: () async throws -> T) async throws -> T {
        do { return try await ask() } catch let e as URLError where e.code == .cannotConnectToHost {
            address = nil
            return try await ask()
        }
    }

    func warmUp() throws { _ = try start() }

    /// What Python's exit handlers would do: they never run in the app.
    func quit() async {
        guard address != nil else { return }
        _ = try? await call("/native/quit", .object([:]))
    }

    #if os(macOS)
    /// The engine's own folder: the user's, or a trial's.
    nonisolated static var dataFolder: URL {
        let trial = Bundle.main.object(forInfoDictionaryKey: "MedSearchDataHome") as? String ?? ""
        // HOME, as the engine reads it.
        let user = ProcessInfo.processInfo.environment["HOME"].map { URL(filePath: $0) } ?? URL.homeDirectory
        let home = trial.isEmpty ? user : URL.applicationSupportDirectory.appending(path: trial)
        return home.appending(path: ".medsearch")
    }
    #endif

    func call(_ path: String, _ body: JSONValue? = nil, method: String? = nil) async throws -> JSONValue {
        try await twice {
            let (data, _) = try await URLSession.shared.data(for: request(path, body, method: method))
            guard let value = try? JSONDecoder().decode(JSONValue.self, from: data) else {
                throw Failure(text: "MedSearch did not answer.")
            }
            return value
        }
    }

    /// The bytes and their type.
    func data(_ path: String) async throws -> (Data, String) {
        try await twice {
            let (data, response) = try await URLSession.shared.data(for: request(path, nil))
            let http = response as? HTTPURLResponse
            return (data, http?.statusCode == 200 ? http?.value(forHTTPHeaderField: "Content-Type") ?? "" : "")
        }
    }

    private func open(_ path: String, _ body: JSONValue?) async throws -> URLSession.AsyncBytes {
        try await twice {
            let (bytes, response) = try await URLSession.shared.bytes(for: request(path, body))
            guard (response as? HTTPURLResponse)?.statusCode == 200 else {
                throw Failure(text: "The search engine refused the request.")
            }
            return bytes
        }
    }

    /// The engine's events, one JSON value each.
    nonisolated func events(_ path: String, _ body: JSONValue? = nil) -> AsyncThrowingStream<JSONValue, Error> {
        AsyncThrowingStream { out in
            let task = Task {
                do {
                    for try await line in try await open(path, body).lines where line.hasPrefix("data:") {
                        if let ev = try? JSONDecoder().decode(JSONValue.self, from: Data(line.dropFirst(5).utf8)) { out.yield(ev) }
                    }
                    out.finish()
                } catch {
                    out.finish(throwing: error)
                }
            }
            out.onTermination = { _ in task.cancel() }
        }
    }
}

extension String {
    /// As one query value.
    var queryEscaped: String {
        addingPercentEncoding(withAllowedCharacters: CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!~*'()")) ?? ""
    }
    var trimmed: String { trimmingCharacters(in: .whitespacesAndNewlines) }
    /// Without a publisher's tags and line breaks.
    var plain: String {
        replacingOccurrences(of: "</?[a-zA-Z][^>]*>", with: "", options: .regularExpression).split(whereSeparator: \.isWhitespace).joined(separator: " ")
    }
    var web: URL? {
        guard let u = URL(string: self), u.scheme == "https" || u.scheme == "http" else { return nil }
        return u
    }
}
