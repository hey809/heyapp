import XCTest

/// Walks a brand-new account through sign-up against a throwaway Hey server on the CI Mac (ios.yml starts it at
/// http://127.0.0.1:8000 with DEMO_OTP on), then opens the main tabs and sends a message to yourself.
///
/// Every step leaves a screenshot attachment (kept even when the test passes); ios.yml exports them from the
/// .xcresult and prints them into the log, so each screen can be looked at without an iPhone.
///
/// The walk is deliberately forgiving: a step that cannot find its control records a screenshot and an issue,
/// and the walk carries on, so one changed label costs one screen, not the whole run.
final class SignUpWalkTests: XCTestCase {
    private var app: XCUIApplication!
    private var step = 0

    override func setUp() {
        continueAfterFailure = true
        app = XCUIApplication()
        let server = ProcessInfo.processInfo.environment["HEY_UI_SERVER"] ?? "http://127.0.0.1:8000"
        // UserDefaults' argument domain: the saved server address the app reads on start (PrefKey.server).
        app.launchArguments += ["-server", server]
        app.launch()
    }

    func testSignUpAndMessageYourself() {
        shot("launch")

        tap(["Create account"], "welcome")

        // Phone number + the Terms checkbox.
        type(into: "Phone number", "9000000002")
        tickTerms()
        shot("phone-filled")
        tap(["Continue"], "phone")

        // Demo servers return the code: "Fill in" submits it.
        tap(["Fill in", "Skip for now"], "code", wait: 15)
        // 20 Dec: the code was sent twice (the hidden field re-fired after the first verify), so the profile step
        // opened under a red "Wrong code". Nothing on the next screen may say the code was wrong.
        let wrong = app.staticTexts.matching(NSPredicate(format: "label CONTAINS 'Wrong code'")).firstMatch
        XCTAssertFalse(wrong.waitForExistence(timeout: 3), "The profile step shows a wrong-code error after a right code")

        // Profile.
        type(into: "Full name", "Ravi Menon")
        type(into: "Username", "ravi_ios_ci")
        tap(["Date of birth, required"], "dob")
        dismissKeyboard()
        shot("profile-filled")
        tap(["Continue"], "profile")

        // Face check, then the ID step: both optional.
        tap(["Verify later", "Not now", "Skip for now"], "face", wait: 15)
        tap(["Verify later", "Not now", "Skip for now"], "id", wait: 10)

        // PIN, twice.
        enterPin("1357")
        tap(["Continue"], "pin-1")
        enterPin("1357")
        tap(["Save PIN", "Continue"], "pin-2")

        // Notification primer.
        tap(["Not now"], "notifications", wait: 10)
        shot("chats")

        for tab in ["Groups", "Calls", "Settings", "Chats"] {
            if app.buttons[tab].firstMatch.waitForExistence(timeout: 3) {
                app.buttons[tab].firstMatch.tap()
                shot("tab-\(tab.lowercased())")
            }
        }

        // New chat → Message yourself → send.
        tap(["New chat"], "new-chat")
        tap(["Message yourself"], "message-yourself")
        type(into: "Message", "Hello from the CI iPhone")
        tap(["Send"], "chat-sent", wait: 5)
        sleep(3)
        shot("chat-after-send")
    }

    // MARK: - helpers

    /// Saves a screenshot of the whole screen as an attachment named "NN-name".
    private func shot(_ name: String) {
        step += 1
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = String(format: "%02d-%@", step, name)
        a.lifetime = .keepAlways
        add(a)
    }

    /// The first hittable element (button, or any element) whose label is one of `labels`.
    private func find(_ labels: [String], wait: TimeInterval) -> XCUIElement? {
        let deadline = Date().addingTimeInterval(wait)
        repeat {
            for l in labels {
                for q in [app.buttons, app.staticTexts, app.otherElements] {
                    let e = q[l].firstMatch
                    if e.exists && e.isHittable { return e }
                }
            }
            usleep(300_000)
        } while Date() < deadline
        return nil
    }

    /// Taps the first of `labels` that appears, then screenshots the next screen as `after`.
    private func tap(_ labels: [String], _ after: String, wait: TimeInterval = 8) {
        guard let e = find(labels, wait: wait) else {
            shot("missing-\(after)")
            XCTFail("No \(labels) on screen for step \(after)")
            return
        }
        // A disabled button waits a little for the screen to enable it.
        var tries = 0
        while !e.isEnabled && tries < 10 { usleep(300_000); tries += 1 }
        e.tap()
        sleep(2)
        shot(after)
    }

    private func type(into label: String, _ text: String) {
        let candidates = [app.textFields[label].firstMatch, app.textViews[label].firstMatch, app.secureTextFields[label].firstMatch]
        for _ in 0..<20 {
            if let f = candidates.first(where: { $0.exists }) {
                f.tap()
                f.typeText(text)
                return
            }
            usleep(400_000)
        }
        shot("missing-field-\(label.lowercased().replacingOccurrences(of: " ", with: "-"))")
        XCTFail("No field \(label)")
    }

    /// The Terms line is one control; only the box itself ticks (the words open the pages), so tap its left edge.
    private func tickTerms() {
        let q = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH 'I agree to the'"))
        let e = q.firstMatch
        guard e.waitForExistence(timeout: 5) else { shot("missing-terms"); XCTFail("No Terms checkbox"); return }
        dismissKeyboard()
        e.coordinate(withNormalizedOffset: CGVector(dx: 0.0, dy: 0.5)).withOffset(CGVector(dx: 14, dy: 0)).tap()
        sleep(1)
    }

    private func enterPin(_ pin: String) {
        for d in pin {
            let key = app.buttons[String(d)].firstMatch
            if key.waitForExistence(timeout: 8) { key.tap() } else { shot("missing-pin-key"); XCTFail("No PIN key \(d)"); return }
        }
        shot("pin-entered")
    }

    private func dismissKeyboard() {
        if app.keyboards.count > 0 {
            if app.keyboards.buttons["Done"].exists { app.keyboards.buttons["Done"].tap() }
            else if app.toolbars.buttons["Done"].exists { app.toolbars.buttons["Done"].tap() }
            else { app.swipeDown() }
        }
    }
}
