import SwiftUI

private let pinMin = 4
private let pinMax = 6

/// First start after sign-in: choose a 4–6 digit PIN (twice). Then the app starts (keys are registered next).
struct SetPinView: View {
    @EnvironmentObject private var model: AppModel
    @State private var first: String?
    @State private var pin = ""
    @State private var error: String?

    var body: some View {
        let choosing = first == nil
        PinShell(
            title: choosing ? "Choose a PIN" : "Enter it again",
            // 8.1: a PIN that cannot be recovered is chosen in five seconds and regretted for a long time, so the
            // screen that asks for it says so. Only a one-way hash is kept (Core/Security/AppLock.swift), which is
            // also why Hey genuinely cannot get it back for anyone.
            subtitle: choosing ? "\(pinMin) to \(pinMax) digits, to open Hey on this phone. Hey can't recover it, so pick one you won't forget."
                               : "To make sure it's right.",
            pin: pin,
            error: error,
            onDigit: { d in if pin.count < maxLength { pin.append(d); error = nil } },
            onDelete: { if !pin.isEmpty { pin.removeLast() } },
            // Night 3: on the second entry Save PIN waits for exactly as many digits as the first one had.
            primary: choosing ? "Continue" : "Save PIN",
            primaryEnabled: choosing ? pin.count >= pinMin : pin.count == maxLength,
            onPrimary: confirm,
            onBiometric: nil,
            // Night 3: "Start over" — a typo in the first PIN no longer has to be matched to get past this screen.
            footer: choosing ? nil : "Start over",
            onFooter: choosing ? nil : { startOver() },
            // Night 3: the second entry shows as many dots as the first PIN has, so it's clear when it's complete.
            dotCount: maxLength,
            // Night 3: an easy-to-guess PIN (1111, 1234, 2580…) gets a quiet word before it's chosen — a nudge, not a
            // rule: the PIN is the only thing between a picked-up phone and the chats.
            hint: choosing && pin.count >= pinMin && PinStrength.isEasy(pin) ? "Easy to guess. Another PIN would be safer." : nil
        )
    }

    /// The most digits this entry takes: up to 6 while choosing, the first PIN's length while confirming.
    private var maxLength: Int { first?.count ?? pinMax }

    private func confirm() {
        if let f = first {
            if pin == f {
                Haptics.success()
                model.setPin(pin)
            } else {
                // Night 3: a mismatch used to throw the first PIN away too ("Start again"), so one slip on the
                // second entry meant choosing and typing everything twice more. Now only the second entry is redone;
                // "Start over" is there for a first PIN that was itself the mistake.
                Haptics.error()
                error = "That doesn't match. Try again."
                pin = ""
            }
        } else {
            guard pin.count >= pinMin else { error = "Use at least \(pinMin) digits."; return }
            Haptics.tap()
            first = pin
            pin = ""
            error = nil
        }
    }

    private func startOver() {
        first = nil
        pin = ""
        error = nil
    }
}

/**
 * Night 3: PINs that are among the first few anyone tries — every digit the same (1111), a straight run up or down
 * (1234, 9876, 7890), a repeated pair (1212, 121212), and a few well-known patterns (2580: straight down the keypad).
 * Only ever a warning under the dots: the choice stays the person's. Pure.
 */
enum PinStrength {
    private static let common: Set<String> = ["2580", "0852", "1122", "1004", "1010", "112233", "123123", "147258", "159753", "0000"]

    static func isEasy(_ pin: String) -> Bool {
        let d = pin.compactMap { $0.wholeNumberValue }
        guard d.count == pin.count, d.count >= pinMin else { return false }
        if common.contains(pin) { return true }
        if Set(d).count == 1 { return true }
        let steps = zip(d, d.dropFirst()).map { ($1 - $0 + 10) % 10 }
        if Set(steps).count == 1, steps[0] == 1 || steps[0] == 9 { return true }
        if d.count % 2 == 0 {
            let pair = Array(d.prefix(2))
            if stride(from: 0, to: d.count, by: 2).allSatisfy({ Array(d[$0..<$0 + 2]) == pair }) { return true }
        }
        return false
    }
}

