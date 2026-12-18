import Foundation

/**
 * 8.0 A — the Terms and Privacy Policy consent both stores require (prod/VERIFY-CONTRACT.md "8.0 — store readiness").
 *
 * Until 7.3 the sign-in screen carried only a passive line ("By continuing you agree…"). The owner asked for a real
 * checkbox, so this is what the screens now use:
 *  - `TermsConsent` is the checkbox's state: never pre-ticked, it blocks Continue until ticked, and `reset()` on
 *    sign-out forgets the tick (the stores require a fresh, deliberate act, not a remembered one);
 *  - `Legal.url` builds the links behind the two words, pointing at the pages the store listing links to as well;
 *  - the accepted version rides with the code (`POST /api/auth/verify` → `terms_version`) so the server can store
 *    `User.terms_accepted_version`, and re-accepting a changed version goes to `POST /api/legal/accept`
 *    (`Api.acceptTerms`) — NOT `PATCH /api/me`, which does not take `terms_version` and answers 422.
 *
 * Everything here is pure, so the rules are tested without a view or a server (HeyTests/CoreTests "8.0 A").
 * The biometric consent for the face / ID checks (6.0) stays separate and additional: one never implies the other.
 */
enum Legal {

    /// A public page the Hey server serves. `terms` and `privacy` are the two the checkbox links to; `support` is the
    /// published contact information App Store guideline 1.2 asks for (Settings → About).
    enum Page: String, CaseIterable, Identifiable {
        case terms
        case privacy
        case support

        var id: String { rawValue }

        /// The words shown in the checkbox line and in Settings.
        var title: String {
            switch self {
            case .terms: return "Terms"
            case .privacy: return "Privacy Policy"
            case .support: return "Support"
            }
        }

        /// The path on the Hey server.
        var path: String { "/legal/\(rawValue)" }
    }

    /**
     * The version recorded when the server hasn't answered `GET /api/legal/version` (it is older than 8.0, or it was
     * unreachable just then). Date-based, like the pages' own version strings: the server compares it with the
     * current one, so a stale value only means the person is asked again — never that consent is lost.
     *
     * Keep this in step with `LEGAL_UPDATED` and the version the server's legal pages declare.
     */
    static let fallbackVersion = "2026-12-16"

    /// The link behind "Terms" / "Privacy Policy" for `server` (cleaned first, as pasted addresses carry a path).
    /// Nil while there is no address yet, so the screens can fall back to plain, unlinked words.
    static func url(_ page: Page, server: String) -> URL? {
        let base = Api.cleanAddress(server)
        guard !base.isEmpty else { return nil }
        return URL(string: base + page.path)
    }

    /// True when the server says the version this account accepted is not the current one (8.0 A: show the
    /// "We've updated our Terms" screen before the person goes on). A server that doesn't send `terms_current`
    /// decodes to `true` and never asks.
    static func needsReconsent(_ me: Me?) -> Bool {
        guard let me else { return false }
        return !me.termsCurrent
    }

    /// A server from before 8.0 forbids fields it doesn't know (422 "Extra inputs are not permitted"): the code must
    /// still verify, so it is sent again without `terms_version` rather than leaving the person stuck on the code
    /// step. Only that one refusal — a wrong code or a bad number is never retried as if the field were the problem.
    static func shouldRetryWithoutTermsVersion(_ error: ApiError) -> Bool {
        guard error.code == 422 else { return false }
        let t = error.message.lowercased()
        return t.contains("extra inputs are not permitted") || t.contains("extra fields not permitted")
    }
}

/**
 * The sign-in checkbox: "I agree to the Terms and Privacy Policy".
 *
 * 8.0 A: it starts UNTICKED, Continue is blocked while it is, and the tick is not remembered across a sign-out.
 * `version` is what `GET /api/legal/version` said (best effort); `versionToRecord` is what travels with the code.
 */
struct TermsConsent: Equatable {
    /// The box is ticked. Never true to begin with.
    private(set) var accepted = false
    /// The current Terms version from the server, or nil until it answers.
    var version: String?

    /// A fresh, unticked checkbox.
    init() {}

    /// Ticks / unticks the box.
    mutating func toggle() { accepted.toggle() }

    /// Sign-out: forget the tick (the version may be kept — it is not personal).
    mutating func reset() { accepted = false }

    /// Continue must stay disabled.
    var blocksContinue: Bool { !accepted }

    /// The version string sent with the code: the server's, or the built-in fallback.
    var versionToRecord: String {
        let v = (version ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        return v.isEmpty ? Legal.fallbackVersion : v
    }
}
