import XCTest

/// Walks a brand-new account through sign-up against a throwaway Hey server on the CI Mac (ios.yml starts it at
/// http://127.0.0.1:8000 with DEMO_OTP on), then opens the main tabs and sends a message to yourself.
///
/// Every step leaves a screenshot attachment (kept even when the test passes); ios.yml exports them from the
/// .xcresult and prints them into the log, so each screen can be looked at without an iPhone.
///
/// The walk is deliberately forgiving: a step that cannot find its control records a screenshot and an issue,
/// and the walk carries on, so one changed label costs one screen, not the whole run.
///
/// Then other people (`walkWithPeers`): ios.yml runs server/tools/e2e_peer.py on the same server — two scripted
/// users with real keys. @peer_asks has asked this user to connect; @peer_accepts accepts any request and seals a
/// reply to every message. The walk accepts one, connects with the other, opens the chat, sends a message, waits for
/// the reply to open on this phone, then visits the profile, locks and unlocks Hey with the PIN, and signs out.
/// Those steps are softer still: a missing control is a "missing-…" screenshot and a "WALK MISSING" line in the log
/// (summed up at the end), never a test failure. Only the app no longer running (a crash) fails the test.
///
/// Night 3 (for the UI team, who see the redesign only through these screenshots): the walk also asks Meera for a longer
/// conversation (~15 messages: long, emoji-only, links, Hindi — e2e_peer.py BURST), long-presses a bubble, opens the
/// attachment sheet, the chat's ⋮ and the Line page, Group info, Edit profile, My code, every Settings row's first
/// screen, and the Log in screen after signing out. All of it soft. `testSignUpLargestText` then signs a second
/// account up at the largest accessibility text size and screenshots the main screens again (names end in -xxxl,
/// numbered from 101 so they sort after the first walk).
final class SignUpWalkTests: XCTestCase {
    private var app: XCUIApplication!
    private var step = 0
    /// Appended to every screenshot name ("-xxxl" in the large-text walk).
    private var suffix = ""
    /// The large-text walk: a missing control during sign-up is a soft miss there too, not a failed test.
    private var lenient = false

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

        // iOS has four tabs (RootView.MainView); Settings is in the ⋮ menu, visited in walkWithPeers.
        for tab in ["Groups", "People", "Calls", "Chats"] {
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

        walkWithPeers()
    }

    // MARK: - other people (server/tools/e2e_peer.py)

    private let peerA = (name: "Meera Peer", username: "peer_accepts")  // accepts requests, replies to messages
    private let peerB = (name: "Kiran Peer", username: "peer_asks")     // has asked this user to connect
    private var missing: [String] = []