/// The lock screen: PIN pad, Face ID / Touch ID offered at once when enabled, a pause after 3 wrong PINs.
struct LockView: View {
    @EnvironmentObject private var model: AppModel
    @State private var pin = ""
    @State private var error: String?
    @State private var cooling = false
    @State private var askedBiometrics = false
    /// 8.1: the "Forgot your PIN?" explanation is up.
    @State private var showForgot = false

    private var canBio: Bool { model.appLock.biometrics && AppLock.biometricsAvailable }

    private var bioAction: (() -> Void)? {
        guard canBio else { return nil }
        let m = model
        return { Task { await m.unlockWithBiometrics() } }
    }

    var body: some View {
        PinShell(
            title: "Enter your PIN",
            // Night 3 (SEC4): why the PIN is needed this time, e.g. "Face ID changed on this phone. Enter your PIN once
            // to use it again." — without it, Face ID silently not working looked like a bug.
            subtitle: model.lockHint,
            pin: pin,
            error: error,
            onDigit: { d in
                guard !cooling, pin.count < pinMax else { return }
                pin.append(d)
                error = nil
                if pin.count == pinMax { tryPin() }
            },
            onDelete: { if !pin.isEmpty { pin.removeLast() } },
            primary: "Unlock",
            primaryEnabled: pin.count >= pinMin && !cooling,
            onPrimary: tryPin,
            onBiometric: bioAction,
            // 8.1: this screen sits above everything and had no exit at all — someone who forgot their PIN was left
            // tapping a keypad with nothing to read and nothing to press. It cannot offer a way IN (the PIN is only
            // ever stored as a hash), so it says plainly what the position is and what getting back in costs.
            footer: "Forgot your PIN?",
            onFooter: { showForgot = true },
            // Night 3: during the wait the keys look as unavailable as they are (they used to look tappable and do nothing).
            keysEnabled: !cooling
        )
        // Night 2: the cool-down is kept with the failure count (AppLock), so it survives closing Hey — pick it up here.
        .onAppear { startCooldown(wrong: false) }
        .task {
            guard canBio, !askedBiometrics else { return }
            askedBiometrics = true
            await model.unlockWithBiometrics()
        }
        .alert("Forgot your PIN?", isPresented: $showForgot) {
            Button("OK", role: .cancel) {}
        } message: {
            Text("Hey keeps only a scrambled form of your PIN, on this phone, so it can't be shown or sent to you, not by Hey and not by your server.\n\nThe way back is to delete Hey, install it again and sign in with your phone number. Your account, your profile and your connections come back. Your older messages don't: they were sealed to the keys on this phone, and a new install has new keys.")
        }
    }

    private func tryPin() {
        guard !cooling else { return }
        // During the cool-down `checkPin` refuses without looking, which would have read as "Wrong PIN".
        if model.appLock.cooldownRemaining() > 0 {
            pin = ""
            startCooldown(wrong: false)
            return
        }
        if model.unlock(pin: pin) { return }
        Haptics.error()
        pin = ""
        if model.appLock.cooldownRemaining() > 0 { startCooldown(wrong: true) } else { error = "Wrong PIN." }
    }

    /// Runs the stored cool-down (if any): the keypad waits, and the line under the dots counts it down.
    private func startCooldown(wrong: Bool) {
        guard !cooling, model.appLock.cooldownRemaining() > 0 else { return }
        cooling = true
        let m = model
        Task { @MainActor in
            await PinCooldown.run({ m.appLock.cooldownRemaining() }) { error = PinCooldown.message($0, wrong: wrong) }
            cooling = false
            error = nil
        }
    }
}

/**
 * Night 2: the PIN cool-down as the screens show it, shared by the lock screen and the sheets that ask for the PIN
 * (Delete account, Wipe now, Change PIN). The schedule itself is `AppLock.cooldown` (ios-core); the screens only show
 * what it returns, so a longer schedule needs no change here — the wording already handles minutes and hours.
 */
