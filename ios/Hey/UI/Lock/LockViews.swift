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
            onDigit: { d in if pin.count < pinMax { pin.append(d); error = nil } },
            onDelete: { if !pin.isEmpty { pin.removeLast() } },
            primary: choosing ? "Continue" : "Save PIN",
            primaryEnabled: pin.count >= pinMin,
            onPrimary: confirm,
            onBiometric: nil
        )
    }

    private func confirm() {
        if let f = first {
            if pin == f {
                model.setPin(pin)
            } else {
                UINotificationFeedbackGenerator().notificationOccurred(.error)
                error = "The PINs don't match. Start again."
                first = nil
                pin = ""
            }
        } else {
            guard pin.count >= pinMin else { error = "Use at least \(pinMin) digits."; return }
            first = pin
            pin = ""
            error = nil
        }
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
            subtitle: nil,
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
            onFooter: { showForgot = true }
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
            Text("Hey keeps only a scrambled form of your PIN, on this phone, so it can't be shown or sent to you — not by Hey, not by your server.\n\nThe way back is to delete Hey, install it again and sign in with your phone number. Your account, your profile and your connections come back. Your older messages don't: they were sealed to the keys on this phone, and a new install has new keys.")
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
        UINotificationFeedbackGenerator().notificationOccurred(.error)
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

/// Ink full-screen PIN pad shared by "choose a PIN" and "unlock".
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

    var body: some View {
        // Night 2: logo + title + subtitle + dots + four rows of 72 pt keys + button + footer need ~710 pt, and an
        // iPhone SE has 647 — the stack was squeezed past its edges there (and at the larger text sizes). Below
        // 720 pt the logo goes and the keys are 60 pt.
        GeometryReader { geo in
            shell(compact: geo.size.height < 720)
                .frame(width: geo.size.width, height: geo.size.height)
        }
        .background(HeyColors.ink.ignoresSafeArea())
    }

    private func shell(compact: Bool) -> some View {
        let keySize: CGFloat = compact ? 60 : 72
        return VStack(spacing: 0) {
            if compact {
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
                .padding(.top, compact ? 8 : 20)
                .accessibilityAddTraits(.isHeader)
            if let subtitle {
                Text(subtitle)
                    .font(HeyFont.body(14))
                    .foregroundColor(HeyColors.onDarkMuted)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.top, 8)
            }
            dots.padding(.top, compact ? 18 : 28)
            Text(error ?? " ")
                .font(HeyFont.body(13))
                .foregroundColor(HeyColors.alert)
                .padding(.top, 14)
                .accessibilityHidden(error == nil)
            Spacer(minLength: 0)
            keypad(keySize, spacing: compact ? 8 : 12)
            HeyButton(primary, variant: .white, enabled: primaryEnabled, fullWidth: true, action: onPrimary)
                .padding(.top, compact ? 12 : 20)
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
        .padding(.bottom, compact ? 8 : 16)
    }

    /// Six dots: filled white for typed digits, outlined for the rest.
    private var dots: some View {
        HStack(spacing: 16) {
            ForEach(0..<pinMax, id: \.self) { i in
                let on = i < pin.count
                Circle()
                    .fill(on ? Color.white : Color.clear)
                    .overlay(Circle().stroke(error != nil ? HeyColors.alert : (on ? Color.white : HeyColors.onDarkMuted), lineWidth: 1.5))
                    .frame(width: 14, height: 14)
            }
        }
        .accessibilityElement()
        .accessibilityLabel("\(pin.count) of \(pinMax) digits entered")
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
                    IconBtn("faceid", label: "Unlock with \(AppLock.biometryName)", tint: .white, size: size, action: onBiometric)
                } else {
                    Color.clear.frame(width: size, height: size)
                }
                key("0", size: size)
                IconBtn("delete.left", label: "Delete", tint: .white, size: size, action: onDelete)
            }
        }
    }

    private func key(_ d: Character, size: CGFloat) -> some View {
        Button {
            UIImpactFeedbackGenerator(style: .light).impactOccurred()
            onDigit(d)
        } label: {
            Text(String(d))
                .font(HeyFont.mono(26))
                .foregroundColor(.white)
                .lineLimit(1)
                .minimumScaleFactor(0.6) // the keys can't grow (3 × 4 must fit), so the digit shrinks, never clips
                .frame(width: size, height: size)
                .background(Circle().fill(HeyColors.inkSoft))
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityLabel(String(d))
    }
}