    private func walkWithPeers() {
        backToTabs()

        // 1. People: Kiran's request is waiting. Accept it (found by username, so the button is the row's own).
        openTab("People")
        shot("people-requests")
        if search(peerB.username) {
            shot("people-search-asks")
            rowAction(peerB.name, button: "Accept", step: "accept-request")
        }

        if halted() { return }
        // 2. Find Meera, connect, look at her profile.
        if search(peerA.username) {
            shot("people-search-accepts")
            rowAction(peerA.name, button: "Connect", step: "connect")
            if let row = element(containing: peerA.name, wait: 3) {
                row.coordinate(withNormalizedOffset: CGVector(dx: 0.35, dy: 0.5)).tap()
                sleep(2)
                shot("peer-profile")
                softTap(["Back"], "back-from-peer-profile", shotAfter: false)
            } else { soft("peer-profile") }
        }
        hideKeyboard()

        if halted() { return }
        // 3. Meera accepts within seconds and sends a sealed greeting; both new chats show in the list.
        sleep(8)
        // 87a0c18: the keyboard (and iOS's one-time "slide to type" card over it) was still up from the search and
        // covered the tab bar, so this stayed on People and step 4 opened Meera's PROFILE from the search results.
        openTab("Chats")
        shot("chats-with-peers")

        if halted() { return }
        // 4. Open Meera's chat, write, send, and wait for her sealed reply to open on this phone.
        if let row = element(containing: peerA.name, wait: 10) {
            row.tap()
            sleep(3)
            // A row that opened the profile instead: its "Message" button opens the chat.
            if !messageFieldExists(), let msg = find(["Message"], wait: 2) {
                print("WALK NOTE: peer-chat: the row opened a profile, not the chat; using its Message button")
                msg.tap()
                sleep(3)
            }
            shot("peer-chat")
            if softType(into: "Message", "Hello Meera, this is the CI iPhone") { softTap(["Send"], "peer-chat-sent") }
            if element(containing: "reply from Meera", wait: 25) != nil { shot("peer-chat-reply") } else { soft("peer-reply-not-shown") }
            if halted() { return }
            // Meera follows her reply with a text containing double quotes (Android's accessibility tree lost one).
            let quoted = element(containing: "Quote check", wait: 12) != nil
            shot("quote-check")
            print("WALK NOTE: quote-check: a message containing double quotes \(quoted ? "IS" : "is NOT") in the accessibility tree")
            walkChatExtras()
            backToTabs()
        } else {
            soft("peer-chat")
        }

        if halted() { return }
        // 4b. A group with both peers (PROTOCOL.md §3): Meera answers in the group after checking its sealed "g".
        walkGroup()
        backToTabs()

        if halted() { return }
        // 4c. The chat list with everything in it: Meera, Kiran (unread follow-ups), Message yourself, CI group.
        openTab("Chats")
        shot("chats-list-full")

        if halted() { return }
        // 5. My profile.
        if openMenuItem("My profile", step: "my-profile") {
            sleep(2)
            shot("my-profile")
            if let edit = find(["Edit profile"], wait: 4) {
                edit.tap()
                sleep(2)
                shot("edit-profile")
                hideKeyboard()
                // 42578b5: app.swipeUp() started on the inline date-of-birth wheel and turned it (December → October),
                // so Back asked "Discard changes?". Scroll from above the wheel instead, and never save here.
                drag(from: 0.30, to: 0.08)
                shot("edit-profile-2")
                softTap(["Back"], "back-from-edit-profile", shotAfter: false)
                discardIfAsked()
            } else { soft("edit-profile") }
            app.swipeUp()
            usleep(600_000)
            shot("my-profile-2")
            backToTabs()
        }

        if halted() { return }
        // 5b. My code (Invite code & QR), then every Settings row's first screen.
        if openMenuItem("Invite code & QR", step: "my-code") { sleep(2); shot("my-code"); backToTabs() }
        walkSettingsSections()
        backToTabs()

        if halted() { return }
        // 6. Lock and unlock: App lock ▸ Immediately, leave Hey, come back, type the PIN.
        if openMenuItem("Settings", step: "settings") {
            sleep(2)
            shot("settings")
            if let lock = scrollTo(prefix: "App lock") {
                lock.tap()
                sleep(2)
                shot("app-lock")
                if let now = element(containing: "Immediately", wait: 4) { now.tap(); sleep(1); shot("app-lock-immediately") }
                else { soft("lock-immediately") }
            } else { soft("app-lock") }
        }
        backToTabs()
        XCUIDevice.shared.press(.home)
        sleep(3)
        app.activate()
        sleep(3)
        shot("locked")
        if element(containing: "Enter your PIN", wait: 5) != nil {
            enterPin("1357")
            let unlock = app.buttons["Unlock"].firstMatch
            if unlock.exists && unlock.isHittable && unlock.isEnabled { unlock.tap() }
            sleep(2)
            if element(containing: "Enter your PIN", wait: 1) != nil { soft("still-locked") } else { shot("unlocked") }
        } else {
            soft("lock-screen")
        }

        if halted() { return }
        // 7. Sign out (last: it ends the session). Settings ▸ Sign out ▸ confirm in the alert.
        backToTabs()
        if openMenuItem("Settings", step: "settings-for-sign-out") {
            sleep(2)
            if let out = scrollTo(prefix: "Sign out") {
                out.tap()
                sleep(1)
                shot("sign-out-confirm")
                let confirm = app.alerts.buttons["Sign out"].firstMatch
                if confirm.waitForExistence(timeout: 4) { confirm.tap() } else { soft("sign-out-confirm-button") }
                sleep(4)
                shot("signed-out")
                if find(["Create account", "Log in"], wait: 8) == nil { soft("welcome-after-sign-out") }
                walkSignedOut()
            } else { soft("sign-out") }
        }

        if halted() { return }
        print("WALK SUMMARY: " + (missing.isEmpty ? "every peer step found its control" : "missing: " + missing.joined(separator: ", ")))
        // The one hard failure: Hey is no longer running, i.e. it crashed somewhere in the walk.
        XCTAssertEqual(app.state, .runningForeground, "Hey is not running at the end of the walk (crash?)")
    }

    /// Chats ▸ New chat ▸ New group, name it "CI group", tick both peers, create, write; wait for Meera's group reply.
    private func walkGroup() {
        if halted() { return }
        openTab("Chats")
        guard let newChat = find(["New chat"], wait: 5) else { soft("new-chat-for-group"); return }
        newChat.tap()
        sleep(2)
        guard let newGroup = find(["New group"], wait: 5) else { soft("new-group"); return }
        newGroup.tap()
        sleep(2)
        shot("group-create")
        var name = app.textFields["Group name"].firstMatch
        if !name.waitForExistence(timeout: 4) {
            name = app.textFields.matching(NSPredicate(format: "placeholderValue == %@", "Group name")).firstMatch
            if !name.exists { name = app.textFields.firstMatch }  // the first field on this screen is the name
        }
        if name.waitForExistence(timeout: 2) { name.tap(); name.typeText("CI group") } else { soft("group-name") }
        hideKeyboard()
        for who in [peerA.name, peerB.name] {
            if let row = element(containing: who, wait: 4) { row.tap(); usleep(700_000) } else { soft("group-pick-\(who.split(separator: " ")[0].lowercased())") }
        }
        shot("group-members-picked")
        guard let create = find(["Create group"], wait: 4) else { soft("create-group"); return }
        var tries = 0
        while !create.isEnabled && tries < 10 { usleep(300_000); tries += 1 }
        create.tap()
        sleep(4)
        shot("group-chat")
        if softType(into: "Message", "Hello CI group, this is the CI iPhone") { softTap(["Send"], "group-sent") }
        if element(containing: "Meera here in CI group", wait: 30) != nil { shot("group-reply") } else { soft("group-reply-not-shown") }
        if halted() { return }
        // Group info, from the group chat's ⋮.
        hideKeyboard()
        if openBarMenu("group-menu") {
            if let info = find(["Group info"], wait: 3) {
                info.tap()
                sleep(2)
                shot("group-info")
                app.swipeUp()
                usleep(600_000)
                shot("group-info-2")
            } else { soft("group-info"); closeMenu() }
        }
    }

