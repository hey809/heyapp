import Foundation

/// A problem the person should see, already worded for them. `code` is the HTTP status (0 = no answer / local).
struct ApiError: Error, LocalizedError, Equatable {
    /// Readable text (the server's `detail`, or our own wording).
    let message: String
    /// HTTP status; 0 when the server wasn't reached or the problem is local.
    let code: Int
    /// 429: seconds until the server takes another try (its `Retry-After`), if it said.
    var retryAfter: TimeInterval? = nil
    /// 409 from `/api/verify/face/pose`: the step the server is actually on (`{"detail": …, "next": …}`).
    var next: String? = nil
    /// Night 3 (IU2): the server wasn't reached at all (no connection, DNS, timeout) — `code` stays 0.
    var offline = false

    init(_ message: String, code: Int = 0, retryAfter: TimeInterval? = nil) {
        self.message = message
        self.code = code
        self.retryAfter = retryAfter
    }

    var errorDescription: String? { message }

    /// 401: the session ended (token revoked, SOS wipe, signed out elsewhere).
    var isUnauthorized: Bool { code == 401 }

    /// 429: too many attempts (verification: 5 face + 5 ID tries a day).
    var isRateLimited: Bool { code == 429 }

    /// 7.1: `POST /api/verify/id` without a date of birth on the account (409 "Add your date of birth first").
    var needsDob: Bool { code == 409 && message.localizedCaseInsensitiveContains("date of birth") }

    /// 7.3 F: `POST /api/auth/start` with `intent=login` for a number that has no account (404 "No Hey account on
    /// this number. Create one instead."). A 404 that only says the address isn't a Hey server is not this.
    var noAccountForLogin: Bool { code == 404 && message.localizedCaseInsensitiveContains("no hey account") }

    /// 7.3 F: `POST /api/auth/start` with `intent=signup` for a number that already has one (409 "This number
    /// already has a Hey account. Log in instead.").
    var accountAlreadyExists: Bool { code == 409 && message.localizedCaseInsensitiveContains("already has a hey account") }

    /// §5.2: the devices a message was sealed for aren't the current ones → refetch bundles and resend once.
    var keysOutdated: Bool { code == 400 && (message.hasPrefix("Missing a device") || message.contains("refresh keys")) }
}

/// One part of a multipart/form-data body.
struct MultipartPart {
    /// Form field name.
    let name: String
    /// File name (file parts only).
    var filename: String? = nil
    /// Content type (file parts only).
    var contentType: String? = nil
    /// The bytes.
    let data: Data

    /// A plain text field.
    static func field(_ name: String, _ value: String) -> MultipartPart { MultipartPart(name: name, data: Data(value.utf8)) }
    /// A file field.
    static func file(_ name: String, filename: String, contentType: String, data: Data) -> MultipartPart {
        MultipartPart(name: name, filename: filename, contentType: contentType, data: data)
    }
}

/**
 * Talks to the Hey server over HTTPS (REST): async/await over URLSession, bearer token, readable errors from the
 * server's `{"detail": …}`. `base` is like "https://quiet-lake-1234.trycloudflare.com" (no trailing slash).
 * A port of Android's net/Api.kt: the same endpoints with the same names. Thread-safe.
 */
final class Api: @unchecked Sendable {

    private let lock = NSLock()
    private var _base: String
    private var _token: String?

    /// The server address ("https://host[:port]").
    var base: String {
        get { lock.lock(); defer { lock.unlock() }; return _base }
        set { lock.lock(); _base = newValue; lock.unlock() }
    }

    /// The bearer token (nil = signed out).
    var token: String? {
        get { lock.lock(); defer { lock.unlock() }; return _token }
        set { lock.lock(); _token = newValue; lock.unlock() }
    }

    private var _epoch = 0

    /**
     * Night 2: which signed-in session this client is serving; `endSession()` moves it on. A request remembers the
     * session it was sent in, and an answer that arrives after that session ended is thrown away as a
     * `CancellationError` (which `AppModel.run` keeps quiet). Before this, a request in flight at sign-out still
     * delivered its answer and the caller wrote it into the app's state: the old account's chat list, requests or
     * profile sat there for whoever signed in next, and a late 401 put "Your session ended" on the sign-in screen.
     */
    var sessionEpoch: Int { lock.lock(); defer { lock.unlock() }; return _epoch }

    /// Sign-out: forgets the token and disowns every request still in flight.
    func endSession() {
        lock.lock()
        _epoch &+= 1
        _token = nil
        lock.unlock()
    }

    private var _tokenChanging = false
    private var _tokenBeforeChange: String?
    private var _tokenWaiters: [CheckedContinuation<Void, Never>] = []

    /**
     * Night 2 (server N2-H1: the sign-in token stops working once this phone's keys are registered). Between
     * `beginTokenChange()` and `endTokenChange()` — while `POST /api/keys/device` is on its way — every other request
     * waits, then goes with the token in place by then. Before this, one sent meanwhile went with the old token, got a
     * 401 and signed the person out. The registration request itself is never held.
     */
    func beginTokenChange() {
        lock.lock()
        _tokenChanging = true
        _tokenBeforeChange = _token
        lock.unlock()
    }

    /// See `beginTokenChange`. Always called, also when the registration failed.
    func endTokenChange() {
        lock.lock()
        _tokenChanging = false
        let waiters = _tokenWaiters
        _tokenWaiters = []
        lock.unlock()
        waiters.forEach { $0.resume() }
    }