enum PinCooldown {
    static func message(_ seconds: TimeInterval, wrong: Bool) -> String {
        (wrong ? "Wrong PIN. " : "Too many wrong PINs. ") + "Wait \(duration(seconds)) and try again."
    }

    /// "45 s", "4 min 10 s", "1 h 5 min" (rounded up to the second; never "0 s").
    static func duration(_ seconds: TimeInterval) -> String {
        let n = max(1, Int(seconds.rounded(.up)))
        if n < 60 { return "\(n) s" }
        if n < 3600 {
            let s = n % 60
            return s == 0 ? "\(n / 60) min" : "\(n / 60) min \(s) s"
        }
        let m = (n % 3600) / 60
        return m == 0 ? "\(n / 3600) h" : "\(n / 3600) h \(m) min"
    }

    /// Calls `tick` with the time left about once a second while `remaining()` is above zero; returns when it ends.
    @MainActor static func run(_ remaining: @escaping () -> TimeInterval, tick: (TimeInterval) -> Void) async {
        while !Task.isCancelled {
            let left = remaining()
            if left <= 0 { return }
            tick(left)
            let step = left - left.rounded(.down) // wake as the shown second changes
            try? await Task.sleep(nanoseconds: UInt64((step > 0.01 ? step : 1) * 1_000_000_000))
        }
    }
}

/// Ink full-screen PIN pad shared by "choose a PIN", "unlock" and Settings ▸ Change PIN.
struct PinShell: View {
    let title: String
    let subtitle: String?
    let pin: String
    let error: String?
    let onDigit: (Character) -> Void
    let onDelete: () -> Void
    let primary: String
    let primaryEnabled: Bool
    let onPrimary: () -> Void
    let onBiometric: (() -> Void)?
    /// 8.1: a quiet line under the primary button ("Forgot your PIN?"). Nothing is drawn without both of these.
    var footer: String? = nil
    var onFooter: (() -> Void)? = nil
    /// Night 3: how many dots (the second entry of a new PIN shows the first one's length).
    var dotCount: Int = pinMax
    /// Night 3: false while a wrong-PIN wait runs — the keys dim and don't respond.
    var keysEnabled: Bool = true
    /// Night 3: a neutral line under the dots when there is no error (a weak-PIN nudge).
    var hint: String? = nil

