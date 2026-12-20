import XCTest
@testable import Hey

/// Models / JSON, time parsing, the server address cleaner, the app PIN hash, and an offline E2EE round trip
/// (two phones, KeyStore in memory, bundles built locally) through the same E2ee actor the app uses.
final class CoreTests: XCTestCase {

    // ---- dates ----

    func testIsoParsingAcceptsEveryServerForm() throws {
        let base = try XCTUnwrap(HeyTime.parse("2026-11-17T09:00:00Z"))
        XCTAssertEqual(HeyTime.parse("2026-11-17T09:00:00+00:00"), base)
        XCTAssertEqual(HeyTime.parse("2026-11-17T09:00:00"), base, "naive means UTC")
        XCTAssertEqual(HeyTime.parse("2026-11-17T14:30:00+05:30"), base)
        XCTAssertEqual(HeyTime.parse("2026-11-17T09:00:00.123456")?.timeIntervalSince(base) ?? 0, 0.123456, accuracy: 0.000001)
        XCTAssertEqual(HeyTime.parse("2026-11-17T09:00:00.5Z")?.timeIntervalSince(base) ?? 0, 0.5, accuracy: 0.000001)
        XCTAssertEqual(HeyTime.parse("2026-11-17 09:00:00+0000"), base)
        XCTAssertNil(HeyTime.parse("yesterday"))
        XCTAssertNil(HeyTime.parse("2026-11-17T09:00:00Zjunk"))
        XCTAssertEqual(HeyTime.iso(base), "2026-11-17T09:00:00.000Z")
    }

    // ---- models ----

    func testMessageJsonWithFiveOneFieldsDecodes() throws {
        let json = """
        {"id": 41, "sender_id": "u1", "recipient_id": "u2", "kind": "text", "text": null,
         "envelope": {"dev": "u2", "from_dev": "u1", "eph": "e", "spk": 1, "n": "n", "c": "c"},
         "attachment_id": null, "filename": null, "size": 0, "duration_ms": 0,
         "created_at": "2026-11-17T09:00:00.123456", "read": false, "opened": false, "deleted": false, "flag": null,
         "expires_at": "2026-11-17T18:30:00Z", "scheduled": false, "deliver_at": null}
        """
        let m = try Api.decoder.decode(Message.self, from: Data(json.utf8))
        XCTAssertEqual(m.id, 41)
        XCTAssertEqual(m.envelope?.fromDev, "u1")
        XCTAssertNotNil(m.expiresAt)
        XCTAssertFalse(m.scheduled)
        // an older (5.0) server: no 5.1 fields at all, nulls where Android coerces defaults
        let old = """
        {"id": 7, "sender_id": "u1", "recipient_id": "u2", "kind": "image", "envelope": null, "attachment_id": "a1",
         "created_at": "2026-11-17T09:00:00", "read": null, "opened": false}
        """
        let o = try Api.decoder.decode(Message.self, from: Data(old.utf8))
        XCTAssertFalse(o.read)
        XCTAssertFalse(o.deleted)
        XCTAssertNil(o.expiresAt)
        XCTAssertEqual(o.size, 0)
    }

    func testConversationGroupAndBundleDecode() throws {
        let conv = """
        [{"contact": {"id": "u2", "name": "Aarav Mehta", "username": "aarav", "headline": "", "company": "Peacehaven",
                      "title": "CEO", "verified": true, "has_avatar": false, "online": true, "last_seen": null,
                      "connected_at": "2026-11-01T10:00:00+00:00", "via": "alias", "pair_alias": "x",
                      "mine": {"allow_messages": true}, "theirs": {"require_face": true}},
          "last_message": null, "unread": 2, "disappearing_seconds": 86400, "pinned_message_id": 41}]
        """
        let list = try Api.decoder.decode([Conversation].self, from: Data(conv.utf8))
        XCTAssertEqual(list.first?.contact.first, "Aarav")
        XCTAssertEqual(list.first?.contact.roleLine, "CEO · Peacehaven")
        XCTAssertEqual(list.first?.contact.theirs.requireFace, true)
        XCTAssertEqual(list.first?.contact.theirs.allowMessages, true, "missing policy fields default to allowed")
        XCTAssertEqual(list.first?.disappearingSeconds, 86400)
        XCTAssertEqual(list.first?.pinnedMessageId, 41)

        let group = """
        {"id": "g1", "name": "Board", "description": "", "kind": "community", "parent_id": null, "has_avatar": false,
         "created_by": "u1", "created_at": "2026-11-01T10:00:00", "member_count": 3, "my_role": "admin", "unread": 0,
         "last_message": {"id": 77, "group_id": "g1", "sender_id": null, "sender_name": "", "kind": "system",
                          "text": "Aarav joined", "envelope": null, "attachment_id": null, "created_at": "2026-11-01T10:00:00"},
         "groups": [{"id": "g2", "name": "Ops", "description": "", "kind": "group", "parent_id": "g1", "has_avatar": false,
                     "created_by": "u1", "created_at": "2026-11-01T10:00:00", "member_count": 2, "my_role": null}],
         "disappearing_seconds": 0, "pinned_message_id": null}
        """
        let g = try Api.decoder.decode(HeyGroup.self, from: Data(group.utf8))
        XCTAssertTrue(g.isCommunity)
        XCTAssertTrue(g.isAdmin)
        XCTAssertEqual(g.groups.first?.isMember, false)
        XCTAssertEqual(g.lastMessage?.text, "Aarav joined")

        let bundle = """
        {"user_id": "u2", "identity_pk": null, "devices": []}
        """
        let b = try Api.decoder.decode(KeyBundle.self, from: Data(bundle.utf8))
        XCTAssertNil(b.identityPk)
        XCTAssertTrue(b.devices.isEmpty)
    }

    func testRequestBodiesAreSnakeCaseWithoutNulls() throws {
        let env = Envelope(dev: "u2", fromDev: "u1", eph: "e", spk: 1, n: "n", c: "c")
        let body = MessageIn(to: "u2", kind: "text", attachmentId: nil, envelopes: [env],
                             deliverAt: HeyTime.parse("2026-11-17T13:00:00Z"))
        let o = try XCTUnwrap(JSONSerialization.jsonObject(with: try Api.encoder.encode(body)) as? [String: Any])
        XCTAssertEqual(Set(o.keys), ["to", "kind", "envelopes", "deliver_at"], "nil fields are left out (the server forbids extras)")
        XCTAssertEqual(o["deliver_at"] as? String, "2026-11-17T13:00:00.000Z")
        let patch = try XCTUnwrap(JSONSerialization.jsonObject(with: try Api.encoder.encode(MePatch(readReceipts: false))) as? [String: Any])
        XCTAssertEqual(patch.count, 1)
        XCTAssertEqual(patch["read_receipts"] as? Bool, false)
    }

    // MARK: 6.0 verification (prod/VERIFY-CONTRACT.md)