    private func waitForTokenChange() async {
        await withCheckedContinuation { (c: CheckedContinuation<Void, Never>) in
            lock.lock()
            if _tokenChanging { _tokenWaiters.append(c); lock.unlock() } else { lock.unlock(); c.resume() }
        }
    }

    /// `req` with the current token if it was built with `old` (never a token passed in explicitly, e.g. logout's).
    private func withCurrentToken(_ req: URLRequest, ifBuiltWith old: String?) -> URLRequest {
        guard let old, req.value(forHTTPHeaderField: "Authorization") == "Bearer \(old)", let now = token, now != old else { return req }
        var r = req
        r.setValue("Bearer \(now)", forHTTPHeaderField: "Authorization")
        return r
    }

    private static func isRegistration(_ req: URLRequest) -> Bool {
        req.httpMethod == "POST" && req.url?.path == "/api/keys/device"
    }

    /// Puts `newToken` in place only if the session that asked for it (`epoch`) is still the current one — for the
    /// device registration (§4.1), whose answer replaces the token: a sign-out while it was on its way must stay a
    /// sign-out. False (and nothing changed) when the session ended.
    @discardableResult
    func replaceToken(_ newToken: String, ifSession epoch: Int) -> Bool {
        lock.lock(); defer { lock.unlock() }
        guard _epoch == epoch else { return false }
        _token = newToken
        return true
    }

    /// The URLSession every request uses (no cookies, no cache: nothing about the person is kept by the system).
    let session: URLSession

    /// A client for `base`, signed in with `token` if given. `protocolClasses`: tests only (a stand-in server).
    init(base: String, token: String?, protocolClasses: [AnyClass]? = nil) {
        _base = base
        _token = token
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 30
        cfg.timeoutIntervalForResource = 300
        cfg.httpCookieStorage = nil
        cfg.httpShouldSetCookies = false
        cfg.urlCache = nil
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        cfg.waitsForConnectivity = false
        if let protocolClasses { cfg.protocolClasses = protocolClasses }
        session = URLSession(configuration: cfg)
    }

    // MARK: coders