    /// In Meera's chat, after her reply: a longer conversation (she sends ~15 messages when asked "more please"), the
    /// long-press menu on a bubble, the attachment sheet, the chat's ⋮ and the Line & security code page.
    private func walkChatExtras() {
        if halted() { return }
        print("WALK NOTE: chat extras: a longer conversation, message menu, attach sheet, chat menu, Line page")
        if softType(into: "Message", "Could you write more please") { softTap(["Send"], "burst-sent", shotAfter: false) }
        hideKeyboard()
        // 42578b5: the burst arrived (the jump button showed "16") but the list stays where it is while it is not at the
        // bottom, so wait for the messages, then use the jump button the way a person would.
        // 1f18c3a (walk-37 vs 41): the list follows now, but the check gave up before the last of the 15 landed, and it
        // required the bubble to be hittable (the keyboard covers the bottom of the list). Up to 90 s; existence counts.
        var burst = false
        let endQuery = app.staticTexts.matching(NSPredicate(format: "label CONTAINS %@", "end of the burst")).firstMatch
        let deadline = Date().addingTimeInterval(90)
        repeat {
            if let jump = find(["Go to the newest message"], wait: 1) { _ = safeTap(jump, "jump-to-newest"); sleep(1) }
            if (softly("burst", wait: 5) { endQuery.exists ? true : nil }) == true { burst = true; break }
            sleep(2)
        } while Date() < deadline && stalledAt == nil
        if burst { sleep(1); shot("peer-chat-many") } else { soft("burst-not-shown") }
        if halted() { return }
        // Drags on the message list itself (between the header and the composer, which with the keyboard up is roughly
        // 0.15–0.50 of the screen). A plain app.swipeUp() starts mid-screen, on the keyboard/composer, and did not scroll
        // the list back down (IU3, walk-39/41 still near the top).
        drag(from: 0.22, to: 0.48)
        shot("peer-chat-scrolled-up")
        drag(from: 0.22, to: 0.48)
        shot("peer-chat-scrolled-up-2")
        for _ in 0..<4 { drag(from: 0.46, to: 0.18) }
        if let jump = find(["Go to the newest message"], wait: 1) { jump.tap(); sleep(1) }

        if halted() { return }
        // Long-press a bubble: its menu (Pin, Copy, What the server sees, Report…). A tap on the dimmed background closes it.
        if let bubble = element(containing: "end of the burst", wait: 3) ?? element(containing: "reply from Meera", wait: 3) {
            bubble.press(forDuration: 1.2)
            sleep(1)
            shot("message-menu")
            closeContextMenu()
        } else { soft("message-long-press") }

        if halted() { return }
        if let attach = find(["Attach"], wait: 4) ?? existing(button: "Attach", step: "attach") {
            if safeTap(attach, "attach") {
                sleep(2)
                shot("attach-sheet")
                // 1f18c3a (walk-41): dismissSheet() found no dismiss region and left the sheet up over the ⋮.
                if !closeAttachSheet() { soft("attach-sheet-close"); return }
            }
        } else { soft("attach") }

        if halted() { return }
        hideKeyboard()
        if openBarMenu("chat-menu") {
            shot("chat-menu")
            if let line = find(["Line & security code"], wait: 3) {
                line.tap()
                sleep(2)
                shot("line-page")
                app.swipeUp()
                usleep(600_000)
                shot("line-page-2")
                softTap(["Back"], "back-from-line", shotAfter: false)
            } else { soft("line-page"); closeMenu() }
        }
    }

    /// Settings: the top level in four scroll positions, then the first screen of each row, each from a freshly opened
    /// Settings (so nothing depends on where Back leaves the scroll position).
    private func walkSettingsSections() {
        if halted() { return }
        if openMenuItem("Settings", step: "settings-all") {
            sleep(2)
            shot("settings-all")
            for i in 2...4 { app.swipeUp(); usleep(600_000); shot("settings-all-\(i)") }
        }
        backToTabs()
        for title in ["Verification", "Invite code & QR", "Linked devices", "Privacy & encryption", "Scheduled messages", "About Hey"] {
            if halted() { return }
            let slug = slugOf(title)
            guard openMenuItem("Settings", step: "settings-for-\(slug)") else { backToTabs(); continue }
            sleep(2)
            if let row = scrollTo(prefix: title) {
                row.tap()
                sleep(2)
                shot("settings-\(slug)")
                if title == "Privacy & encryption" {
                    for i in 2...3 { app.swipeUp(); usleep(600_000); shot("settings-\(slug)-\(i)") }
                }
                dismissSheet()
            } else { soft("settings-\(slug)") }
            backToTabs()
        }
    }

    /// After signing out: the Log in screen, and back to the welcome screen.
    private func walkSignedOut() {
        if halted() { return }
        guard let login = find(["Log in"], wait: 5) else { soft("log-in"); return }
        login.tap()
        sleep(2)
        shot("log-in")
        hideKeyboard()
        if find(["Create account"], wait: 2) == nil { softTap(["Back"], "back-from-log-in", shotAfter: false) }
        sleep(1)
        shot("welcome-again")
    }

    // MARK: - the walk again, at the largest accessibility text size