    func testVerifyAnswersDecode() throws {
        let start = try Api.decoder.decode(FaceStartOut.self, from: Data(#"{"session_id":"s1","challenges":["front","turn_right","turn_left","blink"],"expires_in":120}"#.utf8))
        XCTAssertEqual(start.sessionId, "s1")
        XCTAssertEqual(start.challenges, ["front", "turn_right", "turn_left", "blink"])
        XCTAssertEqual(start.expiresIn, 120)

        let face = try Api.decoder.decode(FaceResult.self, from: Data(#"{"status":"retry","reason":"Move closer","liveness":0.4,"quality":0.7}"#.utf8))
        XCTAssertTrue(face.canRetry)
        XCTAssertEqual(face.reason, "Move closer")

        let id = try Api.decoder.decode(IdResult.self, from: Data(#"""
        {"status":"failed","reason":"Name doesn't match your profile","doc_type":"passport","country":"IND",
         "name_on_id":"AARAV MEHTA","name_match":{"result":"mismatch","score":0.31,"profile_name":"Ravi"},
         "face_match":{"result":"match","score":0.81},
         "checks":{"mrz_checksums":true,"aadhaar_signature":null,"expiry":"valid"}}
        """#.utf8))
        XCTAssertFalse(id.verified)
        XCTAssertTrue(id.nameMismatch)
        XCTAssertEqual(id.nameOnId, "AARAV MEHTA")
        XCTAssertEqual(id.nameMatch?.profileName, "Ravi")
        XCTAssertEqual(id.checks?.mrzChecksums, true)
        XCTAssertNil(id.checks?.aadhaarSignature)

        let st = try Api.decoder.decode(VerifyStatus.self, from: Data(#"{"consented":true,"face":"passed","id":"review","doc_type":"aadhaar","name_on_id":null,"attempts_left":3,"updated_at":"2026-11-28T10:00:00Z"}"#.utf8))
        XCTAssertTrue(st.consented && st.facePassed && st.idInReview)
        XCTAssertEqual(st.attemptsLeft, 3)
        let pose = try Api.decoder.decode(PoseOut.self, from: Data(#"{"face":true,"ok":true,"progress":0.5,"hint":"Turn a little more","yaw":0.1,"pitch":-0.02,"next":null,"done":false}"#.utf8))
        XCTAssertTrue(pose.face && pose.ok && !pose.done)
        XCTAssertEqual(pose.progress, 0.5)
        XCTAssertEqual(pose.hint, "Turn a little more")
        XCTAssertNil(pose.next)
        let empty = try Api.decoder.decode(VerifyStatus.self, from: Data("{}".utf8))
        XCTAssertEqual(empty.face, "none")
        XCTAssertFalse(empty.consented)
    }

    func testVerifyRequestShapes() throws {
        let meta = try XCTUnwrap(JSONSerialization.jsonObject(with: JSONEncoder().encode(FaceMeta(frames: [.init(step: "front"), .init(step: "blink")]))) as? [String: Any])
        let frames = try XCTUnwrap(meta["frames"] as? [[String: Any]])
        XCTAssertEqual(frames.map { $0["step"] as? String }, ["front", "blink"])
        XCTAssertEqual(meta["mirrored"] as? Bool, false, "frames are sent unmirrored, and say so")
        let consent = try XCTUnwrap(JSONSerialization.jsonObject(with: try Api.encoder.encode(VerifyConsentIn(version: verifyConsentVersion))) as? [String: Any])
        XCTAssertEqual(consent as? [String: String], ["version": "2026-11"])
        XCTAssertEqual(IdDocType.drivingLicence.rawValue, "driving_licence")
        XCTAssertEqual(IdDocType.nationalId.rawValue, "national_id")
        XCTAssertFalse(IdDocType.passport.wantsBack)
    }

    // MARK: 7.1 date of birth + identity rules (prod/VERIFY-CONTRACT.md "7.1")

    /// A moment given as a Gregorian wall-clock time in `tz`.
    private func at(_ y: Int, _ m: Int, _ d: Int, _ h: Int = 12, _ min: Int = 0, tz: TimeZone) -> Date {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = tz
        return cal.date(from: DateComponents(year: y, month: m, day: d, hour: h, minute: min))!
    }
    private var utc: TimeZone { TimeZone(identifier: "UTC")! }
    private var kolkata: TimeZone { TimeZone(identifier: "Asia/Kolkata")! }

    func testDobFormatsAsGregorianIsoDayInTheGivenTimeZone() {
        XCTAssertEqual(Dob.format(at(2006, 3, 22, tz: utc), timeZone: utc), "2006-03-22")
        XCTAssertEqual(Dob.format(at(1999, 12, 31, 23, 59, tz: utc), timeZone: utc), "1999-12-31")
        XCTAssertEqual(Dob.format(at(1900, 1, 1, 0, 0, tz: utc), timeZone: utc), "1900-01-01", "zero-padded, 4-digit year")
        // The picker's day is the day on the person's phone: 00:30 on the 22nd in India is still the 21st in UTC.
        let justAfterMidnight = at(2006, 3, 22, 0, 30, tz: kolkata)
        XCTAssertEqual(Dob.format(justAfterMidnight, timeZone: kolkata), "2006-03-22")
        XCTAssertEqual(Dob.format(justAfterMidnight, timeZone: utc), "2006-03-21")
        // Always Western digits and the Gregorian year, whatever the phone's calendar and language are.
        let text = Dob.format(at(2006, 3, 22, tz: utc), timeZone: utc)
        XCTAssertTrue(text.unicodeScalars.allSatisfy { $0.isASCII })
        XCTAssertEqual(Dob.calendar(utc).identifier, .gregorian)
    }

    func testDobParsesOnlyStrictIsoDays() throws {
        let d = try XCTUnwrap(Dob.parse("2006-03-22", timeZone: kolkata))
        XCTAssertEqual(Dob.format(d, timeZone: kolkata), "2006-03-22", "round trip in the same zone")
        XCTAssertNil(Dob.parse(nil, timeZone: utc))
        XCTAssertNil(Dob.parse("", timeZone: utc))
        XCTAssertNil(Dob.parse("22-03-2006", timeZone: utc))
        XCTAssertNil(Dob.parse("2006-3-22", timeZone: utc))
        XCTAssertNil(Dob.parse("2006-02-30", timeZone: utc), "no such day")
        XCTAssertNil(Dob.parse("2006-13-01", timeZone: utc))
        XCTAssertNil(Dob.parse("2006-03-22T00:00:00Z", timeZone: utc))
    }

    func testDobValidationNeedsThirteenYearsAndNoFuture() {
        let today = at(2026, 12, 3, 9, 0, tz: utc)
        XCTAssertNil(Dob.problem(at(2006, 3, 22, tz: utc), today: today, timeZone: utc))
        XCTAssertNil(Dob.problem(at(2013, 12, 3, tz: utc), today: today, timeZone: utc), "13th birthday today")
        XCTAssertEqual(Dob.problem(at(2013, 12, 4, tz: utc), today: today, timeZone: utc), .tooYoung, "13 tomorrow")
        XCTAssertEqual(Dob.problem(at(2020, 1, 1, tz: utc), today: today, timeZone: utc), .tooYoung)
        XCTAssertEqual(Dob.problem(at(2026, 12, 3, 8, 0, tz: utc), today: today, timeZone: utc), .tooYoung, "born today")
        XCTAssertEqual(Dob.problem(at(2026, 12, 4, tz: utc), today: today, timeZone: utc), .future)
        XCTAssertEqual(Dob.problem(at(2030, 1, 1, tz: utc), today: today, timeZone: utc), .future)
        // later the same day is not "the future": only the day counts
        XCTAssertEqual(Dob.problem(at(2026, 12, 3, 23, 0, tz: utc), today: today, timeZone: utc), .tooYoung)
        // 29 February: 13 on 1 March in a non-leap year
        XCTAssertEqual(Dob.problem(at(2012, 2, 29, tz: utc), today: at(2025, 2, 28, tz: utc), timeZone: utc), .tooYoung)
        XCTAssertNil(Dob.problem(at(2012, 2, 29, tz: utc), today: at(2025, 3, 1, tz: utc), timeZone: utc))
        XCTAssertEqual(Dob.age(at(2006, 3, 22, tz: utc), today: today, timeZone: utc), 20)
        XCTAssertEqual(Dob.age(at(2006, 12, 4, tz: utc), today: today, timeZone: utc), 19)
        // the server's own words for the under-13 refusal
        XCTAssertEqual(Dob.Problem.tooYoung.message, "You must be at least 13 to use Hey")
        XCTAssertEqual(Dob.Problem.future.message, "Date of birth can't be in the future")
        XCTAssertTrue(Dob.isValid(at(2006, 3, 22, tz: utc), today: today, timeZone: utc))
        XCTAssertFalse(Dob.isValid(nil, today: today, timeZone: utc), "required")
    }

    func testDobPickerRangeAndDefault() {
        let today = at(2026, 12, 3, 9, 0, tz: kolkata)
        let range = Dob.pickerRange(today: today, timeZone: kolkata)
        XCTAssertEqual(Dob.format(range.lowerBound, timeZone: kolkata), "1900-01-01")
        XCTAssertEqual(range.upperBound, today)
        XCTAssertEqual(Dob.format(Dob.defaultDate(today: today, timeZone: kolkata), timeZone: kolkata), "2008-12-03", "18 years ago")
        XCTAssertNil(Dob.problem(Dob.defaultDate(today: today, timeZone: kolkata), today: today, timeZone: kolkata))
    }

    func testDobFieldsDecodeAndEncode() throws {
        let me = try Api.decoder.decode(Me.self, from: Data(#"{"id":"u1","phone":"+919800000000","name":"Aarav Mehta","dob":"2006-03-22","id_verified":true}"#.utf8))
        XCTAssertEqual(me.dob, "2006-03-22")
        XCTAssertTrue(me.hasDob)
        let none = try Api.decoder.decode(Me.self, from: Data(#"{"id":"u1","phone":"+919800000000","dob":null}"#.utf8))
        XCTAssertNil(none.dob)
        XCTAssertFalse(none.hasDob)
        let old = try Api.decoder.decode(Me.self, from: Data(#"{"id":"u1","phone":"+919800000000"}"#.utf8))
        XCTAssertNil(old.dob, "a 7.0 server doesn't send it")

        let st = try Api.decoder.decode(VerifyStatus.self, from: Data(#"{"consented":true,"face":"passed","id":"none","attempts_left":5,"dob_set":true}"#.utf8))
        XCTAssertTrue(st.dobSet)
        XCTAssertFalse(try Api.decoder.decode(VerifyStatus.self, from: Data("{}".utf8)).dobSet)

        let id = try Api.decoder.decode(IdResult.self, from: Data(#"""
        {"status":"failed","reason":"Date of birth doesn't match your profile","doc_type":"driving_licence","country":"IND",
         "name_on_id":"Aarav Mehta","name_match":{"result":"match","score":0.97,"profile_name":"Aarav Mehta"},
         "dob_match":{"result":"mismatch"},"checks":{"expiry":"valid"}}
        """#.utf8))
        XCTAssertEqual(id.dobMatch?.result, "mismatch")
        XCTAssertTrue(id.dobMismatch)
        let noDob = try Api.decoder.decode(IdResult.self, from: Data(#"{"status":"review","reason":null,"dob_match":{"result":"unknown"}}"#.utf8))
        XCTAssertEqual(noDob.dobMatch?.result, "unknown")
        XCTAssertFalse(noDob.dobMismatch)
        XCTAssertNil(try Api.decoder.decode(IdResult.self, from: Data(#"{"status":"verified"}"#.utf8)).dobMatch)

        // PATCH /api/me {"dob":"YYYY-MM-DD"} — and nothing about dob when it isn't being changed
        let body = try XCTUnwrap(JSONSerialization.jsonObject(with: try Api.encoder.encode(MePatch(name: "Aarav Mehta", dob: "2006-03-22"))) as? [String: Any])
        XCTAssertEqual(body["dob"] as? String, "2006-03-22")
        let other = try XCTUnwrap(JSONSerialization.jsonObject(with: try Api.encoder.encode(MePatch(name: "Aarav Mehta"))) as? [String: Any])
        XCTAssertNil(other["dob"])
    }

    func testDobPatchValueOnlyWhenChanged() {
        let picked = at(2006, 3, 22, 15, 0, tz: kolkata)
        XCTAssertEqual(Dob.patchValue(current: nil, picked: picked, timeZone: kolkata), "2006-03-22")
        XCTAssertEqual(Dob.patchValue(current: "2006-03-21", picked: picked, timeZone: kolkata), "2006-03-22")
        XCTAssertNil(Dob.patchValue(current: "2006-03-22", picked: picked, timeZone: kolkata), "unchanged: not sent (sending it would ask for re-verification)")
        XCTAssertNil(Dob.patchValue(current: "2006-03-22", picked: nil, timeZone: kolkata))
    }

    func testIdResultReasonsMapToActions() {
        func failed(_ reason: String?, name: String? = nil, dob: String? = nil, expiry: String? = nil, status: String = "failed") -> IdResult {
            IdResult(status: status, reason: reason,
                     nameMatch: name.map { IdResult.NameMatch(result: $0) },
                     dobMatch: dob.map { IdResult.DobMatch(result: $0) },
                     checks: expiry.map { IdResult.Checks(expiry: $0) })
        }
        // the four server reasons, verbatim
        XCTAssertEqual(failed("Date of birth doesn't match your profile").actions, [.editDob, .retake])
        XCTAssertEqual(failed("This ID is already linked to another account").actions, [.differentId])
        XCTAssertEqual(failed("Name doesn't match your profile").actions, [.editName, .retake])
        XCTAssertEqual(failed("This ID has expired").actions, [.retake, .differentId])
        XCTAssertEqual(failed("Date of birth doesn't match your profile").problem, .dobMismatch)
        XCTAssertEqual(failed("This ID is already linked to another account").problem, .alreadyLinked)
        XCTAssertEqual(failed("Name doesn't match your profile").problem, .nameMismatch)
        XCTAssertEqual(failed("This ID has expired").problem, .expired)
        // a typographic apostrophe / other casing must not change the offer
        XCTAssertEqual(failed("Date of birth doesn\u{2019}t match your profile").actions, [.editDob, .retake])
        XCTAssertEqual(failed("NAME DOESN'T MATCH YOUR PROFILE").actions, [.editName, .retake])
        // the reason decides, even when the name was read differently too
        XCTAssertEqual(failed("Date of birth doesn't match your profile", name: "mismatch", dob: "mismatch").actions, [.editDob, .retake])
        XCTAssertEqual(failed("This ID is already linked to another account", name: "mismatch", dob: "mismatch").actions, [.differentId])
        XCTAssertEqual(failed("This ID has expired", name: "mismatch").actions, [.retake, .differentId], "an expired ID needs another document, not another name")
        // no (known) reason: the structured fields
        XCTAssertEqual(failed(nil, dob: "mismatch").actions, [.editDob, .retake])
        XCTAssertEqual(failed(nil, name: "mismatch").actions, [.editName, .retake])
        XCTAssertEqual(failed(nil, expiry: "expired").actions, [.retake, .differentId])
        XCTAssertEqual(failed(nil, name: "mismatch", expiry: "expired").actions, [.retake, .differentId])
        XCTAssertEqual(failed(nil, dob: "unknown").actions, [.retake, .differentId])
        // anything else: take it again or use another document
        XCTAssertEqual(failed("The photo is too blurry", status: "retry").actions, [.retake, .differentId])
        XCTAssertEqual(failed("The photo is too blurry", status: "retry").problem, .other)
        XCTAssertEqual(failed(nil).actions, [.retake, .differentId])
        // good answers have nothing to fix
        XCTAssertEqual(IdResult(status: "verified").actions, [])
        XCTAssertEqual(IdResult(status: "review").actions, [])
        // button titles
        XCTAssertEqual(IdResult.Action.editDob.title, "Edit date of birth")
        XCTAssertEqual(IdResult.Action.editName.title, "Edit name")
        XCTAssertEqual(IdResult.Action.retake.title, "Retake")
        XCTAssertEqual(IdResult.Action.differentId.title, "Use a different ID")
    }

    func testAddYourDateOfBirthFirstRoutesToTheDobField() {
        XCTAssertTrue(ApiError("Add your date of birth first", code: 409).needsDob)
        XCTAssertTrue(ApiError("add your Date of Birth first.", code: 409).needsDob)
        XCTAssertFalse(ApiError("Add your date of birth first", code: 422).needsDob)
        XCTAssertFalse(ApiError("Pass the face check first", code: 409).needsDob)
        XCTAssertFalse(ApiError("Something went wrong (409).", code: 409).needsDob)
        // before the upload: ask when neither the account nor the status says a date of birth is set
        let without = Me(id: "u1", phone: "+91")
        var with = without
        with.dob = "2006-03-22"
        var set = VerifyStatus()
        set.dobSet = true
        XCTAssertTrue(Dob.askBeforeId(me: without, status: nil))
        XCTAssertTrue(Dob.askBeforeId(me: without, status: VerifyStatus()))
        XCTAssertFalse(Dob.askBeforeId(me: with, status: nil))
        XCTAssertFalse(Dob.askBeforeId(me: with, status: VerifyStatus()))
        XCTAssertFalse(Dob.askBeforeId(me: without, status: set))
        XCTAssertFalse(Dob.askBeforeId(me: nil, status: nil), "not signed in: nothing to ask")
    }

    // MARK: 7.3 A — strict view-once: darkness, face ≥ 80 % visible, camera

    func testDarknessUsesTheMeanLumaOfTheYPlaneAlone() {
        XCTAssertEqual(ViewOnceLimits.darkLuma, 55.0 / 255.0, accuracy: 1e-9, "DARK_LUMA = 55/255")
        XCTAssertTrue(ViewOnceLimits.isTooDark(meanLuma: 0))
        XCTAssertTrue(ViewOnceLimits.isTooDark(meanLuma: 54.0 / 255.0))
        XCTAssertFalse(ViewOnceLimits.isTooDark(meanLuma: 55.0 / 255.0), "exactly at the threshold is bright enough")
        XCTAssertFalse(ViewOnceLimits.isTooDark(meanLuma: 1))
        // the viewer analyses at least 10 frames a second, at 320 × 320, one frame in flight
        XCTAssertEqual(ViewOnceLimits.analysisSize, 320)
        XCTAssertGreaterThanOrEqual(ViewOnceLimits.analysisFps, 10)
        XCTAssertEqual(ViewOnceLimits.analysisInterval, 1.0 / ViewOnceLimits.analysisFps, accuracy: 1e-9)
        XCTAssertLessThanOrEqual(ViewOnceLimits.analysisInterval, 0.1)
    }

    func testFaceIsVisibleNeedsEightyPercentInFrameAndEighteenPercentHeight() {
        let frame = CGSize(width: 1, height: 1)
        func visible(_ r: CGRect) -> Bool { ViewOnceLimits.faceIsVisible(box: r, frame: frame) }

        // a face in the middle, 30 % of the frame's height: fine
        XCTAssertTrue(visible(CGRect(x: 0.35, y: 0.3, width: 0.3, height: 0.3)))
        // no face at all
        XCTAssertFalse(ViewOnceLimits.faceIsVisible(box: nil, frame: frame))
        // too far away: 17 % of the frame's height
        XCTAssertFalse(visible(CGRect(x: 0.4, y: 0.4, width: 0.17, height: 0.17)))
        XCTAssertTrue(visible(CGRect(x: 0.4, y: 0.4, width: 0.18, height: 0.18)), "18 % exactly still counts")
        // half the face off the top edge: 50 % clipped
        XCTAssertFalse(visible(CGRect(x: 0.35, y: -0.15, width: 0.3, height: 0.3)))
        // 20 % clipped exactly: allowed (at most 20 % of its area)
        XCTAssertTrue(visible(CGRect(x: 0.35, y: -0.06, width: 0.3, height: 0.3)))
        // 21 % clipped: not allowed
        XCTAssertFalse(visible(CGRect(x: 0.35, y: -0.063, width: 0.3, height: 0.3)))
        // clipped by the side as well: 20 % off the left and 20 % off the bottom is 36 % of the area gone
        XCTAssertFalse(visible(CGRect(x: -0.06, y: 0.76, width: 0.3, height: 0.3)))
        // an empty box is no face
        XCTAssertFalse(visible(CGRect(x: 0.5, y: 0.5, width: 0, height: 0)))
        // the rule is in frame units, not pixels: the same box in a 640 × 480 frame
        XCTAssertTrue(ViewOnceLimits.faceIsVisible(box: CGRect(x: 224, y: 144, width: 192, height: 192),
                                                   frame: CGSize(width: 640, height: 480)))
        XCTAssertFalse(ViewOnceLimits.faceIsVisible(box: CGRect(x: 224, y: 144, width: 80, height: 80),
                                                   frame: CGSize(width: 640, height: 480)), "80 / 480 < 18 %")
    }

    func testDarknessAndFaceNeedTwoBadFramesButACameraClosesOnTheFirst() {
        let bright = 0.5, dark = 0.1
        let face: CGRect? = CGRect(x: 0.35, y: 0.3, width: 0.3, height: 0.3)
        func good(_ w: inout ViewOnceWatch) -> ViewOnceFailure? {
            w.frame(.init(meanLuma: bright, detection: .init(faceBox: face, cameraSeen: false)))
        }

        // darkness: one bad frame is a passing shadow, two in a row closes the viewer
        var w = ViewOnceWatch()
        XCTAssertNil(good(&w))
        XCTAssertTrue(w.passing, "the photo is drawn once a frame has passed every check")
        XCTAssertNil(w.frame(.init(meanLuma: dark, detection: .init(faceBox: face, cameraSeen: false))))
        XCTAssertNil(good(&w), "a passing frame clears the count")
        XCTAssertNil(w.frame(.init(meanLuma: dark, detection: .init(faceBox: face, cameraSeen: false))))
        let darkFail = w.frame(.init(meanLuma: dark, detection: .init(faceBox: face, cameraSeen: false)))
        XCTAssertEqual(darkFail?.check, .darkness)
        XCTAssertEqual(darkFail?.message, "Move somewhere brighter to view this")

        // the face: same two frames, and "no face found" counts as not showing your face
        var f = ViewOnceWatch()
        XCTAssertNil(good(&f))
        XCTAssertNil(f.frame(.init(meanLuma: bright, detection: .init(faceBox: nil, cameraSeen: false))))
        XCTAssertNil(good(&f))
        XCTAssertNil(f.frame(.init(meanLuma: bright, detection: .init(faceBox: nil, cameraSeen: false))))
        let faceFail = f.frame(.init(meanLuma: bright, detection: .init(faceBox: nil, cameraSeen: false)))
        XCTAssertEqual(faceFail?.check, .face)
        XCTAssertEqual(faceFail?.message, "Show your face to view this")
        // a face that is there but too far away fails the same way
        var g = ViewOnceWatch()
        let far = CGRect(x: 0.45, y: 0.45, width: 0.1, height: 0.1)
        XCTAssertNil(g.frame(.init(meanLuma: bright, detection: .init(faceBox: far, cameraSeen: false))))
        XCTAssertEqual(g.frame(.init(meanLuma: bright, detection: .init(faceBox: far, cameraSeen: false)))?.check, .face)

        // a camera closes on the FIRST frame, no debounce
        var c = ViewOnceWatch()
        let camera = c.frame(.init(meanLuma: bright, detection: .init(faceBox: face, cameraSeen: true)))
        XCTAssertEqual(camera?.check, .camera)
        XCTAssertEqual(camera?.message, "Camera detected. The photo was destroyed and the sender was told.")
        XCTAssertEqual(camera?.flag, .camera, "a camera detection is what the sender is told about")
        XCTAssertNil(ViewOnceFailure(check: .darkness).flag, "darkness tells the sender nothing")
        XCTAssertNil(ViewOnceFailure(check: .face).flag)

        // cheapest first, stop at the first failure: a dark frame is never run through the model, so a camera in that
        // same frame was never looked for — and the face count is left where it was
        var order = ViewOnceWatch()
        XCTAssertNil(order.frame(.init(meanLuma: bright, detection: .init(faceBox: nil, cameraSeen: false))))
        XCTAssertEqual(order.badFaceFrames, 1)
        XCTAssertNil(order.frame(.init(meanLuma: dark, detection: nil)))
        XCTAssertEqual(order.badFaceFrames, 1, "a dark frame says nothing about the face")
        XCTAssertEqual(order.badDarkFrames, 1)
        XCTAssertEqual(order.frame(.init(meanLuma: dark, detection: nil))?.check, .darkness)

        // the face comes before the camera for the same reason: a hidden face closes the viewer on its own second
        // bad frame (~200 ms), so a camera behind a hidden face never gets a drawn photo either way
        var hidden = ViewOnceWatch()
        XCTAssertNil(hidden.frame(.init(meanLuma: bright, detection: .init(faceBox: nil, cameraSeen: true))))
        XCTAssertEqual(hidden.frame(.init(meanLuma: bright, detection: .init(faceBox: nil, cameraSeen: true)))?.check, .face)
        XCTAssertFalse(hidden.passing, "no frame ever passed, so the photo was never drawn")

        // A frame the detector could not be run on at all (an unreadable frame) decides nothing about the face or a
        // camera, and must not pass as "all clear" either — the photo is only ever drawn on a frame that passed.
        var none = ViewOnceWatch()
        XCTAssertNil(none.frame(.init(meanLuma: bright, detection: nil)))
        XCTAssertFalse(none.passing, "a frame the rules couldn't run on never shows the photo")
        XCTAssertNil(none.frame(.init(meanLuma: dark, detection: nil)))
        XCTAssertEqual(none.frame(.init(meanLuma: dark, detection: nil))?.check, .darkness,
                       "the darkness rule still works without the model")

        // The room check itself stopping while the photo is on screen (the model unloaded under memory pressure):
        // the camera rule can no longer run, so the photo closes AT ONCE — and nobody is accused of anything.
        var lost = ViewOnceWatch()
        XCTAssertNil(good(&lost))
        let gone = lost.detectorLost()
        XCTAssertEqual(gone.check, .detector)
        XCTAssertEqual(gone.message, "Hey can't check the room any more. The photo was closed.")
        XCTAssertNil(gone.flag, "a check that broke is not the viewer's fault: the sender is told nothing")
    }

    func testVisionFaceBoxConvertsToTopLeftBeforeTheVisibleRule() {
        // Vision reports a face as a fraction of the image with the origin at the BOTTOM left; every rule in
        // ViewOnceGuard works top-left, like the camera frame and the detector's boxes.
        let frame = CGSize(width: 1, height: 1)
        // a face in the upper half as Vision sees it (y 0.55…0.85 from the bottom) is y 0.15…0.45 from the top
        let flipped = ViewOnceLimits.topLeftBox(visionBox: CGRect(x: 0.35, y: 0.55, width: 0.3, height: 0.3))
        XCTAssertEqual(flipped.minX, 0.35, accuracy: 1e-9)
        XCTAssertEqual(flipped.minY, 0.15, accuracy: 1e-9)
        XCTAssertEqual(flipped.width, 0.3, accuracy: 1e-9)
        XCTAssertEqual(flipped.height, 0.3, accuracy: 1e-9)
        XCTAssertTrue(ViewOnceLimits.faceIsVisible(box: flipped, frame: frame))
        // flipping twice is the identity (to within the two subtractions' rounding)
        let there = CGRect(x: 0.1, y: 0.2, width: 0.3, height: 0.4)
        let back = ViewOnceLimits.topLeftBox(visionBox: ViewOnceLimits.topLeftBox(visionBox: there))
        XCTAssertEqual(back.minX, there.minX, accuracy: 1e-12)
        XCTAssertEqual(back.minY, there.minY, accuracy: 1e-12)
        XCTAssertEqual(back.size.width, there.size.width, accuracy: 1e-12)
        XCTAssertEqual(back.size.height, there.size.height, accuracy: 1e-12)
        // a chin cut off by the BOTTOM of the frame: Vision y = -0.06, which is the bottom edge after flipping
        let chin = ViewOnceLimits.topLeftBox(visionBox: CGRect(x: 0.35, y: -0.06, width: 0.3, height: 0.3))
        XCTAssertEqual(chin.minY, 0.76, accuracy: 1e-9)
        XCTAssertTrue(ViewOnceLimits.faceIsVisible(box: chin, frame: frame), "20 % clipped exactly is still allowed")
        let moreChin = ViewOnceLimits.topLeftBox(visionBox: CGRect(x: 0.35, y: -0.063, width: 0.3, height: 0.3))
        XCTAssertFalse(ViewOnceLimits.faceIsVisible(box: moreChin, frame: frame))
        // too far away is still too far away after the flip
        XCTAssertFalse(ViewOnceLimits.faceIsVisible(
            box: ViewOnceLimits.topLeftBox(visionBox: CGRect(x: 0.4, y: 0.4, width: 0.17, height: 0.17)), frame: frame))
        // Vision hands back several faces: the biggest one is the viewer, the others are people behind them
        let boxes = [CGRect(x: 0.1, y: 0.1, width: 0.1, height: 0.1),
                     CGRect(x: 0.4, y: 0.3, width: 0.3, height: 0.35),
                     CGRect(x: 0.8, y: 0.8, width: 0.05, height: 0.05)]
        XCTAssertEqual(ViewOnceLimits.largest(boxes), boxes[1])
        XCTAssertNil(ViewOnceLimits.largest([]))
        // what the room check actually feeds the rule: biggest face, flipped to top-left
        XCTAssertEqual(ViewOnceLimits.faceBox(visionBoxes: boxes), ViewOnceLimits.topLeftBox(visionBox: boxes[1]))
        XCTAssertNil(ViewOnceLimits.faceBox(visionBoxes: []), "Vision found no face")
        XCTAssertFalse(ViewOnceLimits.faceIsVisible(box: ViewOnceLimits.faceBox(visionBoxes: []), frame: frame))
    }

    // MARK: 7.3 A — a view-once photo never opens with a rule silently missing

    /**
     * The recipient must not be able to switch the sender's protection off. Only one escape hatch is left, and it
     * costs something: if the camera PERMISSION is denied no rule can run, so the photo may be opened once and the
     * SENDER is told it was opened without the room check. Everything else refuses to open, and leaves the photo
     * unopened so it can still be opened on a phone that can check.
     */
    func testAViewOncePhotoOnlyOpensWhenEveryRuleCanRun() {
        // the normal case
        XCTAssertEqual(ViewOnceAccess.gate(cameraDenied: false, cameraBroken: false, detectorReady: true), .checked)
        XCTAssertTrue(ViewOnceGate.checked.opens)
        XCTAssertFalse(ViewOnceGate.checked.tellsSender)

        // no phone-detection model: the camera rule cannot run, so the photo does NOT open here
        let noModel = ViewOnceAccess.gate(cameraDenied: false, cameraBroken: false, detectorReady: false)
        XCTAssertEqual(noModel, .refusedNoDetector)
        XCTAssertFalse(noModel.opens, "a missing model must never be a way to view photos unchecked")
        XCTAssertFalse(noModel.tellsSender)
        XCTAssertFalse(noModel.marksOpened, "it stays unopened, so it can be opened on another phone")
        XCTAssertEqual(noModel.title, "Can't check this room")

        // a broken / missing camera: same refusal
        let noCam = ViewOnceAccess.gate(cameraDenied: false, cameraBroken: true, detectorReady: true)
        XCTAssertEqual(noCam, .refusedNoCamera)
        XCTAssertFalse(noCam.opens)
        XCTAssertFalse(noCam.marksOpened)

        // camera permission denied: the one remaining way through, and the sender is told
        let denied = ViewOnceAccess.gate(cameraDenied: true, cameraBroken: false, detectorReady: true)
        XCTAssertEqual(denied, .uncheckedCameraDenied)
        XCTAssertTrue(denied.opens)
        XCTAssertTrue(denied.tellsSender)
        XCTAssertEqual(denied.flag, .unchecked)
        XCTAssertTrue(denied.marksOpened)
        // a denied camera wins over a missing model: no rule could run either way, and the sender is told
        XCTAssertEqual(ViewOnceAccess.gate(cameraDenied: true, cameraBroken: true, detectorReady: false),
                       .uncheckedCameraDenied)
        // only the denial case ever flags; the rest flag nothing
        XCTAssertNil(ViewOnceGate.checked.flag)
        XCTAssertNil(noModel.flag)
        XCTAssertNil(noCam.flag)
    }

    // MARK: 7.3 B — the sender is told, in red

    func testCameraAndScreenshotFlagsGiveTheSenderARedRow() throws {
        XCTAssertEqual(ViewOnceFlag(rawValue: "camera"), .camera)
        XCTAssertEqual(ViewOnceFlag(rawValue: "screenshot"), .screenshot)
        XCTAssertNil(ViewOnceFlag(rawValue: ""))
        XCTAssertNil(ViewOnceFlag(rawValue: "something_new"))
        XCTAssertEqual(ViewOnceFlag(rawValue: "unchecked"), .unchecked)
        XCTAssertEqual(ViewOnceFlag.camera.senderRow, "Camera detected — your photo was closed")
        XCTAssertEqual(ViewOnceFlag.screenshot.senderRow, "Screenshot taken — your photo was closed")
        XCTAssertEqual(ViewOnceFlag.unchecked.senderRow, "Your photo was opened without the room check")
        XCTAssertEqual(ViewOnceFlag.senderRow(reason: "unchecked"), "Your photo was opened without the room check")
        XCTAssertEqual(ViewOnceFlag.chatPreview(reason: "unchecked"), "View-once photo opened without the room check")
        // 7.3 B's contract names only camera | screenshot. A server that refuses the new reason (422) must not cost
        // the sender the warning, so it is sent again as the nearest reason the contract does name.
        XCTAssertEqual(ViewOnceFlag.unchecked.fallback, .camera)
        XCTAssertNil(ViewOnceFlag.camera.fallback, "the contract's own reasons never fall back")
        XCTAssertNil(ViewOnceFlag.screenshot.fallback)
        XCTAssertTrue(ViewOnceFlag.reasonRefused(ApiError("Input should be 'camera' or 'screenshot'", code: 422)))
        XCTAssertTrue(ViewOnceFlag.reasonRefused(ApiError("value is not a valid enumeration member", code: 422)))
        XCTAssertFalse(ViewOnceFlag.reasonRefused(ApiError("Input should be 'camera' or 'screenshot'", code: 400)))
        XCTAssertFalse(ViewOnceFlag.reasonRefused(ApiError("Message not found", code: 404)))
        XCTAssertEqual(ViewOnceFlag.senderRow(reason: "camera"), "Camera detected — your photo was closed")
        XCTAssertEqual(ViewOnceFlag.senderRow(reason: "screenshot"), "Screenshot taken — your photo was closed")
        XCTAssertEqual(ViewOnceFlag.senderRow(reason: nil), "Camera detected — your photo was closed",
                       "an older server sends no reason; it only ever flagged cameras")
        XCTAssertEqual(ViewOnceFlag.senderRow(reason: "whatever a later server adds"), "Your view-once photo was closed")
        // the chat list's one-line preview
        XCTAssertEqual(ViewOnceFlag.chatPreview(reason: "camera"), "Camera detected on view-once photo")
        XCTAssertEqual(ViewOnceFlag.chatPreview(reason: "screenshot"), "Screenshot taken on view-once photo")
        XCTAssertEqual(ViewOnceFlag.chatPreview(reason: "later_server_reason"), "View-once photo closed")
        XCTAssertNil(ViewOnceFlag.chatPreview(reason: nil), "not destroyed: the usual preview")
        XCTAssertNil(ViewOnceFlag.chatPreview(reason: ""))

        // a message carries the flag
        var m = Message(id: 1, senderId: "a", recipientId: "b", kind: "viewonce", createdAt: Date())
        XCTAssertNil(m.viewOnceFlag)
        XCTAssertFalse(m.viewOnceDestroyed)
        m.flag = "screenshot"
        XCTAssertEqual(m.viewOnceFlag, .screenshot)
        XCTAssertTrue(m.viewOnceDestroyed)
        m.flag = "later_server_reason"
        XCTAssertNil(m.viewOnceFlag)
        XCTAssertTrue(m.viewOnceDestroyed, "a reason this version doesn't know still means the photo is gone")
        // the request body says why
        let body = try XCTUnwrap(JSONSerialization.jsonObject(with: try Api.encoder.encode(FlagIn(reason: "screenshot"))) as? [String: Any])
        XCTAssertEqual(body["reason"] as? String, "screenshot")
        XCTAssertEqual(FlagIn().reason, "camera", "camera stays the default")
    }

    // MARK: 7.3 C — only IDs that carry a date of birth; PAN removed

    func testPanIsNotAnIdTypeAnyMore() throws {
        XCTAssertNil(IdDocType(rawValue: "pan"))
        XCTAssertFalse(IdDocType.allCases.contains { $0.rawValue == "pan" })
        XCTAssertEqual(IdDocType.allCases.map(\.rawValue), ["aadhaar", "passport", "national_id", "driving_licence", "auto"])
        // an answer from an older server that still names it is shown, not crashed on
        XCTAssertEqual(IdDocType.label(for: "pan"), "Pan")

        // 7.3 C reverses 7.2's `dob_unread → verified`: an unreadable date of birth is a RETRY, and the app must put
        // "Retake" first — not the date-of-birth editor, which is for a date that was read and disagreed.
        let unread = try Api.decoder.decode(IdResult.self, from: Data(#"""
        {"status":"retry","reason":"We couldn't read the date of birth on this ID. Take a sharper photo of the whole card.",
         "dob_match":{"result":"unknown"}}
        """#.utf8))
        XCTAssertFalse(unread.verified, "7.2 would have passed this; 7.3 must not")
        XCTAssertEqual(unread.status, "retry")
        XCTAssertFalse(unread.inReview)
        XCTAssertFalse(unread.dobMismatch, "unread is not a mismatch")
        XCTAssertEqual(unread.dobMatch?.result, "unknown")
        XCTAssertEqual(unread.problem, .other)
        XCTAssertEqual(unread.actions, [.retake, .differentId])
        XCTAssertEqual(unread.actions.first?.title, "Retake")
    }

    // MARK: 7.3 D — identity recovery (same person, new number)

    func testRecoverAnswerDecodesAndNeedsTheTypedDeleteWord() throws {
        let r = try Api.decoder.decode(IdResult.self, from: Data(#"""
        {"status":"recover","reason":"You already have a Hey account on +91••••1234",
         "doc_type":"aadhaar","name_on_id":"AARAV MEHTA",
         "recover":{"masked_phone":"+91••••1234","created_at":"2025-02-11T08:30:00Z","token":"rt_abc.def"}}
        """#.utf8))
        XCTAssertTrue(r.canRecover)
        XCTAssertFalse(r.verified)
        XCTAssertFalse(r.inReview)
        XCTAssertEqual(r.recover?.maskedPhone, "+91••••1234")
        XCTAssertEqual(r.recover?.token, "rt_abc.def")
        XCTAssertNotNil(r.recover?.createdAt)
        XCTAssertEqual(r.actions, [], "the recovery screen has its own two buttons")

        // "already linked to another account" is still a plain failure, with no recovery offer
        let linked = try Api.decoder.decode(IdResult.self,
                                            from: Data(#"{"status":"failed","reason":"This ID is already linked to another account."}"#.utf8))
        XCTAssertFalse(linked.canRecover)
        XCTAssertEqual(linked.problem, .alreadyLinked)
        XCTAssertEqual(linked.actions, [.differentId])
        // a "recover" status without the payload is not actionable
        let half = try Api.decoder.decode(IdResult.self, from: Data(#"{"status":"recover"}"#.utf8))
        XCTAssertFalse(half.canRecover)

        // the typed confirmation
        XCTAssertTrue(AccountRecovery.confirms("DELETE"))
        XCTAssertTrue(AccountRecovery.confirms(" DELETE \n"))
        XCTAssertTrue(AccountRecovery.confirms("delete"), "what the phone's keyboard capitalises must not block it")
        XCTAssertFalse(AccountRecovery.confirms(""))
        XCTAssertFalse(AccountRecovery.confirms("DELET"))
        XCTAssertFalse(AccountRecovery.confirms("DELETE ME"))
        XCTAssertFalse(AccountRecovery.confirms("yes"))

        // what goes on the wire is always the literal word, with the token
        let body = try XCTUnwrap(JSONSerialization.jsonObject(with: try Api.encoder.encode(RecoverIn(token: "rt_abc.def"))) as? [String: Any])
        XCTAssertEqual(body["token"] as? String, "rt_abc.def")
        XCTAssertEqual(body["confirm"] as? String, "DELETE")
    }

    // MARK: 7.3 F — Log in / Create account

    func testLogInAndCreateAccountIntentsAndTheirTwoErrors() throws {
        XCTAssertEqual(AuthIntent.login.rawValue, "login")
        XCTAssertEqual(AuthIntent.signup.rawValue, "signup")
        XCTAssertEqual(AuthIntent.login.title, "Log in")
        XCTAssertEqual(AuthIntent.signup.title, "Create account")

        // the intent is sent with the number; nothing is sent when the person never chose (older behaviour)
        func body(_ intent: AuthIntent?) throws -> [String: Any] {
            try XCTUnwrap(JSONSerialization.jsonObject(with: try Api.encoder.encode(StartIn(phone: "+919876543210", intent: intent?.rawValue))) as? [String: Any])
        }
        XCTAssertEqual(try body(.login)["intent"] as? String, "login")
        XCTAssertEqual(try body(.signup)["intent"] as? String, "signup")
        XCTAssertNil(try body(nil)["intent"], "absent means today's behaviour")
        XCTAssertEqual(try body(nil)["phone"] as? String, "+919876543210")

        // 404 for a number that has no account: offer Create account. 409 for one that has: offer Log in.
        let notFound = ApiError("No Hey account on this number. Create one instead.", code: 404)
        let exists = ApiError("This number already has a Hey account. Log in instead.", code: 409)
        XCTAssertEqual(AuthIntent.login.offer(for: notFound), .signup)
        XCTAssertEqual(AuthIntent.signup.offer(for: exists), .login)
        // the opposite pairings mean nothing: the server only answers these for the intent the caller stated (SEC-011)
        XCTAssertNil(AuthIntent.signup.offer(for: notFound))
        XCTAssertNil(AuthIntent.login.offer(for: exists))
        XCTAssertNil(AuthIntent.login.offer(for: ApiError("The server address is reachable but it isn't a Hey server.", code: 404)),
                     "a 404 that isn't about the account offers nothing")
        XCTAssertNil(AuthIntent.login.offer(for: ApiError("Too many attempts. Try again later.", code: 429)))
        XCTAssertNil(AuthIntent.login.offer(for: ApiError("Can't reach the server.")))
        XCTAssertNil(AuthIntent.signup.offer(for: ApiError("Pass the face check first", code: 409)))

        // an older server rejects the extra field (its StartIn forbids extras): send the number again without it
        XCTAssertTrue(AuthIntent.shouldRetryWithoutIntent(ApiError("Extra inputs are not permitted", code: 422)))
        XCTAssertTrue(AuthIntent.shouldRetryWithoutIntent(ApiError("extra fields not permitted", code: 422)))
        XCTAssertFalse(AuthIntent.shouldRetryWithoutIntent(ApiError("Enter a valid phone number.", code: 422)))
        XCTAssertFalse(AuthIntent.shouldRetryWithoutIntent(ApiError("Extra inputs are not permitted", code: 400)))
    }

    // MARK: 7.3 E — the date of birth is compulsory (the "enter dob first" bug)

    /**
     * The owner's bug: "sometimes it's not asking for the dob and when verifying it says enter dob first". The server's
     * `profile_complete` was `name AND username` only, so an account that already had a profile skipped the profile
     * step, never entered a date of birth, and was then refused at the ID check with 409 "Add your date of birth
     * first". 7.3 E adds `dob` to the server's `profile_complete` — and the app must be right on its own, so neither an
     * older server nor a stale `me` can bring the dead end back.
     */
    func testProfileStepIsShownWhenTheAccountHasNoDateOfBirth() {
        // what the buggy server said about someone who finished name + username long before 7.1
        var old = Me(id: "u1", phone: "+919876543210", name: "Aarav Mehta", username: "aarav")
        old.profileComplete = true
        old.faceVerified = true
        old.idVerified = true
        XCTAssertNil(old.dob)
        XCTAssertFalse(old.hasDob)
        XCTAssertEqual(Onboarding.step(me: old, skippedFace: false, idDone: true), .profile,
                       "no date of birth means the profile step, whatever profile_complete says")

        // the same account once the date of birth is in
        var complete = old
        complete.dob = "2006-03-22"
        XCTAssertEqual(Onboarding.step(me: complete, skippedFace: false, idDone: true), .app)

        // a 7.3 server that now counts the date of birth agrees with us on its own
        var honest = old
        honest.profileComplete = false
        XCTAssertEqual(Onboarding.step(me: honest, skippedFace: false, idDone: true), .profile)

        // an empty date of birth string is no date of birth
        var blank = old
        blank.dob = ""
        XCTAssertEqual(Onboarding.step(me: blank, skippedFace: false, idDone: true), .profile)

        // the rest of the order is unchanged: profile → face → ID → app
        var fresh = Me(id: "u2", phone: "+91")
        XCTAssertEqual(Onboarding.step(me: fresh, skippedFace: false, idDone: false), .profile)
        fresh.profileComplete = true
        fresh.dob = "2000-01-01"
        XCTAssertEqual(Onboarding.step(me: fresh, skippedFace: false, idDone: false), .face)
        XCTAssertEqual(Onboarding.step(me: fresh, skippedFace: true, idDone: false), .app, "the face step was skipped")
        fresh.faceVerified = true
        XCTAssertEqual(Onboarding.step(me: fresh, skippedFace: true, idDone: false), .idPhoto)
        XCTAssertEqual(Onboarding.step(me: fresh, skippedFace: true, idDone: true), .app)
        fresh.idVerified = true
        XCTAssertEqual(Onboarding.step(me: fresh, skippedFace: false, idDone: false), .app)
    }

    // MARK: 8.0 A — the Terms checkbox (prod/VERIFY-CONTRACT.md "8.0 — store readiness", part A)

    /**
     * The owner asked for a real checkbox, not the passive line. The rules the stores care about are all here, pure:
     * never pre-ticked, Continue blocked until ticked, and the tick forgotten on sign-out.
     */
    func testTermsConsentStartsUntickedBlocksContinueAndIsForgottenOnSignOut() {
        var c = TermsConsent()
        XCTAssertFalse(c.accepted, "never pre-ticked (both stores)")
        XCTAssertTrue(c.blocksContinue)

        c.toggle()
        XCTAssertTrue(c.accepted)
        XCTAssertFalse(c.blocksContinue)

        c.toggle()
        XCTAssertFalse(c.accepted, "it can be un-ticked again")
        XCTAssertTrue(c.blocksContinue)

        // signing out forgets the tick but keeps the version the server told us about
        c.toggle()
        c.version = "2026-12-16"
        c.reset()
        XCTAssertFalse(c.accepted, "the tick is NOT remembered across a sign-out")
        XCTAssertEqual(c.version, "2026-12-16")
    }

    /// The version recorded with the code: the server's when `GET /api/legal/version` answered, else the built-in one.
    func testTheVersionRecordedIsTheServersWhenKnownAndTheBuiltInOneWhenNot() {
        var c = TermsConsent()
        XCTAssertEqual(c.versionToRecord, Legal.fallbackVersion, "an unfinished server still records something")
        c.version = "2027-02-01"
        XCTAssertEqual(c.versionToRecord, "2027-02-01")
        c.version = "   "
        XCTAssertEqual(c.versionToRecord, Legal.fallbackVersion, "blank is no version")
        XCTAssertFalse(Legal.fallbackVersion.isEmpty)
    }

    /// `GET /api/legal/version` → `{"terms":"…","privacy":"…"}`; an unfinished server sends neither.
    func testLegalVersionAnswerDecodes() throws {
        let v = try Api.decoder.decode(LegalVersions.self, from: Data(#"{"terms":"2026-12-16","privacy":"2026-12-16"}"#.utf8))
        XCTAssertEqual(v.terms, "2026-12-16")
        XCTAssertEqual(v.privacy, "2026-12-16")
        let empty = try Api.decoder.decode(LegalVersions.self, from: Data("{}".utf8))
        XCTAssertEqual(empty.terms, "")
        XCTAssertEqual(empty.privacy, "")
    }

    /// Both words in the checkbox are links to the pages the stores also link to.
    func testLegalLinksPointAtTheServersOwnPages() {
        XCTAssertEqual(Legal.url(.terms, server: "https://hey.example.com")?.absoluteString,
                       "https://hey.example.com/legal/terms")
        XCTAssertEqual(Legal.url(.privacy, server: "https://hey.example.com/docs")?.absoluteString,
                       "https://hey.example.com/legal/privacy", "a pasted address is cleaned first")
        XCTAssertNil(Legal.url(.terms, server: ""), "no address yet: no link")
        XCTAssertNil(Legal.url(.terms, server: "   "))
        XCTAssertEqual(Legal.Page.terms.title, "Terms")
        XCTAssertEqual(Legal.Page.privacy.title, "Privacy Policy")
    }

    /// `POST /api/auth/verify` gains `terms_version`; nothing else about the body changes.
    func testVerifyBodyCarriesTheTermsVersion() throws {
        let body = try XCTUnwrap(JSONSerialization.jsonObject(
            with: try Api.encoder.encode(VerifyIn(phone: "+919876543210", code: "246810", termsVersion: "2026-12-16"))
        ) as? [String: Any])
        XCTAssertEqual(Set(body.keys), ["phone", "code", "terms_version"])
        XCTAssertEqual(body["terms_version"] as? String, "2026-12-16")

        // a server from before 8.0 forbids fields it doesn't know: the code must still work, so it is sent again
        // without the field rather than leaving the person stuck on the code step.
        let without = try XCTUnwrap(JSONSerialization.jsonObject(
            with: try Api.encoder.encode(VerifyIn(phone: "+919876543210", code: "246810"))
        ) as? [String: Any])
        XCTAssertEqual(Set(without.keys), ["phone", "code"])
        XCTAssertTrue(Legal.shouldRetryWithoutTermsVersion(ApiError("Extra inputs are not permitted", code: 422)))
        XCTAssertTrue(Legal.shouldRetryWithoutTermsVersion(ApiError("extra fields not permitted", code: 422)))
        XCTAssertFalse(Legal.shouldRetryWithoutTermsVersion(ApiError("Wrong code.", code: 400)),
                       "a wrong code must never be retried as if the field were the problem")
        XCTAssertFalse(Legal.shouldRetryWithoutTermsVersion(ApiError("Enter a valid phone number.", code: 422)))
    }

    /**
     * Re-consent ("We've updated our Terms"): asked only when the server says the stored version is not the current
     * one. A server that doesn't send `terms_current` yet must never trigger it — `@DefaultTrue` sees to that.
     */
    func testReconsentIsAskedOnlyWhenTheServerSaysTheTermsAreNotCurrent() throws {
        let old = try Api.decoder.decode(Me.self, from: Data(#"{"id":"u1","phone":"+91"}"#.utf8))
        XCTAssertTrue(old.termsCurrent, "an older server says nothing: never ask")
        XCTAssertFalse(Legal.needsReconsent(old))

        let current = try Api.decoder.decode(Me.self, from: Data(#"{"id":"u1","phone":"+91","terms_current":true}"#.utf8))
        XCTAssertFalse(Legal.needsReconsent(current))

        let stale = try Api.decoder.decode(Me.self, from: Data(#"{"id":"u1","phone":"+91","terms_current":false}"#.utf8))
        XCTAssertTrue(Legal.needsReconsent(stale))
        XCTAssertFalse(Legal.needsReconsent(nil), "signed out: nothing to re-accept")

        let nulled = try Api.decoder.decode(Me.self, from: Data(#"{"id":"u1","phone":"+91","terms_current":null}"#.utf8))
        XCTAssertTrue(nulled.termsCurrent, "null is not false")

        // Re-accepting goes to POST /api/legal/accept (the server's own route for an app that is already signed in;
        // its MePatch forbids unknown fields, so the profile patch is not the place for it).
        let body = try XCTUnwrap(JSONSerialization.jsonObject(
            with: try Api.encoder.encode(TermsAcceptIn(termsVersion: "2027-02-01"))
        ) as? [String: Any])
        XCTAssertEqual(Set(body.keys), ["terms_version"])
        XCTAssertEqual(body["terms_version"] as? String, "2027-02-01")

        let out = try Api.decoder.decode(TermsAcceptOut.self,
                                         from: Data(#"{"ok":true,"terms_current":true,"terms":"2027-02-01"}"#.utf8))
        XCTAssertTrue(out.ok)
        XCTAssertTrue(out.termsCurrent)
        XCTAssertEqual(out.terms, "2027-02-01")
        // the server may be serving a newer version than the one the app showed: then it is still not current
        let stillStale = try Api.decoder.decode(TermsAcceptOut.self,
                                                from: Data(#"{"ok":true,"terms_current":false,"terms":"2027-03-01"}"#.utf8))
        XCTAssertFalse(stillStale.termsCurrent)
    }

    // MARK: 8.0 — bugs found while reading the app

    /**
     * BUG: `MediaStore.remove(attachmentId:)` looked for files beginning with the RAW attachment id, while
     * `MediaStore.url` writes them under a SANITISED one (anything outside a safe set becomes "_"). For any id that
     * isn't plain alphanumeric the two never met, so the decrypted copy of a disappearing message, a deleted message
     * or a cleared chat stayed on the phone for good — exactly the files Hey promises to erase. Today's server ids
     * are UUID hex, so nothing leaks right now; it would the first time an id changes shape (base64, a prefix, a dot).
     *
     * Both sides now go through `MediaStore.filePrefix`, so they cannot drift apart again.
     */
    func testEveryDecryptedFileCanBeFoundAgainByTheIdItWasWrittenUnder() {
        for id in ["7f3c9a2b4d5e6f708192a3b4c5d6e7f8",            // today: UUID hex
                   "att/7f3c+9a2b=",                              // base64-ish
                   "a b.c",                                       // spaces and dots
                   "../../etc/passwd",                            // nothing may escape the folder
                   "🙂"] {
            let name = MediaStore.url(attachmentId: id, name: "photo.jpg").lastPathComponent
            XCTAssertTrue(name.hasPrefix(MediaStore.filePrefix(attachmentId: id)),
                          "remove() would never find \(name) for id \(id)")
            XCTAssertFalse(name.contains("/"), "a file name must never carry a path separator")
            XCTAssertEqual(MediaStore.url(attachmentId: id, name: "photo.jpg").deletingLastPathComponent().path,
                           MediaStore.directory.path, "and never climb out of the media folder")
        }
        // two different ids never share a prefix that would delete each other's files
        XCTAssertNotEqual(MediaStore.filePrefix(attachmentId: "a1"), MediaStore.filePrefix(attachmentId: "a2"))
        // the name is still sanitised, and an empty one still gets a file name
        XCTAssertEqual(MediaStore.url(attachmentId: "a1", name: "   ").lastPathComponent, "a1-file")
    }

    /**
     * BUG: a tapped `hey://invite/<alias>/<pk>` link sealed a line this phone had never seen. `markVerified` creates
     * the line when there is none — right for a QR read by the camera in person (that IS the verification), wrong for
     * a link, which anyone can put in a message with a key of their choosing. The victim then saw a seal on a line
     * whose key their contact does not hold, until the first bundle fetch turned it into "re-issued".
     *
     * A key now says where it came from: a camera scan may seal an unknown line, an opened link may only confirm a
     * key this phone already holds.
     */
    func testAnOpenedInviteLinkCannotSealALineThisPhoneHasNeverSeen() throws {
        let store = MemorySecretStore()
        let keys = KeyStore(store: store)
        let theirs = HeyCrypto.b64(try HeyCrypto.signKeypair().pk)
        let attacker = HeyCrypto.b64(try HeyCrypto.signKeypair().pk)

        // a link for someone this phone knows nothing about: refused, and nothing is written
        XCTAssertFalse(keys.markVerified(userId: "u2", pk: attacker, proof: .openedLink))
        XCTAssertNil(keys.line("u2"), "an opened link must not invent a line")

        // the camera, in person, still seals from the first message (PROTOCOL §1.3)
        XCTAssertTrue(keys.markVerified(userId: "u3", pk: theirs, proof: .scannedInPerson))
        XCTAssertEqual(keys.line("u3")?.verified, true)
        XCTAssertEqual(keys.line("u3")?.pk, theirs)

        // Night 2 (SECURITY-AUDIT N2-H3): a link that agrees with the held key does NOT seal either — the held key is
        // exactly what a seal is meant to check, and a server in the middle can write the link. Only the camera seals.
        XCTAssertEqual(keys.observe(userId: "u4", pk: theirs), .first)
        XCTAssertEqual(keys.line("u4")?.verified, false)
        XCTAssertFalse(keys.markVerified(userId: "u4", pk: theirs, proof: .openedLink))
        XCTAssertEqual(keys.line("u4")?.verified, false, "an opened link never seals")
        XCTAssertTrue(keys.markVerified(userId: "u4", pk: theirs, proof: .scannedInPerson))
        XCTAssertEqual(keys.line("u4")?.verified, true)

        // and one that disagrees is still refused, whichever way it arrived
        XCTAssertFalse(keys.markVerified(userId: "u4", pk: attacker, proof: .openedLink))
        XCTAssertFalse(keys.markVerified(userId: "u4", pk: attacker, proof: .scannedInPerson))
        XCTAssertEqual(keys.line("u4")?.pk, theirs)
        XCTAssertEqual(keys.line("u4")?.verified, true, "a refused key changes nothing")
    }

    func testRetryAfter() {
        XCTAssertEqual(Api.retryAfter("3600"), 3600)
        XCTAssertNil(Api.retryAfter(nil))
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        XCTAssertEqual(Api.retryAfter("Fri, 15 Jan 2027 09:00:00 GMT", now: now), 3600)
    }

    func testLiveEventsDecodeByType() throws {
        func parse(_ s: String) -> LiveEvent? { LiveEvent.parse(Data(s.utf8)) }
        if case .read(let by, let upTo)? = parse(#"{"type":"read","by":"u2","up_to":41}"#) {
            XCTAssertEqual(by, "u2"); XCTAssertEqual(upTo, 41)
        } else { XCTFail("read") }
        if case .expired(let ids, let with)? = parse(#"{"type":"expired","ids":[41,42],"with":"u2"}"#) {
            XCTAssertEqual(ids, [41, 42]); XCTAssertEqual(with, "u2")
        } else { XCTFail("expired") }
        if case .pinned(_, let gid, let mid, _)? = parse(#"{"type":"pinned","group_id":"g1","message_id":null,"by":"u1"}"#) {
            XCTAssertEqual(gid, "g1"); XCTAssertNil(mid)
        } else { XCTFail("pinned") }
        if case .signal(let callId, _, let signal, let data)? = parse(#"{"type":"signal","call_id":"c1","from":"u2","signal":"ice","data":{"candidate":"x","sdpMLineIndex":0}}"#) {
            XCTAssertEqual(callId, "c1"); XCTAssertEqual(signal, "ice"); XCTAssertEqual(data?["candidate"]?.string, "x")
        } else { XCTFail("signal") }
        if case .message(let m)? = parse(#"{"type":"message","message":{"id":5,"sender_id":"a","recipient_id":"b","kind":"text","created_at":"2026-11-17T09:00:00"}}"#) {
            XCTAssertEqual(m.id, 5)
        } else { XCTFail("message") }
        if case .sosWarning(let at)? = parse(#"{"type":"sos_warning","wipe_at":"2026-11-24T09:00:00+00:00"}"#) {
            XCTAssertNotNil(at)
        } else { XCTFail("sos_warning") }
        if case .unknown(let t, _)? = parse(#"{"type":"something_new"}"#) { XCTAssertEqual(t, "something_new") } else { XCTFail("unknown") }
        XCTAssertNil(parse("not json"))
    }

    // ---- server address ----

    func testCleanAddress() {
        XCTAssertEqual(Api.cleanAddress("  quiet-lake-1234.trycloudflare.com/docs "), "https://quiet-lake-1234.trycloudflare.com")
        XCTAssertEqual(Api.cleanAddress("https://quiet-lake-1234.trycloudflare.com/"), "https://quiet-lake-1234.trycloudflare.com")
        XCTAssertEqual(Api.cleanAddress("192.168.1.5:8000"), "http://192.168.1.5:8000")
        XCTAssertEqual(Api.cleanAddress("localhost:8000/x?y"), "http://localhost:8000")
        XCTAssertEqual(Api.cleanAddress(""), "")
        XCTAssertEqual(Api.errorText(code: 400, body: Data(#"{"detail":"Missing a device — refresh keys and retry"}"#.utf8)),
                       "Missing a device — refresh keys and retry")
        XCTAssertEqual(Api.errorText(code: 422, body: Data(#"{"detail":[{"msg":"field required"}]}"#.utf8)), "field required")
        XCTAssertTrue(ApiError("Missing a device — refresh keys and retry", code: 400).keysOutdated)
    }

    // ---- app lock ----

    func testPinHashMatchesAndroidScheme() {
        // SHA-256(salt || pin), then 5000 × SHA-256(out || salt): deterministic for a given salt.
        let salt = Bytes(repeating: 7, count: 16)
        XCTAssertEqual(AppLock.hash(pin: "1234", salt: salt), AppLock.hash(pin: "1234", salt: salt))
        XCTAssertNotEqual(AppLock.hash(pin: "1234", salt: salt), AppLock.hash(pin: "1235", salt: salt))
        XCTAssertEqual(AppLock.hash(pin: "1234", salt: salt).count, 32)
    }

    // ---- KeyStore + E2ee, offline ----

    private func bundle(for keys: KeyStore, userId: String) throws -> KeyBundle {
        let id = try XCTUnwrap(keys.identity())
        let cert = try HeyCrypto.makeCert(accountSignSk: id.sk, deviceId: userId, deviceSignPk: id.pk)
        let dev = BundleDevice(deviceId: userId, kind: "phone", signPk: HeyCrypto.b64(id.pk), cert: HeyCrypto.b64(cert),
                               spkId: keys.currentSpkId(), spkPk: HeyCrypto.b64(try XCTUnwrap(keys.currentSpkPk())),
                               spkSig: HeyCrypto.b64(try XCTUnwrap(keys.currentSpkSig())))
        return KeyBundle(userId: userId, identityPk: HeyCrypto.b64(id.pk), devices: [dev])
    }

    func testTwoPhonesSealAndOpenThroughE2ee() async throws {
        let api = Api(base: "https://example.invalid", token: nil)
        let aliceKeys = KeyStore(store: MemorySecretStore())
        let bobKeys = KeyStore(store: MemorySecretStore())
        XCTAssertTrue(try aliceKeys.ensureKeys(userId: "alice"))
        XCTAssertTrue(try bobKeys.ensureKeys(userId: "bob"))
        XCTAssertFalse(try aliceKeys.ensureKeys(userId: "alice"), "same account keeps its keys")
        let alice = E2ee(keys: aliceKeys, api: api, onLineSeen: { _, _ in })
        let bob = E2ee(keys: bobKeys, api: api, onLineSeen: { _, _ in })

        let aliceBundle = try bundle(for: aliceKeys, userId: "alice")
        let bobBundle = try bundle(for: bobKeys, userId: "bob")
        let toBob = await alice.accept(bobBundle)
        let toMe = await alice.accept(aliceBundle)
        XCTAssertEqual(toBob.devices.count, 1)
        XCTAssertEqual(toMe.devices.count, 1, "my own devices are checked against MY key")
        _ = await bob.accept(aliceBundle)

        let plain = Plain(t: "text", text: "Locked box", sentAt: 42, silent: true)
        let envs = try await alice.seal(plain, to: [toBob, toMe])
        XCTAssertEqual(envs.map(\.dev).sorted(), ["alice", "bob"])
        let forBob = try XCTUnwrap(envs.first { $0.dev == "bob" })
        let opened = await bob.open(forBob, senderId: "alice")
        XCTAssertEqual(opened.plain?.text, "Locked box")
        XCTAssertEqual(opened.plain?.silent, true)
        let forMe = try XCTUnwrap(envs.first { $0.dev == "alice" })
        let mine = await alice.open(forMe, senderId: "alice")
        XCTAssertEqual(mine.plain?.text, "Locked box", "my other devices (and this one) read what I sent")
        let none = await bob.open(nil, senderId: "alice")
        XCTAssertEqual(none, .noEnvelope)
        let wrong = await bob.open(forMe, senderId: "alice")
        XCTAssertEqual(wrong, .failed, "an envelope for another device never opens")

        // the pair alias is the same on both phones
        let aPk = HeyCrypto.b64(try XCTUnwrap(aliceKeys.identity()).pk)
        let bPk = HeyCrypto.b64(try XCTUnwrap(bobKeys.identity()).pk)
        XCTAssertEqual(alice.pairAlias(theirPkB64: bPk), bob.pairAlias(theirPkB64: aPk))
    }

    func testTofuDetectsAReissuedLine() async throws {
        let api = Api(base: "https://example.invalid", token: nil)
        let mine = KeyStore(store: MemorySecretStore())
        try mine.ensureKeys(userId: "me")
        let seen = SeenRecorder()
        let e2ee = E2ee(keys: mine, api: api, onLineSeen: { id, s in seen.add(id, s) })

        let first = KeyStore(store: MemorySecretStore())
        try first.ensureKeys(userId: "bob")
        _ = await e2ee.accept(try bundle(for: first, userId: "bob"))
        XCTAssertTrue(mine.markVerified(userId: "bob", pk: HeyCrypto.b64(try XCTUnwrap(first.identity()).pk), proof: .scannedInPerson))
        XCTAssertEqual(mine.line("bob")?.verified, true)

        // Bob re-installs: new keys
        let second = KeyStore(store: MemorySecretStore())
        try second.ensureKeys(userId: "bob")
        _ = await e2ee.accept(try bundle(for: second, userId: "bob"))
        let line = try XCTUnwrap(mine.line("bob"))
        XCTAssertFalse(line.verified, "the seal drops")
        XCTAssertTrue(line.reissued, "the alert shows")
        XCTAssertEqual(line.previous, [HeyCrypto.b64(try XCTUnwrap(first.identity()).pk)])
        XCTAssertEqual(seen.all.map { $0.1 }, [.first, .changed])
        // a verify QR with the OLD key no longer seals
        XCTAssertFalse(mine.markVerified(userId: "bob", pk: HeyCrypto.b64(try XCTUnwrap(first.identity()).pk), proof: .scannedInPerson))
    }

    func testPrekeyRotationKeepsThePreviousOneFourteenDays() throws {
        let ks = KeyStore(store: MemorySecretStore())
        try ks.ensureKeys(userId: "me", now: 0)
        XCTAssertFalse(ks.prekeyDue(now: KeyStore.rotateMs - 1))
        XCTAssertTrue(ks.prekeyDue(now: KeyStore.rotateMs))
        let oldSk = try XCTUnwrap(ks.spkSk(id: 1, now: 0))
        let p = try XCTUnwrap(ks.newPrekey())
        XCTAssertEqual(p.id, 2)
        XCTAssertTrue(HeyCrypto.verifySpk(signPk: try XCTUnwrap(ks.identity()).pk, spkId: 2, spkPk: p.keys.pk, sig: p.sig))
        let t = KeyStore.rotateMs
        ks.commitPrekey(p, now: t)
        XCTAssertEqual(ks.currentSpkId(), 2)
        XCTAssertEqual(ks.spkSk(id: 1, now: t + KeyStore.keepPreviousMs - 1), oldSk)
        XCTAssertNil(ks.spkSk(id: 1, now: t + KeyStore.keepPreviousMs))
        ks.wipe()
        XCTAssertNil(ks.identity())
        XCTAssertTrue(ks.lines().isEmpty)
    }
}

/// Collects onLineSeen callbacks (thread-safe).
private final class SeenRecorder: @unchecked Sendable {
    private let lock = NSLock()
    private var items: [(String, KeyStore.Seen)] = []
    func add(_ id: String, _ s: KeyStore.Seen) { lock.lock(); items.append((id, s)); lock.unlock() }
    var all: [(String, KeyStore.Seen)] { lock.lock(); defer { lock.unlock() }; return items }
}

// ---- SECURITY-AUDIT.md B1: the server's `kind` column is untrusted ----
//
// One `UPDATE messages SET kind='image'` turned a view-once photo into an ordinary one, because the app believed the
// server's plaintext column instead of the `kind` sealed inside the envelope (PROTOCOL.md §2.1). Once a message is
// opened, the sealed kind is what it IS; a disagreement is tampering.
extension CoreTests {

    private func b1Message(_ id: Int, serverKind: String) throws -> Message {
        let json = """
        {"id": \(id), "sender_id": "alice", "recipient_id": "bob", "kind": "\(serverKind)",
         "envelope": {"dev": "bob", "from_dev": "alice", "eph": "e-\(id)", "spk": 1, "n": "n-\(id)", "c": "c-\(id)"},
         "attachment_id": "att-\(id)", "created_at": "2026-12-18T09:00:00Z"}
        """
        return try Api.decoder.decode(Message.self, from: Data(json.utf8))
    }

    private func b1CaptureLog(_ body: () -> Void) -> [String] {
        let lines = SealedKindLog()
        let before = SealedKind.onTamper
        SealedKind.onTamper = { lines.add($0) }
        body()
        SealedKind.onTamper = before
        return lines.all
    }

    /// The audit's proof, end to end through the real E2ee: Alice seals a view-once photo, the server relabels it.
    func testB1ServerRelabelsViewOnceAsImageButTheSealedKindWins() async throws {
        let api = Api(base: "https://example.invalid", token: nil)
        let aliceKeys = KeyStore(store: MemorySecretStore()); let bobKeys = KeyStore(store: MemorySecretStore())
        try aliceKeys.ensureKeys(userId: "alice"); try bobKeys.ensureKeys(userId: "bob")
        let alice = E2ee(keys: aliceKeys, api: api, onLineSeen: { _, _ in })
        let bob = E2ee(keys: bobKeys, api: api, onLineSeen: { _, _ in })
        let toBob = await alice.accept(try bundle(for: bobKeys, userId: "bob"))
        _ = await bob.accept(try bundle(for: aliceKeys, userId: "alice"))
        let sealed = Plain(t: "file", text: "secret caption", kind: "viewonce", key: "k", nonce: "n", hash: "h",
                           name: "photo.jpg", mime: "image/jpeg", size: 10, sentAt: 7)
        let envs = try await alice.seal(sealed, to: [toBob])
        let env = try XCTUnwrap(envs.first)

        var m = try b1Message(9001, serverKind: "image") // the tampered row
        m.envelope = env
        XCTAssertEqual(m.kind, "image", "not opened yet: the server's word is all there is")
        XCTAssertFalse(m.kindTampered)

        let opened = await bob.open(env, senderId: "alice")
        XCTAssertEqual(opened.plain?.kind, "viewonce")
        let log = b1CaptureLog {
            XCTAssertEqual(m.kind, "viewonce", "the sealed kind wins")
            XCTAssertEqual(m.kind, "viewonce")
        }
        XCTAssertTrue(m.kindTampered, "a disagreement is tampering")
        XCTAssertEqual(m.serverKind, "image", "the server's column is still there to inspect")
        XCTAssertEqual(log.count, 1, "logged once per message: \(log)")
        XCTAssertTrue(log.first?.contains("9001") == true)
        XCTAssertFalse(log.first?.contains("secret caption") == true, "no content in the log")
        XCTAssertFalse(log.first?.contains(env.c) == true, "no ciphertext in the log")
        // every copy the app makes keeps the verdict (the envelope travels with it)
        var read = m; read.read = true; read.opened = true
        XCTAssertEqual(read.kind, "viewonce")
    }

    func testB1GroupMessagesGetTheSameRule() throws {
        let json = """
        {"id": 77, "group_id": "g1", "sender_id": "alice", "kind": "image",
         "envelope": {"dev": "bob", "from_dev": "alice", "eph": "e-g77", "spk": 1, "n": "n-g77", "c": "c-g77"},
         "created_at": "2026-12-18T09:00:00Z"}
        """
        let g = try Api.decoder.decode(GroupMessage.self, from: Data(json.utf8))
        SealedKind.record(try XCTUnwrap(g.envelope), t: "file", kind: "viewonce")
        _ = b1CaptureLog { XCTAssertEqual(g.kind, "viewonce") }
        XCTAssertTrue(g.kindTampered)
        XCTAssertEqual(g.serverKind, "image")
    }

    func testB1AgreementIsNotTampering() throws {
        for (i, k) in ["image", "video", "audio", "file", "viewonce"].enumerated() {
            let m = try b1Message(9100 + i, serverKind: k)
            SealedKind.record(try XCTUnwrap(m.envelope), t: "file", kind: k)
            let log = b1CaptureLog { XCTAssertEqual(m.kind, k) }
            XCTAssertFalse(m.kindTampered, k)
            XCTAssertTrue(log.isEmpty, "nothing logged for an honest message: \(log)")
        }
        let t = try b1Message(9200, serverKind: "text")
        SealedKind.record(try XCTUnwrap(t.envelope), t: "text", kind: nil)
        XCTAssertEqual(t.kind, "text")
        XCTAssertFalse(t.kindTampered)
        // and the memberwise init still takes `kind:` (the server's label)
        let plainInit = Message(id: 1, senderId: "a", recipientId: "b", kind: "viewonce", createdAt: Date())
        XCTAssertEqual(plainInit.kind, "viewonce")
        XCTAssertEqual(plainInit.serverKind, "viewonce")
    }

    func testB1SealedWinsInEveryDirection() {
        let vo = SealedKind.Fact(t: "file", kind: "viewonce")
        for server in ["image", "text", "file", "video", "audio", "system", ""] {
            XCTAssertEqual(SealedKind.effective(serverKind: server, fact: vo), "viewonce", server)
            XCTAssertTrue(SealedKind.tampered(serverKind: server, fact: vo), server)
        }
        XCTAssertEqual(SealedKind.effective(serverKind: "image", fact: .init(t: "text", kind: nil)), "text")
        XCTAssertEqual(SealedKind.effective(serverKind: "viewonce", fact: .init(t: "file", kind: "image")), "image",
                       "the sender decides; the server can't make an ordinary photo view-once either")
        XCTAssertEqual(SealedKind.effective(serverKind: "image", fact: .init(t: "file", kind: "hologram")), "file")
        XCTAssertEqual(SealedKind.effective(serverKind: "viewonce", fact: .init(t: "file", kind: "hologram")), "viewonce",
                       "an unknown sealed kind is never weaker than view-once")
        XCTAssertEqual(SealedKind.effective(serverKind: "image", fact: .init(t: "file", kind: nil)), "file")
        XCTAssertEqual(SealedKind.effective(serverKind: "image", fact: nil), "image")
        XCTAssertFalse(SealedKind.tampered(serverKind: "image", fact: nil))
    }
}

/// Collects tamper log lines (thread-safe).
private final class SealedKindLog: @unchecked Sendable {
    private let lock = NSLock()
    private var items: [String] = []
    func add(_ s: String) { lock.lock(); items.append(s); lock.unlock() }
    var all: [String] { lock.lock(); defer { lock.unlock() }; return items }
}