    /// snake_case JSON with ISO-8601 dates (any fraction / zone; naive = UTC).
    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .custom { dec in
            let c = try dec.singleValueContainer()
            let s = try c.decode(String.self)
            guard let date = HeyTime.parse(s) else {
                throw DecodingError.dataCorruptedError(in: c, debugDescription: "Not an ISO-8601 date: \(s)")
            }
            return date
        }
        return d
    }()

    /// snake_case JSON, nil fields left out, dates as ISO-8601 UTC with milliseconds.
    static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        e.outputFormatting = [.withoutEscapingSlashes]
        e.dateEncodingStrategy = .custom { date, enc in
            var c = enc.singleValueContainer()
            try c.encode(HeyTime.iso(date))
        }
        return e
    }()

    // MARK: low level

    private static func segment(_ s: String) -> String {
        var allowed = CharacterSet.urlPathAllowed
        allowed.remove(charactersIn: "/?#")
        return s.addingPercentEncoding(withAllowedCharacters: allowed) ?? s
    }

    private func url(_ path: String, query: [URLQueryItem] = []) throws -> URL {
        guard var comps = URLComponents(string: base + path), comps.scheme != nil, comps.host != nil else {
            throw ApiError("The server address doesn't look right.")
        }
        if !query.isEmpty { comps.queryItems = (comps.queryItems ?? []) + query }
        guard let u = comps.url else { throw ApiError("The server address doesn't look right.") }
        return u
    }

    private func request(_ method: String, _ path: String, query: [URLQueryItem] = [], timeout: TimeInterval? = nil) throws -> URLRequest {
        var r = URLRequest(url: try url(path, query: query))
        r.httpMethod = method
        if let token { r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        r.setValue("application/json", forHTTPHeaderField: "Accept")
        if let timeout { r.timeoutInterval = timeout }
        return r
    }

    /// Readable text for a failed answer: the server's `detail` (string, or the first validation `msg`), else ours.
    static func errorText(code: Int, body: Data) -> String {
        if let obj = try? JSONSerialization.jsonObject(with: body) as? [String: Any] {
            if let s = obj["detail"] as? String, !s.trimmingCharacters(in: .whitespaces).isEmpty { return s }
            if let arr = obj["detail"] as? [[String: Any]], let msg = arr.first?["msg"] as? String, !msg.isEmpty { return msg }
        }
        switch code {
        case 404: return "The server address is reachable but it isn't a Hey server."
        case 502, 503, 530: return "The tunnel is up but the Hey server isn't running on the laptop."
        default: return "Something went wrong (error \(code)). Try again."
        }
    }

    /// Sends a request; returns the body of a 2xx answer, throws `ApiError` otherwise.
    func send(_ req: URLRequest) async throws -> Data { try await send(req, retried: false) }

    private func send(_ original: URLRequest, retried: Bool) async throws -> Data {
        var req = original
        let registering = Self.isRegistration(req)
        if !registering {
            // Night 2 (N2-H1): not while the token is being replaced; then with the new one.
            let before: String? = { lock.lock(); defer { lock.unlock() }; return _tokenChanging ? _tokenBeforeChange : nil }()
            if before != nil {
                await waitForTokenChange()
                req = withCurrentToken(req, ifBuiltWith: before)
            }
        }
        let sentWith = req.value(forHTTPHeaderField: "Authorization")
        let epoch = sessionEpoch
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: req)
        } catch let e as URLError {
            if e.code == .cancelled || sessionEpoch != epoch { throw CancellationError() }
            if e.code == .appTransportSecurityRequiresSecureConnection {
                throw ApiError("Use the https:// server address. iPhones only talk to Hey servers over https.")
            }
            if e.code == .badURL || e.code == .unsupportedURL { throw ApiError("The server address doesn't look right.") }
            var off = ApiError("Can't reach the server. Check the server address and that the laptop is running.")
            off.offline = true // Night 3 (IU2): the onboarding steps word this as `AppModel.offlineText`
            throw off
        }
        // Night 2: the person signed out while this was on its way — the answer belongs to nobody now.
        guard sessionEpoch == epoch else { throw CancellationError() }
        guard let http = response as? HTTPURLResponse else { throw ApiError("Can't reach the server.") }
        // Night 2 (N2-H1): a 401 for a request that went with the token the registration has just replaced is asked
        // again, once, with the new token — it was on its way before the registration finished.
        if http.statusCode == 401, !registering, !retried, let sentWith {
            await waitForTokenChange()
            if let now = token, "Bearer \(now)" != sentWith, sessionEpoch == epoch {
                var again = req
                again.setValue("Bearer \(now)", forHTTPHeaderField: "Authorization")
                return try await send(again, retried: true)
            }
        }
        guard (200..<300).contains(http.statusCode) else {
            let retry = http.statusCode == 429 ? Self.retryAfter(http.value(forHTTPHeaderField: "Retry-After")) : nil
            var e = ApiError(Self.errorText(code: http.statusCode, body: data), code: http.statusCode, retryAfter: retry)
            if http.statusCode == 409, let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                e.next = (obj["next"] as? String) ?? ((obj["detail"] as? [String: Any])?["next"] as? String)
            }
            throw e
        }
        return data
    }

    /// `Retry-After`: delay-seconds or an HTTP date → seconds from now (nil if absent / unreadable).
    static func retryAfter(_ header: String?, now: Date = Date()) -> TimeInterval? {
        guard let h = header?.trimmingCharacters(in: .whitespaces), !h.isEmpty else { return nil }
        if let secs = TimeInterval(h) { return max(0, secs) }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "GMT")
        f.dateFormat = "EEE, dd MMM yyyy HH:mm:ss zzz"
        guard let d = f.date(from: h) else { return nil }
        return max(0, d.timeIntervalSince(now))
    }

    private func decode<T: Decodable>(_ data: Data) throws -> T {
        do { return try Self.decoder.decode(T.self, from: data) } catch {
            #if DEBUG
            print("Hey Api: couldn't decode \(T.self): \(error)")
            #endif
            throw ApiError("The server sent something this version of Hey doesn't understand. Update Hey or the server.")
        }
    }

    private func body<B: Encodable>(_ r: inout URLRequest, _ value: B) throws {
        r.httpBody = try Self.encoder.encode(value)
        r.setValue("application/json; charset=utf-8", forHTTPHeaderField: "Content-Type")
    }

    /// GET → decoded JSON.
    func get<T: Decodable>(_ path: String, query: [URLQueryItem] = []) async throws -> T {
        try decode(try await send(try request("GET", path, query: query)))
    }

    /// POST/PUT/PATCH with a JSON body → decoded JSON.
    func call<B: Encodable, T: Decodable>(_ method: String, _ path: String, _ value: B, query: [URLQueryItem] = []) async throws -> T {
        var r = try request(method, path, query: query)
        try body(&r, value)
        return try decode(try await send(r))
    }

    /// POST/PUT/PATCH with a JSON body; the answer is ignored.
    func callIgnore<B: Encodable>(_ method: String, _ path: String, _ value: B, query: [URLQueryItem] = []) async throws {
        var r = try request(method, path, query: query)
        try body(&r, value)
        _ = try await send(r)
    }

    /// POST `{}` → decoded JSON.
    func postEmpty<T: Decodable>(_ path: String, query: [URLQueryItem] = []) async throws -> T {
        try await call("POST", path, EmptyBody(), query: query)
    }

    /// POST `{}`; the answer is ignored.
    func postIgnore(_ path: String, query: [URLQueryItem] = []) async throws {
        try await callIgnore("POST", path, EmptyBody(), query: query)
    }

    /// DELETE → decoded JSON.
    func delete<T: Decodable>(_ path: String) async throws -> T {
        try decode(try await send(try request("DELETE", path)))
    }

    /// DELETE; the answer is ignored.
    func deleteIgnore(_ path: String) async throws {
        _ = try await send(try request("DELETE", path))
    }

    /// GET raw bytes (attachments, avatars).
    func bytes(_ path: String, query: [URLQueryItem] = []) async throws -> Data {
        try await send(try request("GET", path, query: query, timeout: 120))
    }

    /// POST multipart/form-data → decoded JSON.
    func multipart<T: Decodable>(_ path: String, parts: [MultipartPart], query: [URLQueryItem] = []) async throws -> T {
        var r = try request("POST", path, query: query, timeout: 180)
        let boundary = "hey-" + UUID().uuidString
        r.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        var data = Data()
        for p in parts {
            data.append(Data("--\(boundary)\r\n".utf8))
            var disposition = "Content-Disposition: form-data; name=\"\(p.name)\""
            if let f = p.filename { disposition += "; filename=\"\(f)\"" }
            data.append(Data((disposition + "\r\n").utf8))
            if let t = p.contentType { data.append(Data("Content-Type: \(t)\r\n".utf8)) }
            data.append(Data("\r\n".utf8))
            data.append(p.data)
            data.append(Data("\r\n".utf8))
        }
        data.append(Data("--\(boundary)--\r\n".utf8))
        r.httpBody = data
        return try decode(try await send(r))
    }

    private struct EmptyBody: Encodable {}

    private static func photoPart(_ jpeg: Data) -> MultipartPart {
        .file("file", filename: "photo.jpg", contentType: "image/jpeg", data: jpeg)
    }

    private func s(_ v: String) -> String { Self.segment(v) }

    // MARK: endpoints — health & sign-in

    /// `GET /api/health`; throws if it isn't a Hey server.
    func health() async throws -> Health {
        let h: Health = try await get("/api/health")
        if !h.ok { throw ApiError("That address answered, but it isn't a Hey server.") }
        return h
    }

    /**
     * Night 3 (SEC4): `GET /api/health` at another `address`, WITHOUT the bearer token, and without touching `base`.
     * Settings ▸ Server ▸ Change used to set `base` first and check after — so the session token went to whatever
     * address was typed (a typo, or one a "support" message dictated) with the check itself, and every request made
     * meanwhile (refreshes, the socket) followed it there.
     */
    func health(at address: String) async throws -> Health {
        guard let u = URL(string: address + "/api/health"), u.host != nil else { throw ApiError("The server address doesn't look right.") }
        var r = URLRequest(url: u)
        r.httpMethod = "GET"
        r.setValue("application/json", forHTTPHeaderField: "Accept")
        let h: Health = try decode(try await send(r))
        if !h.ok { throw ApiError("That address answered, but it isn't a Hey server.") }
        return h
    }

    /// Night 3 (SEC4): release builds talk to https:// servers only (`nil` = fine, else what to tell the person). A
    /// debug build may use http:// to a laptop on the Wi-Fi (CI and development).
    static func insecureAddressProblem(_ address: String, debug: Bool = Api.isDebugBuild) -> String? {
        if debug || address.lowercased().hasPrefix("https://") { return nil }
        return "Use the https:// server address. Hey only talks to servers over https."
    }

    /// True in a Debug build.
    static var isDebugBuild: Bool {
        #if DEBUG
        return true
        #else
        return false
        #endif
    }

    /// `GET /api/geo` — the country this phone appears to be in (best effort).
    func geo() async throws -> GeoOut { try await get("/api/geo") }

    /// `GET /api/countries` — the dial-code list from the server.
    func countries() async throws -> [CountryEntry] { try await get("/api/countries") }

    /**
     * Asks for a sign-in code. 7.3 F: `intent` says which of the first screen's two buttons was pressed, so the
     * server can refuse the wrong one (404 "No Hey account on this number." / 409 "This number already has a Hey
     * account."). A server from before 7.3 forbids the extra field, so a 422 that says exactly that is retried
     * without it (`AuthIntent.shouldRetryWithoutIntent`) — the person never sees it.
     */
    func start(phone: String, intent: AuthIntent? = nil) async throws -> StartOut {
        do {
            return try await call("POST", "/api/auth/start", StartIn(phone: phone, intent: intent?.rawValue))
        } catch let e as ApiError where intent != nil && AuthIntent.shouldRetryWithoutIntent(e) {
            return try await call("POST", "/api/auth/start", StartIn(phone: phone))
        }
    }
    /**
     * Checks the code → token + me. 8.0 A: `terms_version` records which Terms the checkbox was ticked for. A server
     * from before 8.0 forbids the extra field (422 "Extra inputs are not permitted"), and a person must never be
     * stuck on the code step over it, so that one refusal is retried without the field
     * (`Legal.shouldRetryWithoutTermsVersion`) — exactly as `start` does for 7.3 F's `intent`.
     */
    func verify(_ body: VerifyIn) async throws -> AuthOut {
        do {
            return try await call("POST", "/api/auth/verify", body)
        } catch let e as ApiError where body.termsVersion != nil && Legal.shouldRetryWithoutTermsVersion(e) {
            return try await call("POST", "/api/auth/verify", VerifyIn(phone: body.phone, code: body.code))
        }
    }
    /// Ends this token on the server.
    func logout() async throws { try await postIgnore("/api/auth/logout") }

    /// Night 2: ends `token` on the server — for sign-out, which clears `self.token` before this request can be built
    /// (it runs in a Task after `signOut` returns), so the token has to travel with the call.
    func logout(token: String) async throws {
        var r = try request("POST", "/api/auth/logout")
        r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        try body(&r, EmptyBody())
        _ = try await send(r)
    }

    /// 8.0 A: `GET /api/legal/version` — the version strings `/legal/terms` and `/legal/privacy` declare. Needs no
    /// token (it is read on the sign-in screen).
    func legalVersions() async throws -> LegalVersions { try await get("/api/legal/version") }

    /// 8.0 A: `POST /api/legal/accept` — records the tick for an app that is ALREADY signed in (the "We've updated
    /// our Terms" screen). Sending a version that is already stored changes nothing.
    func acceptTerms(version: String) async throws -> TermsAcceptOut {
        try await call("POST", "/api/legal/accept", TermsAcceptIn(termsVersion: version))
    }

    // MARK: my profile

    /// `GET /api/me`.
    func me() async throws -> Me { try await get("/api/me") }
    /// `PATCH /api/me`.
    func patchMe(_ patch: MePatch) async throws -> Me { try await call("PATCH", "/api/me", patch) }
    /// `GET /api/username/check?u=`.
    func checkUsername(_ u: String) async throws -> UsernameCheck {
        try await get("/api/username/check", query: [URLQueryItem(name: "u", value: u)])
    }
    /// `POST /api/me/avatar` (JPEG).
    func setAvatar(jpeg: Data) async throws -> Me { try await multipart("/api/me/avatar", parts: [Self.photoPart(jpeg)]) }
    /// `DELETE /api/me/avatar`.
    func removeAvatar() async throws -> Me { try await delete("/api/me/avatar") }
    /// `GET /api/users/{id}/avatar` bytes.
    func avatar(userId: String) async throws -> Data { try await bytes("/api/users/\(s(userId))/avatar") }

    // MARK: identity verification (6.0, prod/VERIFY-CONTRACT.md)

    /// The server's words for the two refusals every verification endpoint can give, made consistent: 429 → "Too many
    /// attempts. Try again later." (with `retryAfter`), 403 (not suspended) → "Only your phone can do this."
    private func verifying<T>(_ body: () async throws -> T) async throws -> T {
        do { return try await body() } catch let e as ApiError {
            if e.code == 429 { throw ApiError(Self.tooManyAttempts, code: 429, retryAfter: e.retryAfter) }
            if e.code == 403 && !e.message.contains("suspended") && e.message.hasPrefix("Something went wrong") {
                throw ApiError(Self.phoneOnly, code: 403)
            }
            throw e
        }
    }

    /// 429 text for the verification endpoints.
    static let tooManyAttempts = "Too many attempts. Try again later."
    /// 403 text when a browser token tries to verify.
    static let phoneOnly = "Only your phone can do this."

    private static func framesParts(sessionId: String, frames: [FaceFrame]) throws -> [MultipartPart] {
        let meta = FaceMeta(frames: frames.map { FaceMeta.Frame(step: $0.step) })
        var parts: [MultipartPart] = [
            .field("session_id", sessionId),
            .field("meta", String(decoding: try JSONEncoder().encode(meta), as: UTF8.self)),
        ]
        for (i, f) in frames.enumerated() {
            parts.append(.file("frame_\(i)", filename: "frame_\(i).jpg", contentType: "image/jpeg", data: f.jpeg))
        }
        return parts
    }

    /// `POST /api/verify/consent {"version": …}` — biometric consent, required before any upload.
    func verifyConsent(version: String = verifyConsentVersion) async throws {
        try await verifying { let _: OkOut = try await call("POST", "/api/verify/consent", VerifyConsentIn(version: version)) }
    }
    /// `POST /api/verify/face/start` → session id + challenge steps (front first, blink last).
    func faceStart() async throws -> FaceStartOut { try await verifying { try await postEmpty("/api/verify/face/start") } }
    /// `POST /api/verify/face/pose` (6.0.1; multipart: session_id, step, frame = one JPEG ≤ 320 px, ≤ 60 KB,
    /// unmirrored) → the server's live verdict. 409 → `ApiError.next` is the step the server is on.
    func facePose(sessionId: String, step: String, frame: Data) async throws -> PoseOut {
        var r = try request("POST", "/api/verify/face/pose", timeout: 10)
        let boundary = "hey-" + UUID().uuidString
        r.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        var body = Data()
        for (name, value) in [("session_id", sessionId), ("step", step)] {
            body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"\r\n\r\n\(value)\r\n".utf8))
        }
        body.append(Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"frame\"; filename=\"frame.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n".utf8))
        body.append(frame)
        body.append(Data("\r\n--\(boundary)--\r\n".utf8))
        r.httpBody = body
        let req = r
        return try await verifying { try decode(try await send(req)) }
    }
    /// `POST /api/verify/face` (multipart: session_id, meta, frame_0…frame_N) → passed | failed | retry.
    func faceVerify(sessionId: String, frames: [FaceFrame]) async throws -> FaceResult {
        let parts = try Self.framesParts(sessionId: sessionId, frames: frames)
        return try await verifying { try await multipart("/api/verify/face", parts: parts) }
    }
    /// `POST /api/verify/face/check` (same body, new session) → does this face match the stored template?
    func faceCheck(sessionId: String, frames: [FaceFrame]) async throws -> FaceCheckOut {
        let parts = try Self.framesParts(sessionId: sessionId, frames: frames)
        return try await verifying { try await multipart("/api/verify/face/check", parts: parts) }
    }
    /// `POST /api/verify/id` (multipart: doc_type, front, optional back; JPEG ≤ 2000 px, ≤ 3 MB). Needs the face passed.
    func verifyId(docType: IdDocType, front: Data, back: Data?) async throws -> IdResult {
        var parts: [MultipartPart] = [
            .field("doc_type", docType.rawValue),
            .file("front", filename: "front.jpg", contentType: "image/jpeg", data: front),
        ]
        if let back { parts.append(.file("back", filename: "back.jpg", contentType: "image/jpeg", data: back)) }
        return try await verifying { try await multipart("/api/verify/id", parts: parts) }
    }
    /**
     * 7.3 D `POST /api/verify/recover {"token": …, "confirm": "DELETE"}` — the ID is on another account that is the
     * same person: delete that OLD account completely (chats, messages, groups, connections — like `DELETE /api/me`)
     * and verify this one. The token is single-use, 15 minutes, bound to both accounts.
     */
    func verifyRecover(token: String) async throws -> IdResult {
        try await verifying { try await call("POST", "/api/verify/recover", RecoverIn(token: token)) }
    }
    /// `GET /api/verify/status`.
    func verifyStatus() async throws -> VerifyStatus { try await verifying { try await get("/api/verify/status") } }

    // MARK: alias

    /// My invite code + QR text.
    func alias() async throws -> Alias { try await get("/api/alias") }
    /// A new code; the old one stops working.
    func rotateAlias() async throws -> Alias { try await postEmpty("/api/alias/rotate") }
    /// Pauses / resumes my code.
    func setAliasEnabled(_ enabled: Bool) async throws -> Alias { try await call("PATCH", "/api/alias", AliasPatch(enabled: enabled)) }

    // MARK: people & requests

    /// Search (`q` may be empty: suggestions).
    func people(query: String) async throws -> [Person] { try await get("/api/people", query: [URLQueryItem(name: "q", value: query)]) }
    /// Someone's profile.
    func profile(userId: String) async throws -> Profile { try await get("/api/people/\(s(userId))") }
    /// Incoming + outgoing requests.
    func requests() async throws -> Requests { try await get("/api/requests") }
    /// Request by user id.
    func sendRequest(to: String) async throws -> Person { try await call("POST", "/api/requests", RequestIn(to: to)) }
    /// Request by invite alias.
    func sendRequest(alias: String) async throws -> Person { try await call("POST", "/api/requests", RequestIn(alias: alias)) }
    /// Accept a request.
    func accept(requestId: String) async throws -> Person { try await postEmpty("/api/requests/\(s(requestId))/accept") }
    /// Decline a request.
    func decline(requestId: String) async throws { try await postIgnore("/api/requests/\(s(requestId))/decline") }
    /// Cancel my request.
    func cancel(requestId: String) async throws { try await postIgnore("/api/requests/\(s(requestId))/cancel") }
    /// Block.
    func block(userId: String) async throws { try await postIgnore("/api/users/\(s(userId))/block") }
    /// Unblock.
    func unblock(userId: String) async throws { try await postIgnore("/api/users/\(s(userId))/unblock") }
    /// People I blocked.
    func blocks() async throws -> [Person] { try await get("/api/blocks") }

    // MARK: contacts & permissions

    /// The chat list.
    func conversations() async throws -> [Conversation] { try await get("/api/conversations") }
    /// Disconnect.
    func removeContact(userId: String) async throws { try await postIgnore("/api/contacts/\(s(userId))/remove") }
    /// What we allow each other.
    func permissions(userId: String) async throws -> Permissions { try await get("/api/contacts/\(s(userId))/permissions") }
    /// Change what I allow them.
    func setPermissions(userId: String, _ patch: PolicyPatch) async throws -> Permissions {
        try await call("PATCH", "/api/contacts/\(s(userId))/permissions", patch)
    }

    // MARK: messages

    /// A page of a 1:1 chat, newest `limit` before message id `before` (nil = latest). The server returns oldest first.
    func messages(userId: String, limit: Int = 100, before: Int? = nil) async throws -> [Message] {
        var q = [URLQueryItem(name: "limit", value: String(limit))]
        if let before { q.append(URLQueryItem(name: "before", value: String(before))) }
        return try await get("/api/messages/\(s(userId))", query: q)
    }
    /// Send (envelopes only, §5.2).
    func send(_ body: MessageIn) async throws -> Message { try await call("POST", "/api/messages", body) }
    /// Read receipts up to a message id.
    func markRead(withUser: String, upTo: Int) async throws { try await callIgnore("POST", "/api/messages/read", ReadIn(withUser: withUser, upTo: upTo)) }
    /// A view-once photo was seen.
    func markOpened(messageId: Int) async throws -> Message { try await postEmpty("/api/messages/\(messageId)/opened") }
    /// Delete for everyone (or cancel a scheduled one).
    func deleteMessage(messageId: Int) async throws -> Message { try await delete("/api/messages/\(messageId)") }
    /**
     * 7.3 B: a view-once photo was destroyed while open — a camera was pointed at it, or a screenshot was taken —
     * or (7.3 A) it was opened with no room check at all because the camera permission is off. The sender gets a
     * live event and a red row in the chat.
     *
     * The contract names `camera | screenshot`; `unchecked` is newer. A server that validates the enum strictly
     * answers 422, and the sender must not lose the warning over a word, so it is sent again as the nearest reason
     * the contract does name (`ViewOnceFlag.fallback`).
     */
    func flagMessage(messageId: Int, reason: ViewOnceFlag = .camera) async throws -> Message {
        do {
            return try await call("POST", "/api/messages/\(messageId)/flag", FlagIn(reason: reason.rawValue))
        } catch let e as ApiError where ViewOnceFlag.reasonRefused(e) && reason.fallback != nil {
            guard let near = reason.fallback else { throw e }
            return try await call("POST", "/api/messages/\(messageId)/flag", FlagIn(reason: near.rawValue))
        }
    }

    /**
     * Uploads an attachment for one contact. `kind`: image | viewonce | file | audio | video (the server checks their
     * permissions with it). Since v5 the bytes are the encrypted blob (§2.2): octet-stream, name "blob".
     */
    func upload(to: String, blob: Data, kind: String, durationMs: Int = 0) async throws -> UploadOut {
        try await multipart("/api/attachments", parts: [
            .field("to", to),
            .field("kind", kind),
            .field("duration_ms", String(durationMs)),
            .file("file", filename: "blob", contentType: "application/octet-stream", data: blob),
        ])
    }

    /// An attachment's (encrypted) bytes.
    func attachment(id: String) async throws -> Data { try await bytes("/api/attachments/\(s(id))") }

    // MARK: linked devices & keys

    /// Every non-revoked device of mine.
    func devices() async throws -> [Device] { try await get("/api/devices") }
    /// Approve a scanned `hey://link/…` QR.
    func approveLink(code: String) async throws -> LinkApproveOut { try await call("POST", "/api/devices/link/approve", LinkApproveIn(code: code)) }
    /// This token's device (the phone once it registered its keys), or nil.
    func currentDevice() async throws -> Device? { try await get("/api/devices/current") }
    /// Sign a device out.
    func revokeDevice(id: String) async throws { try await deleteIgnore("/api/devices/\(s(id))") }
    /// §4.1: register this phone's keys → device + new token.
    func registerDevice(_ body: DeviceKeysIn) async throws -> DeviceRegisterOut { try await call("POST", "/api/keys/device", body) }
    /// §4.2: certify a linked browser.
    func certify(deviceId: String, cert: String) async throws -> Device { try await call("POST", "/api/keys/certify", CertifyIn(deviceId: deviceId, cert: cert)) }
    /// §4.3: rotate my prekey.
    func rotatePrekey(_ body: PrekeyIn) async throws -> Device { try await call("POST", "/api/keys/prekey", body) }
    /// §5.1: someone's key bundle.
    func keys(userId: String) async throws -> KeyBundle { try await get("/api/keys/\(s(userId))") }
    /// §3: every member's bundle.
    func groupKeys(groupId: String) async throws -> [KeyBundle] { try await get("/api/groups/\(s(groupId))/keys") }

    // MARK: groups & communities

    /// My groups and communities (with their groups).
    func groups() async throws -> [HeyGroup] { try await get("/api/groups") }
    /// One group.
    func group(id: String) async throws -> HeyGroup { try await get("/api/groups/\(s(id))") }
    /// Create a group or community.
    func createGroup(_ body: GroupIn) async throws -> HeyGroup { try await call("POST", "/api/groups", body) }
    /// Rename / describe / set disappearing (admins).
    func editGroup(id: String, _ patch: GroupPatch) async throws -> HeyGroup { try await call("PATCH", "/api/groups/\(s(id))", patch) }
    /// Members.
    func groupMembers(id: String) async throws -> [GroupMember] { try await get("/api/groups/\(s(id))/members") }
    /// Add members.
    func addGroupMembers(id: String, members: [String]) async throws -> [GroupMember] {
        try await call("POST", "/api/groups/\(s(id))/members", MembersIn(members: members))
    }
    /// Join a community group.
    func joinGroup(id: String) async throws -> HeyGroup { try await postEmpty("/api/groups/\(s(id))/join") }
    /// Leave.
    func leaveGroup(id: String) async throws { try await postIgnore("/api/groups/\(s(id))/leave") }
    /// Remove a member (admins).
    func removeGroupMember(id: String, userId: String) async throws { try await postIgnore("/api/groups/\(s(id))/members/\(s(userId))/remove") }
    /// Make a member admin (admins).
    func makeGroupAdmin(id: String, userId: String) async throws { try await postIgnore("/api/groups/\(s(id))/members/\(s(userId))/admin") }
    /// A page of a group chat (oldest first), newest `limit` before `before`.
    func groupMessages(id: String, limit: Int = 100, before: Int? = nil) async throws -> [GroupMessage] {
        var q = [URLQueryItem(name: "limit", value: String(limit))]
        if let before { q.append(URLQueryItem(name: "before", value: String(before))) }
        return try await get("/api/groups/\(s(id))/messages", query: q)
    }
    /// Send to a group (envelopes for every member device, §3).
    func sendGroupMessage(id: String, _ body: GroupMessageIn) async throws -> GroupMessage { try await call("POST", "/api/groups/\(s(id))/messages", body) }
    /// Read marker.
    func markGroupRead(id: String, upTo: Int) async throws { try await postIgnore("/api/groups/\(s(id))/read", query: [URLQueryItem(name: "up_to", value: String(upTo))]) }
    /// Delete for everyone (or cancel my scheduled one).
    func deleteGroupMessage(id: String, messageId: Int) async throws -> GroupMessage { try await delete("/api/groups/\(s(id))/messages/\(messageId)") }
    /// HeyGroup photo bytes.
    func groupAvatar(id: String) async throws -> Data { try await bytes("/api/groups/\(s(id))/avatar") }
    /// Set the group photo (JPEG).
    func setGroupAvatar(id: String, jpeg: Data) async throws -> HeyGroup { try await multipart("/api/groups/\(s(id))/avatar", parts: [Self.photoPart(jpeg)]) }
    /// A group attachment's (encrypted) bytes.
    func groupAttachment(id: String, attachmentId: String) async throws -> Data { try await bytes("/api/groups/\(s(id))/attachments/\(s(attachmentId))") }
    /// Upload an encrypted group attachment blob.
    func uploadGroupFile(id: String, blob: Data, kind: String, durationMs: Int = 0) async throws -> UploadOut {
        try await multipart("/api/groups/\(s(id))/attachments",
                            parts: [.file("file", filename: "blob", contentType: "application/octet-stream", data: blob)],
                            query: [URLQueryItem(name: "kind", value: kind), URLQueryItem(name: "duration_ms", value: String(durationMs))])
    }
    /// Who is in a group's Fun Room right now.
    func groupWorld(id: String) async throws -> [WorldUser] { try await get("/api/groups/\(s(id))/world") }

    // MARK: 5.1

    /// §1 disappearing timer for a 1:1 chat (groups: `editGroup` with `disappearingSeconds`).
    func setDisappearing(userId: String, seconds: Int) async throws {
        try await callIgnore("PUT", "/api/conversations/\(s(userId))/disappearing", DisappearIn(seconds: seconds))
    }
    /// §4 pin a 1:1 message.
    func pinMessage(messageId: Int) async throws { try await postIgnore("/api/messages/\(messageId)/pin") }
    /// §4 unpin.
    func unpinMessage(messageId: Int) async throws { try await deleteIgnore("/api/messages/\(messageId)/pin") }
    /// §4 pin a group message.
    func pinGroupMessage(groupId: String, messageId: Int) async throws { try await postIgnore("/api/groups/\(s(groupId))/messages/\(messageId)/pin") }
    /// §4 unpin a group message.
    func unpinGroupMessage(groupId: String, messageId: Int) async throws { try await deleteIgnore("/api/groups/\(s(groupId))/messages/\(messageId)/pin") }
    /// §7 my pending scheduled messages, soonest first.
    func scheduled() async throws -> [ScheduledOut] { try await get("/api/messages/scheduled") }
    /// §7 deliver a scheduled 1:1 message now.
    func sendNow(messageId: Int) async throws -> Message { try await postEmpty("/api/messages/\(messageId)/send-now") }
    /// §7 cancel a scheduled 1:1 message.
    func cancelScheduled(messageId: Int) async throws { try await deleteIgnore("/api/messages/\(messageId)") }
    /// §7 deliver a scheduled group message now.
    func sendGroupNow(groupId: String, messageId: Int) async throws -> GroupMessage { try await postEmpty("/api/groups/\(s(groupId))/messages/\(messageId)/send-now") }
    /// §7 cancel a scheduled group message.
    func cancelGroupScheduled(groupId: String, messageId: Int) async throws { try await deleteIgnore("/api/groups/\(s(groupId))/messages/\(messageId)") }
    /// §5 SOS settings.
    func sos() async throws -> Sos { try await get("/api/me/sos") }
    /// §5 set the SOS period (0 = off).
    func setSos(afterSeconds: Int) async throws -> Sos { try await call("PUT", "/api/me/sos", SosIn(afterSeconds: afterSeconds)) }
    /// §5 "I'm here".
    func sosCheckin() async throws -> Sos { try await postEmpty("/api/me/sos/checkin") }
    /// §5 wipe now.
    func sosWipeNow() async throws -> WipeOut { try await call("POST", "/api/me/sos/wipe-now", WipeNowIn()) }
    /// §9 the server follows a link's redirects.
    func resolveLink(url: String) async throws -> LinkResolveOut { try await call("POST", "/api/links/resolve", LinkResolveIn(url: url)) }

    // MARK: calls

    /// STUN/TURN servers.
    func iceServers() async throws -> [IceServer] { try await get("/api/calls/ice") }
    /// Call history.
    func callHistory() async throws -> [Call] { try await get("/api/calls") }
    /// The call ringing / running now, if any.
    func activeCall() async throws -> Call? { try await get("/api/calls/active") }
    /// Start a call.
    func startCall(to: String, video: Bool) async throws -> Call { try await call("POST", "/api/calls", CallIn(to: to, kind: video ? "video" : "audio")) }
    /// Answer.
    func answerCall(id: String) async throws -> Call { try await postEmpty("/api/calls/\(s(id))/answer") }
    /// Decline.
    func declineCall(id: String) async throws -> Call { try await postEmpty("/api/calls/\(s(id))/decline") }
    /// Hang up.
    func endCall(id: String) async throws -> Call { try await postEmpty("/api/calls/\(s(id))/end") }

    // MARK: live

    /// `wss://…/api/ws?token=…` for the current base + token, or nil when signed out / no address.
    func webSocketURL() -> URL? {
        guard let t = token else { return nil }
        let b = base
        let wsBase: String
        if b.hasPrefix("https://") { wsBase = "wss://" + b.dropFirst("https://".count) }
        else if b.hasPrefix("http://") { wsBase = "ws://" + b.dropFirst("http://".count) }
        else { return nil }
        guard var comps = URLComponents(string: wsBase + "/api/ws") else { return nil }
        comps.queryItems = [URLQueryItem(name: "token", value: t)]
        return comps.url
    }

    // MARK: server address

    /**
     * Turns what the person typed or pasted into "https://host[:port]" (no path, no trailing slash) — the same rules
     * as Android's `Api.cleanAddress`: spaces dropped; no scheme → https (http only for localhost / bare IPv4, which iOS
     * then refuses under ATS); everything after the host (path, query) dropped. A pasted
     * "https://quiet-lake-1234.trycloudflare.com/docs" → "https://quiet-lake-1234.trycloudflare.com".
     */
    static func cleanAddress(_ input: String) -> String {
        var s = input.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: " ", with: "")
        if s.isEmpty { return "" }
        let lower = s.lowercased()
        if !lower.hasPrefix("http://") && !lower.hasPrefix("https://") {
            let host = s.split(separator: "/", maxSplits: 1, omittingEmptySubsequences: false).first.map(String.init) ?? s
            let bare = host.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false).first.map(String.init) ?? host
            let isIPv4 = bare.range(of: #"^\d+\.\d+\.\d+\.\d+$"#, options: .regularExpression) != nil
            s = ((bare == "localhost" || isIPv4) ? "http://" : "https://") + s
        }
        guard let sep = s.range(of: "://") else { return s }
        let scheme = s[s.startIndex..<sep.lowerBound].lowercased()
        var rest = String(s[sep.upperBound...])
        if let cut = rest.firstIndex(where: { $0 == "/" || $0 == "?" || $0 == "#" }) { rest = String(rest[rest.startIndex..<cut]) }
        return "\(scheme)://\(rest)"
    }
}