    /// A second account, signed up at Accessibility XXXL (the largest Dynamic Type size), and the main screens again.
    /// Runs after testSignUpAndMessageYourself (XCTest runs a class's tests in alphabetical order), which ends signed
    /// out. No peers here; everything is soft.
    func testSignUpLargestText() {
        lenient = true
        suffix = "-xxxl"
        step = 100
        app.terminate()
        app.launchArguments += ["-UIPreferredContentSizeCategoryName", "UICTContentSizeCategoryAccessibilityXXXL"]
        app.launch()
        sleep(2)
        shot("launch")
        if find(["Create account"], wait: 5) == nil {
            // The first walk left Hey somewhere else: back to the welcome screen, or sign out.
            print("WALK NOTE: xxxl: not on the welcome screen at launch; trying Back, then Sign out")
            if let back = find(["Back"], wait: 2) { back.tap(); sleep(1) }
            else if app.tabBars.buttons["Chats"].firstMatch.exists { signOut(step: "xxxl-pre-sign-out") }
        }
        if find(["Log in"], wait: 3) != nil {
            softTap(["Log in"], "log-in")
            hideKeyboard()
            if find(["Create account"], wait: 2) == nil { softTap(["Back"], "back-from-log-in", shotAfter: false) }
        }

        tap(["Create account"], "welcome")
        type(into: "Phone number", "9000000003")
        tickTerms()
        shot("phone-filled")
        tap(["Continue"], "phone")
        tap(["Fill in", "Skip for now"], "code", wait: 15)
        type(into: "Full name", "Ravi Large")
        type(into: "Username", "ravi_xl_ci")
        tap(["Date of birth, required"], "dob")
        dismissKeyboard()
        shot("profile-filled")
        tap(["Continue"], "profile")
        tap(["Verify later", "Not now", "Skip for now"], "face", wait: 15)
        tap(["Verify later", "Not now", "Skip for now"], "id", wait: 10)
        enterPin("1357")
        tap(["Continue"], "pin-1")
        enterPin("1357")
        tap(["Save PIN", "Continue"], "pin-2")
        // 74ca634 (walk-116): at this size the notifications primer's buttons are below the bottom of its sheet. The
        // sheet (RootView) is a ScrollView with medium and large detents, so drag INSIDE it: the first drag grows it to
        // full height, the next ones scroll to "Not now". The lenient retry's drags start above the sheet and miss it.
        // 1f18c3a (walk-116): no sheet at all. The first walk, on the same simulator, answered "Not now", and the primer
        // then waits three days (PushPrimer) — so here it is usually not offered, which is right, not a miss.
        if find(["Not now"], wait: 8) == nil {
            if element(containing: "Know when someone messages you", wait: 2) != nil {
                for _ in 0..<5 {
                    drag(from: 0.88, to: 0.40)
                    if find(["Not now"], wait: 1) != nil { break }
                }
                tap(["Not now"], "notifications", wait: 4)
            } else {
                print("WALK NOTE: xxxl: the notifications primer was not offered (declined in the first walk; it waits three days)")
                shot("no-notifications-primer")
            }
        } else {
            tap(["Not now"], "notifications", wait: 4)
        }
        shot("chats")

        for tab in ["Groups", "People", "Calls", "Chats"] {
            if halted() { break }
            openTab(tab)
            shot("tab-\(tab.lowercased())")
        }
        if !halted() {
            softTap(["New chat"], "new-chat")
            softTap(["Message yourself"], "message-yourself")
            if softType(into: "Message", "Checking large text: this bubble should wrap, not clip.") { softTap(["Send"], "chat-sent") }
            hideKeyboard()
            backToTabs()
        }
        if !halted(), openMenuItem("My profile", step: "my-profile") {
            sleep(2)
            shot("my-profile")
            softTap(["Edit profile"], "edit-profile")
            backToTabs()
            discardIfAsked()
            backToTabs()
        }
        if !halted(), openMenuItem("Invite code & QR", step: "my-code") { sleep(2); shot("my-code"); backToTabs() }
        if !halted(), openMenuItem("Settings", step: "settings") {
            sleep(2)
            shot("settings")
            app.swipeUp()
            usleep(600_000)
            shot("settings-2")
            if let p = scrollTo(prefix: "Privacy & encryption") { p.tap(); sleep(2); shot("settings-privacy-encryption") }
            else { soft("settings-privacy-encryption") }
        }
        backToTabs()
        // Signed out again, so the simulator is left as the first walk found it.
        if !halted() { signOut(step: "sign-out") }

        if halted() { return }
        print("WALK SUMMARY (xxxl): " + (missing.isEmpty ? "every step found its control" : "missing: " + missing.joined(separator: ", ")))
        XCTAssertEqual(app.state, .runningForeground, "Hey is not running at the end of the large-text walk (crash?)")
    }

    /// Settings ▸ Sign out ▸ confirm, softly.
    private func signOut(step name: String) {
        backToTabs()
        guard openMenuItem("Settings", step: "settings-for-\(name)") else { return }
        sleep(2)
        guard let out = scrollTo(prefix: "Sign out") else { soft(name); return }
        out.tap()
        sleep(1)
        let confirm = app.alerts.buttons["Sign out"].firstMatch
        if confirm.waitForExistence(timeout: 4) { confirm.tap() } else { soft("\(name)-confirm-button") }
        sleep(4)
        shot("signed-out")
    }