    /// Night 3: the dots' sideways offset while they shake (a wrong or mismatched PIN).
    @State private var shake: CGFloat = 0
    /// The Delete key is held down (it lights like the digit keys).
    @State private var deletePressed = false
    /// Under Reduce Motion nothing shakes: the red dots, the line under them and the haptic still say it.
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        // Night 2: logo + title + subtitle + dots + four rows of 72 pt keys + button + footer need ~710 pt, and an
        // iPhone SE has 647 — the stack was squeezed past its edges there (and at the larger text sizes). Below
        // 720 pt the logo goes and the keys are 60 pt.
        GeometryReader { geo in
            shell(compact: geo.size.height < 720)
                .frame(width: geo.size.width, height: geo.size.height)
        }
        .background(HeyColors.ink.ignoresSafeArea())
        // Night 3: a wrong PIN is felt (haptic, from the caller), seen (the dots shake and turn red) and heard
        // (VoiceOver reads the line — it was silent before). Once per error, not on every tick of a wait's countdown.
        .onChange(of: error != nil) { hasError in
            guard hasError else { return }
            shakeDots()
            if let error { Announce.say(error) }
        }
    }

    private func shell(compact: Bool) -> some View {
        let tight = compact || typeSize.isAccessibilitySize
        let keySize: CGFloat = tight ? 60 : 72
        return VStack(spacing: 0) {
            // Night 3 (the largest-text walk): at the accessibility sizes the title, the subtitle and the line under
            // the dots can be taller than the room above a keypad that cannot shrink; they scroll there instead of
            // pushing the keypad and the button off the screen.
            if typeSize.isAccessibilitySize {
                ScrollView { top(tight: true) }
                    .frame(maxHeight: .infinity)
            } else {
                top(tight: tight)
                Spacer(minLength: 0)
            }
            keypad(keySize, spacing: tight ? 8 : 12)
                .disabled(!keysEnabled)
                .opacity(keysEnabled ? 1 : 0.4)
                .animation(HeyMotion.medium, value: keysEnabled)
            HeyButton(primary, variant: .white, enabled: primaryEnabled, fullWidth: true, action: onPrimary)
                .padding(.top, tight ? 12 : 20)
            if let footer, let onFooter {
                // Wave 3 (CI walk-40): as an outlined full-width button, "Forgot your PIN?" read as a second action
                // of the same weight as Unlock. It is the quiet line under it that the 8.1 note describes.
                Button(action: onFooter) {
                    Text(footer)
                        .font(HeyFont.body(14, .medium, relativeTo: .subheadline))
                        .foregroundColor(HeyColors.onDarkMuted)
                        .frame(maxWidth: .infinity, minHeight: HeySpace.touch)
                        .contentShape(Rectangle())
                }
                .buttonStyle(PressFadeStyle())
                .padding(.top, 4)
            }
        }
        .padding(.horizontal, 24)
        .padding(.bottom, tight ? 8 : 16)
    }

    /// Logo (tall screens), title, subtitle, dots and the line under them.
    private func top(tight: Bool) -> some View {
        VStack(spacing: 0) {
            if tight {
                Color.clear.frame(height: 12)
            } else {
                HeyLogo(size: 48, light: true).padding(.top, 32)
            }
            Text(title)
                .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                .tracking(-0.3)
                .foregroundColor(.white)
                .multilineTextAlignment(.center)
                .minimumScaleFactor(0.7)
                .padding(.top, tight ? 8 : 20)
                .accessibilityAddTraits(.isHeader)
            if let subtitle {
                Text(subtitle)
                    .font(HeyFont.body(14))
                    .foregroundColor(HeyColors.onDarkMuted)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.top, 8)
            }
            dots
                .offset(x: shake)
                .padding(.top, tight ? 18 : 28)
            // The line under the dots: the error, else the hint, else an empty line that keeps the layout still.
            Text(error ?? hint ?? " ")
                .font(HeyFont.body(14, .medium))
                .foregroundColor(error != nil ? HeyColors.alert : HeyColors.brassBright)
                .multilineTextAlignment(.center)
                // Two lines at most, shrinking a little first, so a longer wait message never pushes the keypad down;
                // at the accessibility sizes this part scrolls, so there it may take what it needs.
                .lineLimit(typeSize.isAccessibilitySize ? nil : 2)
                .minimumScaleFactor(0.8)
                .padding(.top, 14)
                .accessibilityHidden(error == nil && hint == nil)
        }
        .frame(maxWidth: .infinity)
    }

    /// Dots: filled white for typed digits, outlined for the rest; red outlines with an error.
    private var dots: some View {
        HStack(spacing: 18) {
            ForEach(0..<dotCount, id: \.self) { i in
                let on = i < pin.count
                Circle()
                    .fill(on ? Color.white : Color.clear)
                    .overlay(Circle().stroke(error != nil ? HeyColors.alert : (on ? Color.white : HeyColors.onDarkMuted), lineWidth: 1.5))
                    .frame(width: 14, height: 14)
                    .scaleEffect(on ? 1.15 : 1)
            }
        }
        .animation(HeyMotion.small, value: pin.count)
        .accessibilityElement()
        .accessibilityLabel("\(pin.count) of \(dotCount) digits entered")
    }

    /// A short decaying side-to-side shake (like the iPhone's own passcode screen).
    private func shakeDots() {
        guard !reduceMotion else { return }
        Task { @MainActor in
            for x: CGFloat in [14, -11, 8, -5, 2, 0] {
                withAnimation(.easeOut(duration: 0.05)) { shake = x }
                try? await Task.sleep(nanoseconds: 55_000_000)
            }
        }
    }

    /// 3 × 4 keypad of `size` pt circles (72, or 60 on short screens). Bottom row: Face ID (when available) · 0 · delete.
    private func keypad(_ size: CGFloat, spacing: CGFloat) -> some View {
        VStack(spacing: spacing) {
            ForEach(["123", "456", "789"], id: \.self) { row in
                HStack(spacing: 20) {
                    ForEach(Array(row), id: \.self) { d in key(d, size: size) }
                }
            }
            HStack(spacing: 20) {
                if let onBiometric {
                    IconBtn(biometryIcon, label: "Unlock with \(AppLock.biometryName)", tint: .white, size: size, action: onBiometric)
                } else {
                    Color.clear.frame(width: size, height: size)
                }
                key("0", size: size)
                deleteKey(size)
            }
        }
    }

    /**
     * Night 3: Delete. A tap removes one digit; holding it clears them all (as on Android), and VoiceOver offers
     * "Clear all" as an action. Nothing to delete → the key dims. Built from gestures rather than a Button, because a
     * long press on a Button can swallow its taps.
     */
    private func deleteKey(_ size: CGFloat) -> some View {
        let empty = pin.isEmpty
        return Image(systemName: "delete.left")
            .font(.system(size: 20, weight: .regular))
            .foregroundColor(.white)
            .frame(width: size, height: size)
            .background(Circle().fill(deletePressed && !empty ? HeyColors.inkSoft : Color.clear))
            .contentShape(Circle())
            .opacity(empty ? 0.35 : 1)
            .onTapGesture {
                guard !empty else { return }
                Haptics.tap()
                onDelete()
            }
            .onLongPressGesture(minimumDuration: 0.5, perform: clearAll, onPressingChanged: { deletePressed = $0 })
            .accessibilityElement()
            .accessibilityLabel("Delete")
            .accessibilityAddTraits(.isButton)
            .accessibilityAction { if !empty { onDelete() } }
            .accessibilityAction(named: "Clear all") { clearAll() }
    }

    /// Every digit typed so far, gone (one `onDelete` per digit, so every caller gets it without a new parameter).
    private func clearAll() {
        guard !pin.isEmpty else { return }
        Haptics.press()
        for _ in pin { onDelete() }
    }

    /// Face ID's symbol, or Touch ID's on a phone with a home button.
    private var biometryIcon: String { AppLock.biometryName == "Touch ID" ? "touchid" : "faceid" }

    private func key(_ d: Character, size: CGFloat) -> some View {
        Button {
            Haptics.tap()
            onDigit(d)
        } label: {
            Text(String(d))
                .font(HeyFont.mono(26))
                .foregroundColor(.white)
                .lineLimit(1)
                .minimumScaleFactor(0.6) // the keys can't grow (3 × 4 must fit), so the digit shrinks, never clips
                .frame(width: size, height: size)
                .contentShape(Circle())
        }
        // Night 3: the key itself lights up and dips while pressed — a fade alone was hard to see under a thumb.
        .buttonStyle(PinKeyStyle())
        .accessibilityLabel(String(d))
    }
}

/// Night 3: a PIN key pressed: its circle goes from Ink Soft to Navy 700 (both existing tokens) and dips to 94 %.
private struct PinKeyStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        PinKey(configuration: configuration)
    }

    private struct PinKey: View {
        let configuration: ButtonStyleConfiguration
        @Environment(\.accessibilityReduceMotion) private var reduceMotion

        var body: some View {
            configuration.label
                .background(Circle().fill(configuration.isPressed ? HeyColors.navy700 : HeyColors.inkSoft))
                .scaleEffect(configuration.isPressed && !reduceMotion ? 0.94 : 1)
                .animation(HeyMotion.small, value: configuration.isPressed)
        }
    }
}