    /// A message's context menu: closed with a tap on the blurred background at the bottom right, away from the menu
    /// (the walk long-presses Meera's bubbles, whose menu opens on the left). 42578b5: a tap at the very top did not
    /// close it, and the attach and chat-menu steps then found nothing.
    private func closeContextMenu() {
        if stalledAt != nil { return }
        for _ in 0..<2 {
            guard app.buttons["What the server sees"].firstMatch.exists || app.buttons["Copy"].firstMatch.exists else { return }
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.92, dy: 0.94)).tap()
            sleep(1)
        }
        if app.buttons["What the server sees"].firstMatch.exists { print("WALK NOTE: the message menu is still open") }
    }

    /// The ⋮ of a chat or group chat ("More options"). If XCTest finds it but calls it not hittable, it is tapped
    /// anyway; if not found at all, the buttons on screen are printed so the label can be compared.
    private func openBarMenu(_ step: String) -> Bool {
        if let more = find(["More options"], wait: 4) ?? existing(button: "More options", step: step) {
            if safeTap(more, step) { sleep(1); return true }
            soft(step)
            return false
        }
        if stalledAt == nil {
            let labels = app.buttons.allElementsBoundByIndex.prefix(14).map { "'\($0.label)'" }.joined(separator: ", ")
            print("WALK NOTE: \(step): no 'More options' button; buttons on screen: \(labels)")
        }
        soft(step)
        return false
    }

    /// A button with this exact label that exists but did not count as hittable (keyboard up), or nil.
    private func existing(button label: String, step: String) -> XCUIElement? {
        if stalledAt != nil { return nil }
        let e = app.buttons.matching(NSPredicate(format: "label == %@", label)).firstMatch
        guard e.exists else { return nil }
        // Never through a sheet, menu or alert (1f18c3a: the attach sheet covered the ⋮, and the forced tap threw).
        if overlayUp() {
            print("WALK NOTE: \(step): '\(label)' exists but a sheet, menu or alert is over it; not tapping")
            return nil
        }
        print("WALK NOTE: \(step): '\(label)' exists but is not hittable; tapping it anyway")
        return e
    }

    /// A sheet, menu or alert is on screen (the attach sheet's actions, a message menu, a dismiss region, an alert).
    private func overlayUp() -> Bool {
        if app.alerts.count > 0 { return true }
        for l in ["Photo or video", "Document", "View once", "What the server sees", "PopoverDismissRegion"] {
            if app.buttons[l].firstMatch.exists || app.staticTexts[l].firstMatch.exists { return true }
        }
        return false
    }

    /// A tap whose XCTest failure (kAXErrorCannotComplete, "failed to scroll to visible") is a soft miss, not a failed walk.
    private func safeTap(_ e: XCUIElement, _ step: String) -> Bool {
        let done: Bool? = softly("tap \(step)", wait: 10) { e.tap(); return true }
        if done == nil { print("WALK NOTE: \(step): the tap failed") }
        return done == true
    }

    /// Closes the attachment sheet and checks it has gone: a drag down from its top edge, then a tap on the dimmed area
    /// above it. True once "Photo or video" / "Document" are no longer on screen.
    private func closeAttachSheet() -> Bool {
        func up() -> Bool { app.buttons["Document"].firstMatch.exists || app.staticTexts["Document"].firstMatch.exists
            || app.buttons["Photo or video"].firstMatch.exists || app.staticTexts["Photo or video"].firstMatch.exists }
        if stalledAt != nil { return false }
        dismissSheet()
        if !up() { return true }
        for y in [0.50, 0.40, 0.30] as [CGFloat] {
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: y))
                .press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.98)))
            sleep(1)
            if !up() { return true }
        }
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.2)).tap()
        sleep(1)
        if !up() { return true }
        print("WALK NOTE: the attach sheet is still open after a drag down and a tap above it")
        return false
    }

    /// "Discard changes?" (Edit profile, left with edits): Discard — the walk never saves an edit it made by accident.
    private func discardIfAsked() {
        if stalledAt != nil { return }
        let discard = app.alerts.buttons["Discard"].firstMatch
        if discard.exists {
            print("WALK NOTE: 'Discard changes?' was asked; discarding")
            discard.tap()
            sleep(1)
        }
    }

    /// A vertical drag between two heights (fractions of the screen), at the left third, for scrolling where a plain
    /// swipe would start on a control such as a date wheel.
    private func drag(from y0: CGFloat, to y1: CGFloat) {
        if stalledAt != nil { return }
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: y0))
            .press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.3, dy: y1)))
        usleep(600_000)
    }

    /// Closes an open menu or context menu: a tap on the dimmed background, high up, away from every control.
    private func closeMenu() {
        if stalledAt != nil { return }
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.03)).tap()
        sleep(1)
    }

    /// Closes a sheet (heySheet: medium/large detents) or an alert, if one is up: an alert's OK/Close/Done, else the
    /// sheet's dimmed-background region, else a drag down from the sheet's top edge. Does nothing on a plain screen.
    private func dismissSheet() {
        if stalledAt != nil { return }
        for b in ["OK", "Close", "Done", "Cancel"] {
            let e = app.alerts.buttons[b].firstMatch
            if e.exists && e.isHittable { e.tap(); sleep(1); return }
        }
        let region = app.buttons["PopoverDismissRegion"].firstMatch
        if region.exists && region.isHittable { region.tap(); sleep(1); return }
        if app.sheets.count > 0 || app.otherElements["PopoverDismissRegion"].firstMatch.exists {
            app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.56))
                .press(forDuration: 0.1, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.98)))
            sleep(1)
        }
    }

    private func slugOf(_ title: String) -> String {
        let s = title.lowercased().map { $0.isLetter || $0.isNumber ? $0 : "-" }
        return String(s).split(separator: "-").joined(separator: "-")
    }

    /// Switches tab through the tab bar itself (not any element labelled like the tab), keyboard out of the way first.
    private func openTab(_ name: String) {
        if stalledAt != nil { return }
        hideKeyboard()
        let b = app.tabBars.buttons[name].firstMatch
        guard b.waitForExistence(timeout: 5), b.isHittable else { soft("tab-\(name.lowercased())"); return }
        b.tap()
        sleep(2)
        if !b.isSelected { soft("tab-\(name.lowercased())-not-selected") }
    }

    /// Closes the keyboard: iOS's one-time "slide to type" card first, then Return, then a swipe down.
    private func hideKeyboard() {
        if stalledAt != nil { return }
        guard app.keyboards.count > 0 else { return }
        let tip = app.keyboards.buttons["Continue"].firstMatch
        if tip.exists && tip.isHittable { tip.tap(); usleep(500_000) }
        else {
            let tip2 = app.buttons["Continue"].firstMatch
            if tip2.exists && tip2.isHittable { tip2.tap(); usleep(500_000) }
        }
        for key in ["Search", "search", "Return", "return", "Done", "done"] {
            guard app.keyboards.count > 0 else { return }
            let k = app.keyboards.buttons[key].firstMatch
            if k.exists && k.isHittable { k.tap(); usleep(500_000); break }
        }
        if app.keyboards.count > 0 { dismissKeyboard() }
        if app.keyboards.count > 0 { print("WALK NOTE: the keyboard is still up after trying to hide it") }
    }

    private func messageFieldExists() -> Bool {
        app.textFields["Message"].firstMatch.exists || app.textViews["Message"].firstMatch.exists
    }

    /// A step whose control is not there: screenshot + a log line, and the walk carries on (no test failure).
    private func soft(_ step: String) {
        missing.append(step)
        print("WALK MISSING: \(step)")
        shot("missing-\(step)")
    }

    private func softTap(_ labels: [String], _ step: String, wait: TimeInterval = 6, shotAfter: Bool = true) {
        guard let e = find(labels, wait: wait) else { soft(step); return }
        e.tap()
        sleep(2)
        if shotAfter { shot(step) }
    }

    private func softType(into label: String, _ text: String) -> Bool {
        if stalledAt != nil { return false }
        let candidates = [app.textFields[label].firstMatch, app.textViews[label].firstMatch]
        for _ in 0..<15 {
            for f in candidates {
                switch probe(f, "field '\(label)'") {
                case .found(let e):
                    if focusAndType(e, text, label) { return true }
                    soft("focus-\(label.lowercased())")
                    return false
                case .slow: return false
                case .absent: break
                }
            }
            usleep(400_000)
        }
        soft("field-\(label.lowercased())")
        return false
    }

    /// Any element whose label contains `text` (rows combine their texts into one label: "Meera Peer, @peer_accepts, …").
    ///
    /// 69be4c7: `descendants(matching: .any)` on the open chat ended the whole test with "Failed to get matching
    /// snapshots: Timed out while evaluating UI query". So: the cheap, specific element types only (texts first, which
    /// is what bubbles are), and every query inside `softly`, where a timeout is a soft miss, not a failed test.
    private func element(containing text: String, wait: TimeInterval) -> XCUIElement? {
        let pred = NSPredicate(format: "label CONTAINS %@", text)
        return softly("find '\(text)'", wait: wait) {
            let deadline = Date().addingTimeInterval(wait)
            repeat {
                for q in [app.staticTexts, app.buttons, app.cells, app.otherElements] {
                    switch probe(q.matching(pred).firstMatch, "find '\(text)'") {
                    case .found(let e): return e
                    case .slow: return nil
                    case .absent: break
                    }
                }
                usleep(400_000)
            } while Date() < deadline
            return nil
        }
    }

    /// Runs a UI query so that XCTest's own failures inside it (a snapshot timeout while Hey is busy) are expected and
    /// non-strict: logged, but they do not fail the walk. A query that ran far past its wait is reported as a NOTE.
    private func softly<T>(_ what: String, wait: TimeInterval, _ body: () -> T?) -> T? {
        if stalledAt != nil { return nil }  // Hey stopped answering: no more queries, the walk is ending
        slowNoted = false
        let options = XCTExpectedFailure.Options()
        options.isStrict = false
        let start = Date()
        let result: T? = XCTExpectFailure("A UI query can time out while Hey is busy (69be4c7); a soft miss in this walk",
                                          options: options) { body() }
        let took = Date().timeIntervalSince(start)
        if result == nil && took > wait + 15 && !slowNoted {
            slow(what, took)
        }
        slowNoted = false
        return result
    }

    // MARK: - stall evidence (final run: every query timed out for ~12 min after a message arrived in the open chat)

    private enum Probe { case found(XCUIElement), absent, slow }
    /// The step whose query stalled Hey for the second time in a row; from then on no query runs.
    private var stalledAt: String? = nil
    private var slowStreak = 0
    private var slowNoted = false

    /// One check of one element. A single check that takes more than 10 s means Hey is not answering accessibility
    /// queries (XCTest waits for the app to be idle first): that is recorded and the lookup gives up at once, instead of
    /// running its remaining checks into the same wall (4 types × 2 properties × ~60 s each was the 12 minutes).
    private func probe(_ e: XCUIElement, _ what: String) -> Probe {
        let t0 = Date()
        let hit = e.exists && e.isHittable
        let dt = Date().timeIntervalSince(t0)
        if dt > 10 {
            slow(what, dt)
            return hit ? .found(e) : .slow
        }
        slowStreak = 0  // Hey answered in time (found or not): the streak is broken
        return hit ? .found(e) : .absent
    }

    /// Evidence for a slow lookup: a screenshot of the SCREEN (XCUIScreen does not wait for Hey to be idle) and a NOTE
    /// with the time. The second slow lookup in a row marks the walk as stalled.
    private func slow(_ what: String, _ seconds: TimeInterval) {
        slowNoted = true
        slowStreak += 1
        print("WALK NOTE: \(what) — one UI query took \(Int(seconds)) s (Hey not answering? slow lookup #\(slowStreak) in a row)")
        step += 1
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        let tag = what.lowercased().map { $0.isLetter || $0.isNumber ? $0 : "-" }
        a.name = String(format: "%02d-slow-query-%@", step, String(String(tag).prefix(40)))
        a.lifetime = .keepAlways
        add(a)
        if slowStreak >= 2 && stalledAt == nil {
            stalledAt = what
            print("WALK STALLED at \(what): two UI lookups in a row timed out. Stopping the walk here; see the Hey log and the sample printed after it.")
        }
    }

    /// True once the walk stalled: prints the summary (once) so the walk can return early.
    private func halted() -> Bool {
        guard let at = stalledAt else { return false }
        if !summaryPrinted {
            summaryPrinted = true
            print("WALK SUMMARY: STALLED at \(at)" + (missing.isEmpty ? "" : "; missing before that: " + missing.joined(separator: ", ")))
        }
        return true
    }
    private var summaryPrinted = false

    /// A settings row (label "App lock, After 1 minute"), scrolling down until it is on screen.
    private func scrollTo(prefix: String) -> XCUIElement? {
        let pred = NSPredicate(format: "label == %@ OR label BEGINSWITH %@", prefix, prefix + ",")
        return softly("scroll to '\(prefix)'", wait: 20) {
            for _ in 0..<8 {
                for q in [app.buttons, app.staticTexts, app.cells, app.otherElements] {
                    switch probe(q.matching(pred).firstMatch, "scroll to '\(prefix)'") {
                    case .found(let e): return e
                    case .slow: return nil
                    case .absent: break
                    }
                }
                app.swipeUp()
                usleep(500_000)
            }
            return nil
        }
    }

    /// Clears the People search field and types `text`. False (with a soft miss) if there is no field.
    private func search(_ text: String) -> Bool {
        if stalledAt != nil { return false }
        // By its accessibility label first (SearchField sets it to the placeholder), then the placeholder, then any.
        var field = app.textFields["Search name, @username, company"].firstMatch
        if !field.waitForExistence(timeout: 3) {
            field = app.textFields.matching(NSPredicate(format: "placeholderValue == %@", "Search name, @username, company")).firstMatch
        }
        if !field.waitForExistence(timeout: 2) { field = app.textFields.firstMatch }
        guard field.waitForExistence(timeout: 2) else { soft("people-search-field"); return false }
        // a4d28fb: deleting value.count characters after a tap left "peer_as" behind ("peer_aspeer_accepts" found no
        // one): the tap puts the cursor where it lands, not at the end. The field's own ✕ ("Clear search") empties it.
        let clear = app.buttons["Clear search"].firstMatch
        if clear.exists && clear.isHittable { clear.tap(); usleep(500_000) }
        field.tap()
        if let current = field.value as? String, !current.isEmpty, current != "Search name, @username, company" {
            // Still text (no ✕): put the cursor at the end, then delete everything before it.
            field.coordinate(withNormalizedOffset: CGVector(dx: 0.98, dy: 0.5)).tap()
            field.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: current.count + 4))
        }
        field.typeText(text)
        // 69be4c7 printed "reads '1'" here although the search then found the right person: the field's value was read
        // a moment too early. Read it after the results settle, and say which element was read.
        sleep(1)
        if let now = field.value as? String, now != text {
            print("WALK NOTE: search field (label '\(field.label)') reads '\(now)', expected '\(text)'")
        }
        sleep(3)
        hideKeyboard()
        return true
    }

    /// Taps a row's trailing button ("Connect", "Accept"): by its own label if it is exposed separately, else at the
    /// row's trailing edge, where it is drawn (the row combines its children into one accessibility element).
    private func rowAction(_ name: String, button: String, step: String) {
        if stalledAt != nil { return }
        let own = app.buttons[button].firstMatch
        if own.waitForExistence(timeout: 3) && own.isHittable {
            print("WALK NOTE: \(step): '\(button)' is its own accessibility element")
            own.tap()
        } else if let row = element(containing: name, wait: 3) {
            // Evidence for VoiceOver too: if this branch runs, the button is merged into the row's label.
            print("WALK NOTE: \(step): no separate '\(button)' button; row label is '\(row.label)' — tapping its trailing edge")
            row.coordinate(withNormalizedOffset: CGVector(dx: 0.88, dy: 0.5)).tap()
        } else {
            soft(step)
            return
        }
        sleep(3)
        shot(step)
    }

    /// ⋮ ("More options") on the current tab, then one of its items.
    private func openMenuItem(_ item: String, step: String) -> Bool {
        guard let menu = find(["More options"], wait: 5) else { soft("menu-for-\(step)"); return false }
        menu.tap()
        sleep(1)
        guard let e = find([item], wait: 4) else { soft(step); return false }
        e.tap()
        return true
    }

    /// Back to the tab bar: Back buttons until the Chats tab is on screen (at most four).
    private func backToTabs() {
        if stalledAt != nil { return }
        discardIfAsked()
        dismissKeyboard()
        for _ in 0..<4 {
            if app.tabBars.buttons["Chats"].firstMatch.exists && app.tabBars.buttons["Chats"].firstMatch.isHittable { return }
            let back = app.buttons["Back"].firstMatch
            if back.exists && back.isHittable { back.tap(); sleep(1); discardIfAsked() } else { break }
        }
    }

    // MARK: - helpers

    /// Saves a screenshot of the whole screen as an attachment named "NN-name".
    private func shot(_ name: String) {
        step += 1
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        a.name = String(format: "%02d-%@%@", step, name, suffix)
        a.lifetime = .keepAlways
        add(a)
    }

    /// The first hittable element (button, or any element) whose label is one of `labels`.
    private func find(_ labels: [String], wait: TimeInterval) -> XCUIElement? {
        softly("find \(labels)", wait: wait) {
            let deadline = Date().addingTimeInterval(wait)
            repeat {
                for l in labels {
                    for q in [app.buttons, app.staticTexts, app.otherElements] {
                        switch probe(q[l].firstMatch, "find \(labels)") {
                        case .found(let e): return e
                        case .slow: return nil
                        case .absent: break
                        }
                    }
                }
                usleep(300_000)
            } while Date() < deadline
            return nil
        }
    }

    /// Taps the first of `labels` that appears, then screenshots the next screen as `after`.
    private func tap(_ labels: [String], _ after: String, wait: TimeInterval = 8) {
        var found = find(labels, wait: wait)
        if found == nil && lenient && stalledAt == nil {
            // At the largest text size the control may be under the keyboard or below the fold (42578b5: the date of
            // birth). Keyboard away, then up to three short scrolls from the top of the screen (clear of date wheels).
            hideKeyboard()
            dismissKeyboard()
            found = find(labels, wait: 2)
            var tries = 0
            while found == nil && tries < 3 && stalledAt == nil {
                drag(from: 0.40, to: 0.15)
                found = find(labels, wait: 2)
                tries += 1
            }
        }
        guard let e = found else {
            if lenient { soft(after); return }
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
                if focusAndType(f, text, label) { return }
                let tag = label.lowercased().replacingOccurrences(of: " ", with: "-")
                if lenient { soft("focus-\(tag)"); return }
                shot("missing-focus-\(tag)")
                XCTFail("Field \(label) never took keyboard focus after four taps")
                return
            }
            usleep(400_000)
        }
        if lenient { soft("field-\(label.lowercased().replacingOccurrences(of: " ", with: "-"))"); return }
        shot("missing-field-\(label.lowercased().replacingOccurrences(of: " ", with: "-"))")
        XCTFail("No field \(label)")
    }

    /// Taps a field and types only once it HAS keyboard focus. 306565a (macos-15-intel): the tap on "Full name" landed,
    /// but typeText ran before focus arrived and failed with "Neither element nor any descendant has keyboard focus".
    /// Waits up to 3 s per tap for focus, taps again (up to four taps in all), and never types into nothing.
    private func focusAndType(_ f: XCUIElement, _ text: String, _ label: String) -> Bool {
        for attempt in 0..<4 {
            if attempt == 0 { f.tap() } else {
                print("WALK NOTE: field '\(label)' has no keyboard focus after tap \(attempt); tapping again")
                f.coordinate(withNormalizedOffset: CGVector(dx: 0.2, dy: 0.5)).tap()
            }
            let deadline = Date().addingTimeInterval(3)
            repeat {
                if (f.value(forKey: "hasKeyboardFocus") as? Bool) == true {
                    f.typeText(text)
                    return true
                }
                usleep(200_000)
            } while Date() < deadline
        }
        return false
    }

    /// The Terms line is one control; only the box itself ticks (the words open the pages), so tap its left edge.
    private func tickTerms() {
        let q = app.descendants(matching: .any).matching(NSPredicate(format: "label BEGINSWITH 'I agree to the'"))
        let e = q.firstMatch
        guard e.waitForExistence(timeout: 5) else {
            if lenient { soft("terms"); return }
            shot("missing-terms"); XCTFail("No Terms checkbox"); return
        }
        dismissKeyboard()
        e.coordinate(withNormalizedOffset: CGVector(dx: 0.0, dy: 0.5)).withOffset(CGVector(dx: 14, dy: 0)).tap()
        sleep(1)
        // 306565a, largest text: the line wraps to three lines and the box sits beside the FIRST one, not the middle,
        // so the tap above missed it and Continue stayed disabled. If Continue is still disabled, tap beside line one.
        let next = app.buttons["Continue"].firstMatch
        if next.exists && !next.isEnabled {
            print("WALK NOTE: Continue still disabled after ticking Terms; tapping the box beside the first line")
            e.coordinate(withNormalizedOffset: CGVector(dx: 0.0, dy: 0.0)).withOffset(CGVector(dx: 14, dy: 24)).tap()
            sleep(1)
        }
    }

    private func enterPin(_ pin: String) {
        for d in pin {
            let key = app.buttons[String(d)].firstMatch
            if key.waitForExistence(timeout: 8) { key.tap() } else {
                if lenient { soft("pin-key-\(d)"); return }
                shot("missing-pin-key"); XCTFail("No PIN key \(d)"); return
            }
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
