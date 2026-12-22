import SwiftUI

/// Sign-in flow by `model.stage`: server address → Log in / Create account (7.3 F) → phone → code → profile → face →
/// ID → result. (App lock comes next, in RootView.) Face and ID are optional ("Verify later").
struct OnboardingView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        ZStack {
            switch model.stage {
            case .server: ServerAddressView()
            case .welcome: WelcomeChoiceView()
            case .phone: PhoneView()
            case .verify: VerifyCodeView()
            case .profile: ProfileBasicsView()
            case .face, .idPhoto, .verifyResult: VerificationFlowView()
            case .app: EmptyView()
            }
        }
        .animation(HeyMotion.medium, value: model.stage)
    }
}

// MARK: - shared pieces

/// Ink welcome band + white sheet with the form and a primary button pinned to the bottom (DESIGN.md "Onboarding").
private struct WelcomeShell<Form: View, Footer: View>: View {
    let compact: Bool
    /// Night 3: a white Back chevron at the top of the Ink band, in the logo's place (nil: the logo).
    var onBack: (() -> Void)? = nil
    /// What Back goes back to, for VoiceOver's hint (the label itself is always "Back").
    var backHint: String? = nil
    let form: Form
    let footer: Footer

    init(compact: Bool, onBack: (() -> Void)? = nil, backHint: String? = nil,
         @ViewBuilder form: () -> Form, @ViewBuilder footer: () -> Footer) {
        self.compact = compact
        self.onBack = onBack
        self.backHint = backHint
        self.form = form()
        self.footer = footer()
    }

    @Environment(\.dynamicTypeSize) private var typeSize
    /// Night 2 (simulator walk, phone step): with the keyboard up the 300 pt header left the form ~110 pt, so the
    /// server row was cut in half under the step's heading. While the keyboard is up the header steps aside.
    @State private var keyboardUp = false

    var body: some View {
        // 8.1 (first simulator screenshots): at the accessibility text sizes the header was capped at 300 pt and every
        // line in it truncated ("Private by desi…"). There, the header takes its compact form and its text wraps.
        let tight = compact || typeSize.isAccessibilitySize
        VStack(spacing: 0) {
            if !keyboardUp {
                header(tight: tight)
            } else if onBack != nil {
                // The way back stays while typing, too: only the band's words step aside.
                backBar.padding(.bottom, 4)
            } else {
                Color.clear.frame(height: 8)
            }
            card
        }
        .background(HeyColors.ink.ignoresSafeArea())
        .animation(HeyMotion.medium, value: keyboardUp)
        .onKeyboardChange { keyboardUp = $0 }
    }

    private func header(tight: Bool) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            if onBack != nil {
                backBar.padding(.leading, -24).padding(.top, -12)
                if !tight { Spacer(minLength: 12) }
            } else if !tight {
                HeyLogo(size: 56, light: true)
                Spacer(minLength: 12)
            }
            Text("Private by design.")
                .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                .tracking(-0.3)
                .foregroundColor(.white)
                .minimumScaleFactor(0.6)
                .fixedSize(horizontal: false, vertical: true)
            if !tight {
                Text("Verified people. Private chats. Nothing you didn't accept.")
                    .font(HeyFont.body(15))
                    .foregroundColor(HeyColors.onDarkMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 24)
        .padding(.top, 20)
        .padding(.bottom, 24)
        .frame(maxHeight: tight ? nil : 300, alignment: .bottomLeading)
    }

    /// Night 3: the phone step's way back to Log in / Create account. It used to be "Back" at the end of the server
    /// row, where it read as "back to the server address".
    private var backBar: some View {
        HStack {
            if let onBack {
                IconBtn("chevron.backward", label: "Back", tint: .white, action: onBack)
                    .accessibilityHint(backHint ?? "")
            }
            Spacer()
        }
        .padding(.horizontal, 12)
    }

    private var card: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) { form }
                    .padding(.horizontal, 24)
                    .padding(.top, keyboardUp ? 20 : 28)
                    .padding(.bottom, 12)
            }
            // The phone pad has no return key: dragging the form down puts the keyboard away.
            .scrollDismissesKeyboard(.interactively)
            VStack(spacing: 12) { footer }
                // The footer (button + helper line) always gets its full height; the form above scrolls instead.
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 24)
                .padding(.top, 4)
                .padding(.bottom, 16)
        }
        .background(
            UnevenTopRoundedRectangle(radius: 28).fill(HeyColors.surface).ignoresSafeArea(edges: .bottom)
        )
    }
}

/// A rectangle with only its top corners rounded (iOS 16 has no UnevenRoundedRectangle).
struct UnevenTopRoundedRectangle: Shape {
    var radius: CGFloat
    func path(in rect: CGRect) -> Path {
        Path(UIBezierPath(roundedRect: rect, byRoundingCorners: [.topLeft, .topRight],
                          cornerRadii: CGSize(width: radius, height: radius)).cgPath)
    }
}

/// Outlined input like Android's OutlinedTextField: label above, 14 pt rounded border.
struct HeyTextField: View {
    let label: String
    @Binding var text: String
    var placeholder: String = ""
    var mono: Bool = false
    var keyboard: UIKeyboardType = .default
    var contentType: UITextContentType? = nil
    var capitalization: TextInputAutocapitalization = .sentences
    var prefix: String? = nil
    var isError: Bool = false
    /// Night 3: what the keyboard's Return key says (Next where it moves on).
    var submitLabel: SubmitLabel = .done
    var onSubmit: (() -> Void)? = nil
    @FocusState private var focused: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(label).font(HeyFont.body(14)).foregroundColor(HeyColors.slate)
            HStack(spacing: 4) {
                if let prefix { Text(prefix).font(HeyFont.mono(16)).foregroundColor(HeyColors.slate) }
                TextField("", text: $text, prompt: Text(placeholder).foregroundColor(HeyColors.slateLight))
                    .font(mono ? HeyFont.mono(15) : HeyFont.body(HeyType.body))
                    .foregroundColor(HeyColors.ink)
                    .keyboardType(keyboard)
                    .textContentType(contentType)
                    .textInputAutocapitalization(capitalization)
                    .autocorrectionDisabled(mono || keyboard != .default)
                    .focused($focused)
                    .submitLabel(submitLabel)
                    .onSubmit { onSubmit?() }
                    .accessibilityLabel(label)
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 8)
            .frame(minHeight: 54) // Dynamic Type: the field grows rather than clipping what was typed
            .background(RoundedRectangle(cornerRadius: 14).fill(HeyColors.surface))
            .overlay(
                // 8.1: the resting border is `control` (3.34:1). A white field on a white sheet outlined at 1.52:1
                // left nothing to show where to tap (WCAG 1.4.11).
                RoundedRectangle(cornerRadius: 14)
                    .stroke(isError ? HeyColors.danger : (focused ? HeyColors.ink : HeyColors.control), lineWidth: focused ? 2 : 1)
            )
        }
    }
}

/**
 * 7.1 "Date of birth" (profile step, profile edit, the ID check's sheet): empty until tapped — the field is required,
 * so a date is never assumed — then a wheel date picker, 1 January 1900 … today, opening 18 years ago. The value is
 * sent as `Dob.format` (Gregorian "yyyy-MM-dd"), whatever calendar the picker shows on this phone.
 */
struct DobField: View {
    @Binding var date: Date?
    var hint: String = "Must match your ID"
    /// Called after the wheel opens, so a scrolling parent can bring it into view.
    var onOpen: (() -> Void)? = nil

    private var problem: Dob.Problem? { date.flatMap { Dob.problem($0) } }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("Date of birth").font(HeyFont.body(14)).foregroundColor(HeyColors.slate)
            Group {
                if date == nil {
                    Button {
                        // Night 2: the keyboard from the field above stayed up and covered the wheel that opened.
                        Keyboard.dismiss()
                        date = Dob.defaultDate()
                        onOpen?()
                    } label: {
                        HStack {
                            Text("Select your date of birth").font(HeyFont.body(HeyType.body)).foregroundColor(HeyColors.slate)
                                .fixedSize(horizontal: false, vertical: true)
                            Spacer()
                            Image(systemName: "calendar").foregroundColor(HeyColors.slate)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .frame(minHeight: 54) // Dynamic Type: grows rather than clipping
                        .contentShape(Rectangle())
                    }
                    .accessibilityLabel("Date of birth, required")
                } else {
                    DatePicker("Date of birth",
                               selection: Binding(get: { date ?? Dob.defaultDate() }, set: { date = $0 }),
                               in: Dob.pickerRange(), displayedComponents: .date)
                        .datePickerStyle(.wheel)
                        .labelsHidden()
                        .frame(maxWidth: .infinity)
                        .frame(height: 150)
                        .clipped()
                }
            }
            .background(RoundedRectangle(cornerRadius: 14).fill(HeyColors.surface))
            .overlay(RoundedRectangle(cornerRadius: 14).stroke(problem != nil ? HeyColors.danger : HeyColors.control, lineWidth: 1))
            if let problem {
                FieldError(text: problem.message)
            } else {
                Text(hint).font(HeyFont.body(HeyType.caption, .medium)).foregroundColor(HeyColors.slate)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

/// Error line under a field (red, announced).
struct FieldError: View {
    let text: String?
    var body: some View {
        if let text, !text.isEmpty {
            Text(text)
                .font(HeyFont.body(HeyType.secondary, .medium))
                .foregroundColor(HeyColors.danger)
                .accessibilityAddTraits(.updatesFrequently)
        }
    }
}

/// Night 3: one short privacy fact with a small icon, where it helps someone trust the step they're on.
struct PrivacyNote: View {
    let icon: String
    let text: String
    var onDark: Bool = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Image(systemName: icon)
                .font(.system(size: 12, weight: .semibold))
                .foregroundColor(onDark ? HeyColors.onDarkMuted : HeyColors.slate)
                .accessibilityHidden(true)
            Text(text)
                .font(HeyFont.body(HeyType.secondary))
                .foregroundColor(onDark ? HeyColors.onDarkMuted : HeyColors.slate)
                .fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine)
    }
}

/// Night 3: AppModel's errors that are not about what was typed — a lost connection, a rate limit.
enum OnboardingErrors {
    static func isNotAboutTheInput(_ error: String) -> Bool {
        // AppModel's own wording (SEC4's constants); a rate limit carries its wait after the fixed words.
        error == AppModel.offlineText || error.hasPrefix(AppModel.rateLimitedText)
    }
}

/// Small grey sentence under a button.
private struct Footnote: View {
    let text: String
    var body: some View {
        Text(text).font(HeyFont.body(13)).foregroundColor(HeyColors.slate).multilineTextAlignment(.center)
    }
}

/// The step counter (`SignUpStep`, App/AppTypes.swift): quiet, mono, above the step's heading. Nothing is drawn for a
/// stage that has no number.
struct StepLabel: View {
    let stage: Stage
    /// Ink surfaces use the muted-on-dark grey.
    var onDark: Bool = false
    /// Night 3: false when logging in — "Step 1 of 3" promised a profile step that a log-in never reaches.
    var counted: Bool = true

    var body: some View {
        if counted, let text = SignUpStep.label(for: stage), let n = SignUpStep.number(of: stage) {
            VStack(alignment: .leading, spacing: 6) {
                // Night 3 (as on Android): "Step 2 of 3" in sentence case — capitals in a mono face were the
                // hardest line on the screen to read, and the two apps wrote it differently.
                Text(text)
                    .font(HeyFont.body(HeyType.caption, .semibold, relativeTo: .caption))
                    .tracking(0.4)
                    .foregroundColor(onDark ? HeyColors.onDarkMuted : HeyColors.slate)
                StepBar(at: n, of: SignUpStep.total, onDark: onDark)
            }
        }
    }
}

/// Night 3: `of` short rounded segments, the first `at` filled (Cobalt on white, white on Ink) — how far along reads
/// at a glance, not only by reading. Decoration for VoiceOver: the words above it say the same.
struct StepBar: View {
    let at: Int
    let of: Int
    var onDark: Bool = false

    var body: some View {
        HStack(spacing: 4) {
            ForEach(0..<max(of, 0), id: \.self) { i in
                let done = i < at
                RoundedRectangle(cornerRadius: 2)
                    .fill(onDark ? (done ? Color.white : HeyColors.navy700) : (done ? HeyColors.cobalt : HeyColors.line))
                    .frame(width: 24, height: 4)
            }
        }
        .accessibilityHidden(true)
    }
}

// MARK: - 1. server address

/**
 * The server address is entered (or pasted) once and kept for good; every later start uses it. A pasted
 * "https://…trycloudflare.com/docs" is cleaned to the bare address. Settings → Server can change it later.
 */
struct ServerAddressView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        WelcomeShell(compact: false) {
            Text("Server address")
                .font(HeyFont.body(HeyType.headline, .semibold))
                .foregroundColor(HeyColors.ink)
                .accessibilityAddTraits(.isHeader)
            HeyTextField(label: "Server address", text: $model.server, placeholder: "https://….trycloudflare.com",
                         mono: true, keyboard: .URL, contentType: .URL, capitalization: .never,
                         isError: model.error != nil, onSubmit: { model.submitServer() })
            HStack(spacing: 12) {
                PasteButton(payloadType: String.self) { strings in
                    guard let s = strings.first else { return }
                    Task { @MainActor in
                        model.server = Api.cleanAddress(s)
                        model.error = nil
                    }
                }
                .labelStyle(.titleAndIcon)
                .tint(HeyColors.ink)
                Spacer()
            }
            FieldError(text: model.error)
        } footer: {
            HeyButton("Continue", fullWidth: true, loading: model.busy) { model.submitServer() }
            Footnote(text: "It's shown on the laptop running the Hey server and starts with https://")
        }
        .toastHost(model.toast)
    }
}

// MARK: - 1b. Log in / Create account (7.3 F)

/**
 * The first screen after the server address: two big buttons. The choice travels with the number
 * (`POST /api/auth/start` `intent`), so the server can say "no account on this number — create one instead" or "this
 * number already has one — log in instead" for the button that was actually pressed, and only for that one (SEC-011).
 */
struct WelcomeChoiceView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        WelcomeShell(compact: false) {
            Text("Welcome to Hey")
                .font(HeyFont.body(HeyType.headline, .semibold))
                .foregroundColor(HeyColors.ink)
                .accessibilityAddTraits(.isHeader)
            ServerRow(server: model.server) { model.editServer() }
            // Night 3: this repeated the band above it in other words. One plain fact that builds trust instead.
            PrivacyNote(icon: "lock.fill", text: "Your chats are end-to-end encrypted.")
        } footer: {
            HeyButton(AuthIntent.login.title, icon: AuthIntent.login.icon, fullWidth: true) { model.chooseIntent(.login) }
            HeyButton(AuthIntent.signup.title, variant: .outline, icon: AuthIntent.signup.icon, fullWidth: true) {
                model.chooseIntent(.signup)
            }
            // Wave 3: the face and ID checks are optional ("Verify later"); the line made them sound required.
            Footnote(text: "Creating an account takes a phone number, your name and date of birth. The face and ID checks are optional.")
        }
        .toastHost(model.toast)
        .onAppear { model.loadCountriesAndGeo() }
    }
}

/// "Server · host" with an action on the right (the collapsed server address), shared by the welcome and phone steps.
struct ServerRow: View {
    let server: String
    var action: String = "Change"
    var hint: String = "Change server"
    let onTap: () -> Void

    var body: some View {
        let host = server.replacingOccurrences(of: "https://", with: "").replacingOccurrences(of: "http://", with: "")
        Button(action: onTap) {
            HStack(spacing: 8) {
                Image(systemName: "server.rack").font(.system(size: 14)).foregroundColor(HeyColors.slate)
                Text("Server · \(host)").font(HeyFont.mono(13)).foregroundColor(HeyColors.slate).lineLimit(1)
                    .minimumScaleFactor(0.8)
                Spacer()
                Text(action).font(HeyFont.body(14, .semibold)).foregroundColor(HeyColors.cobalt).lineLimit(1)
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 6)
            .frame(minHeight: 44) // Dynamic Type: grows rather than clipping the address
            .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.ground))
        }
        .buttonStyle(PressFadeStyle())
        .accessibilityLabel("Server \(host). \(hint)")
    }
}

// MARK: - 2. phone number

/// Phone number step. 7.3 F: the title says which of the two buttons brought us here, and one of the server's two
/// new refusals offers the other one.
struct PhoneView: View {
    @EnvironmentObject private var model: AppModel
    @State private var showCountryPicker = false

    var body: some View {
        // "Back" is the label the CI walks look for (brief rule 6), as on every other Back chevron.
        WelcomeShell(compact: false, onBack: model.authIntent == nil ? nil : { model.backToWelcome() },
                     backHint: "Back to Log in or Create account") {
            VStack(alignment: .leading, spacing: 4) {
                StepLabel(stage: .phone, counted: model.authIntent != .login)
                Text(title)
                    .font(HeyFont.body(HeyType.headline, .semibold))
                    .foregroundColor(HeyColors.ink)
                    .accessibilityAddTraits(.isHeader)
            }
            ServerRow(server: model.server) { model.editServer() }
            HStack(alignment: .bottom, spacing: 10) {
                Button { showCountryPicker = true } label: {
                    HStack(spacing: 4) {
                        if let entry = selectedCountry { Text(entry.flag).font(.system(size: 18)) }
                        Text(model.countryCode).font(HeyFont.mono(16)).foregroundColor(HeyColors.ink)
                        Image(systemName: "chevron.down").font(.system(size: 13)).foregroundColor(HeyColors.slate)
                    }
                    .padding(.leading, 14)
                    .padding(.trailing, 8)
                    .frame(minHeight: 54) // Dynamic Type: grows with the dial code beside the phone field
                    .overlay(RoundedRectangle(cornerRadius: 14).stroke(HeyColors.control, lineWidth: 1))
                }
                .accessibilityLabel("Country code \(model.countryCode)")
                HeyTextField(label: "Phone number", text: Binding(
                    get: { model.phone },
                    set: { v in model.phone = String(v.filter { $0.isNumber }.prefix(15)); model.error = nil }
                ), placeholder: "98765 43210", keyboard: .phonePad, contentType: .telephoneNumber,
                             // Night 3: outlined red only when the NUMBER is the problem — not for a lost connection
                             // or a rate limit, which used to paint a correct number red.
                             isError: fieldError.map { !OnboardingErrors.isNotAboutTheInput($0) } ?? false,
                             onSubmit: { model.startSignIn() })
            }
            FieldError(text: fieldError)
            // 7.3 F: the server refused this number for the button that was pressed — offer the other one.
            if let offer = model.authOffer {
                HeyButton(offer.title, variant: .outline, icon: offer.icon, fullWidth: true) { model.switchIntent(offer) }
            }
        } footer: {
            // 8.0 A: the checkbox comes BEFORE Continue, and Continue stays disabled until it is ticked.
            TermsCheckbox(server: model.server, accepted: model.terms.accepted) { model.toggleTerms() }
            // The "tick the box" message belongs under the box, not under the phone field, which is not at fault.
            if model.error == AppModel.termsNotTicked { FieldError(text: model.error) }
            // Night 3 (both apps): the label stays and a spinner shows — a label that changed read as a new button.
            HeyButton("Continue",
                      enabled: !model.terms.blocksContinue,
                      fullWidth: true, loading: model.busy) { model.startSignIn() }
            Footnote(text: "Your number is never shown to anyone.")
        }
        .toastHost(model.toast)
        .onAppear {
            model.loadCountriesAndGeo()
            model.loadLegalVersions()
        }
        .sheet(isPresented: $showCountryPicker) {
            CountryPickerSheet(countries: model.countries, selected: model.countryCode) { entry in
                model.countryCode = entry.dialCode
                model.error = nil
                showCountryPicker = false
            }
        }
    }

    private var selectedCountry: CountryEntry? {
        model.countries.first { $0.dialCode == model.countryCode }
    }

    /// Everything except 8.0 A's "tick the box" message, which has its own line under the checkbox.
    private var fieldError: String? { model.error == AppModel.termsNotTicked ? nil : model.error }

    /// 7.3 F: whether this is a log in or a new account.
    private var title: String {
        switch model.authIntent {
        case .login: return "Log in to Hey"
        case .signup: return "Create your Hey account"
        case nil: return "Your phone number"
        }
    }
}

/// Searchable country picker presented as a sheet. Matches the existing onboarding style.
private struct CountryPickerSheet: View {
    let countries: [CountryEntry]
    let selected: String
    let onSelect: (CountryEntry) -> Void
    @State private var search = ""
    @Environment(\.dismiss) private var dismiss

    private var filtered: [CountryEntry] {
        guard !search.isEmpty else { return countries }
        let q = search.lowercased()
        return countries.filter {
            $0.name.lowercased().contains(q)
            || $0.code.lowercased().contains(q)
            || $0.dialCode.contains(q)
        }
    }

    var body: some View {
        NavigationView {
            List(filtered) { entry in
                Button { onSelect(entry) } label: {
                    HStack(spacing: 12) {
                        Text(entry.flag).font(.system(size: 22)).accessibilityHidden(true) // "flag: India, India"
                        VStack(alignment: .leading, spacing: 2) {
                            Text(entry.name).font(HeyFont.body(15)).foregroundColor(HeyColors.ink)
                            Text(entry.dialCode).font(HeyFont.mono(14)).foregroundColor(HeyColors.slate)
                        }
                        Spacer()
                        if entry.dialCode == selected {
                            Image(systemName: "checkmark").foregroundColor(HeyColors.cobalt).accessibilityHidden(true)
                        }
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(entry.dialCode == selected ? .isSelected : [])
            }
            .listStyle(.plain)
            .searchable(text: $search, placement: .navigationBarDrawer(displayMode: .always), prompt: "Search by name or code")
            .navigationTitle("Country")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
            }
        }
    }
}

// MARK: - 3. code

/// The 6-digit code. Demo servers return the code: shown as "Test code" with "Fill in".
struct VerifyCodeView: View {
    @EnvironmentObject private var model: AppModel
    @State private var code = ""
    /// The code last sent to the server, so the same one is never sent twice.
    @State private var sent: String?
    @State private var seconds = 30
    /// Night 3: "New code sent" shows under the boxes after Resend (it used to change nothing visible but the timer).
    @State private var resent = false
    /// Night 3: the boxes' sideways offset while they shake (a wrong code).
    @State private var shake: CGFloat = 0
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @FocusState private var focused: Bool
    private let length = 6
    private let ticker = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Button { model.backToPhone() } label: {
                    HStack(spacing: 6) {
                        Image(systemName: "chevron.backward")
                        Text("Back").font(HeyFont.body(15, .medium))
                    }
                    .foregroundColor(HeyColors.ink)
                    .frame(minHeight: 44)
                }
                .accessibilityLabel("Back to phone number")
                Spacer()
            }
            .padding(.horizontal, 16)

            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    StepLabel(stage: .verify, counted: model.authIntent != .login).padding(.top, 8)
                    Text("Enter the code")
                        .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                        .foregroundColor(HeyColors.ink)
                        .padding(.top, 4)
                        .accessibilityAddTraits(.isHeader)
                    HStack(spacing: 6) {
                        Text("Sent to \(shownPhone)").font(HeyFont.body(15)).foregroundColor(HeyColors.slate).lineLimit(1)
                        Button("Edit") { model.backToPhone() }
                            .font(HeyFont.body(15, .semibold))
                            .foregroundColor(HeyColors.cobalt)
                            .frame(minHeight: 44)
                    }
                    codeBoxes.offset(x: shake).padding(.top, 20)
                    FieldError(text: model.error).padding(.top, 12)
                    if resent && model.error == nil {
                        PrivacyNote(icon: "checkmark", text: "New code sent. It can take a minute to arrive.")
                            .padding(.top, 8)
                    }
                    if seconds > 0 {
                        Text("Resend code in 0:\(String(format: "%02d", seconds))")
                            .font(HeyFont.body(15)).foregroundColor(HeyColors.slate)
                            .monospacedDigit()
                            .frame(minHeight: 48)
                            .padding(.top, 8)
                    } else {
                        Button("Resend code") { resend() }
                            .font(HeyFont.body(15, .semibold))
                            .foregroundColor(HeyColors.cobalt)
                            .frame(minHeight: 48)
                            .padding(.top, 8)
                            .disabled(model.busy)
                    }
                    if let demo = model.demoCode {
                        HStack(spacing: 10) {
                            Text("Test code").font(HeyFont.body(13)).foregroundColor(HeyColors.slate)
                            Text(demo).font(HeyFont.mono(15)).tracking(2).foregroundColor(HeyColors.ink)
                            Spacer()
                            Button("Fill in") { code = demo; submit(demo) }
                                .font(HeyFont.body(15, .semibold))
                                .foregroundColor(HeyColors.cobalt)
                                .frame(minHeight: 44)
                                .disabled(model.busy)
                        }
                        .padding(.leading, 14)
                        .padding(.trailing, 6)
                        .frame(minHeight: 52)
                        .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.ground))
                        .padding(.top, 12)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 24)
            }

            VStack(spacing: 8) {
                HeyButton("Verify", enabled: code.count == length || model.busy, fullWidth: true, loading: model.busy) { submit(code) }
                if let demo = model.demoCode {
                    HeyButton("Skip for now", variant: .ghost, enabled: !model.busy, fullWidth: true) { code = demo; submit(demo) }
                }
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 16)
        }
        .background(HeyColors.surface.ignoresSafeArea())
        .inkStatusBar()
        .toastHost(model.toast)
        .onAppear {
            model.error = nil
            // Night 3 (CI walk on 74ca634): only while this is still the current step. A late focus here, or the one
            // after an error below, could pull the keyboard back to this hidden field from under the profile step.
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { if isCurrentStep && !model.busy { focused = true } }
        }
        .onReceive(ticker) { _ in if seconds > 0 { seconds -= 1 } }
        // Leaving the step (the code was right, or Back / Edit): the hidden field gives up the keyboard at once, so it
        // doesn't hold it while this screen fades out and the next screen's first field is tapped.
        .onChange(of: model.stage) { s in if s != .verify { focused = false } }
        .onChange(of: model.error) { e in
            guard let e, isCurrentStep else { return }
            sent = nil
            // Night 3: only a WRONG code is wiped (and shaken). A dropped connection or a rate limit used to wipe a
            // right code too, so it had to be typed again; now Verify simply sends it again.
            resent = false
            if VerifyCodeView.isWrongCode(e) {
                code = ""
                Haptics.error()
                shakeBoxes()
            }
            focused = true
        }
    }

    /// This screen is the step on show (it lingers for a moment while it fades out after the step has changed).
    private var isCurrentStep: Bool { model.stage == .verify }

    /// The server's "wrong code" answer (`AppModel.wrongCodeText`).
    static func isWrongCode(_ error: String) -> Bool { error == AppModel.wrongCodeText }

    private func resend() {
        seconds = 30
        code = ""
        sent = nil
        resent = true
        model.startSignIn()
        focused = true
    }

    private func shakeBoxes() {
        guard !reduceMotion else { return } // the red boxes, the message and the haptic still say it
        Task { @MainActor in
            for x: CGFloat in [14, -11, 8, -5, 2, 0] {
                withAnimation(.easeOut(duration: 0.05)) { shake = x }
                try? await Task.sleep(nanoseconds: 55_000_000)
            }
        }
    }

    private var shownPhone: String {
        let p = model.phone.filter(\.isNumber)
        let grouped = p.count > 5 ? String(p.prefix(5)) + " " + String(p.dropFirst(5)) : p
        return "\(model.countryCode) \(grouped)"
    }

    private func submit(_ value: String) {
        // Once per code: the hidden one-time-code field can hand the same six digits back after "Fill in" or an
        // SMS autofill, and a second send of a code already used came back as "Wrong code" on the profile step.
        guard !model.busy, value.count >= length, value != sent else { return }
        sent = value
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        model.verify(code: value)
    }

    /// Six 52 pt boxes on Ground over a hidden one-time-code field; the next box to fill gets a 2 pt Ink border.
    private var codeBoxes: some View {
        ZStack {
            TextField("", text: Binding(
                get: { code },
                set: { v in
                    let d = String(v.filter(\.isNumber).prefix(length))
                    code = d
                    model.error = nil
                    if d.count == length { submit(d) }
                }
            ))
            .keyboardType(.numberPad)
            .textContentType(.oneTimeCode)
            .focused($focused)
            .foregroundColor(.clear)
            .tint(.clear)
            .accessibilityLabel("Six-digit code")
            .accessibilityValue(code.isEmpty ? "Empty" : code.map(String.init).joined(separator: " "))
            .frame(minHeight: 52)

            HStack(spacing: 8) {
                ForEach(0..<length, id: \.self) { i in
                    let chars = Array(code)
                    let ch = i < chars.count ? String(chars[i]) : ""
                    let active = i == chars.count && !model.busy
                    Text(ch)
                        .font(HeyFont.mono(22))
                        .foregroundColor(HeyColors.ink)
                        .lineLimit(1)
                        .minimumScaleFactor(0.6) // six boxes can't widen, so the digit shrinks instead of clipping
                        .frame(maxWidth: .infinity)
                        .frame(minHeight: 52)
                        .background(RoundedRectangle(cornerRadius: 12).fill(HeyColors.ground))
                        .overlay(
                            RoundedRectangle(cornerRadius: 12)
                                .stroke(model.error != nil ? HeyColors.danger : (active ? HeyColors.ink : Color.clear), lineWidth: 2)
                        )
                }
            }
            .allowsHitTesting(false)
            .accessibilityHidden(true)
        }
        .contentShape(Rectangle())
        .onTapGesture { focused = true }
    }
}

// MARK: - 5/6/7. face check, ID check, result (6.0)

/**
 * The verification steps after the profile (prod/VERIFY-CONTRACT.md): the face check (consent sheet first, then the
 * server's live challenge), the ID check (type, card-framed capture, server check), and the result. Both checks run
 * on the server; the app never marks anything verified itself. Both steps are optional ("Verify later", App Store
 * 5.1.1): unverified accounts simply have no badge, and Settings → Verification offers the checks again.
 */
struct VerificationFlowView: View {
    @EnvironmentObject private var model: AppModel
    /// 8.1: the ID explainer has been read (see `idStep`). Per visit to the step, on purpose — someone who comes back
    /// to this screen after a failure is about to be asked for a photo of their passport again.
    @State private var idIntroSeen = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                if model.stage != .verifyResult {
                    IconBtn("chevron.backward", label: "Back", tint: .white) { model.verificationBack() }
                }
                Spacer()
                VStack(alignment: .trailing, spacing: 6) {
                    Text(stepLabel)
                        .font(HeyFont.body(HeyType.caption, .semibold, relativeTo: .caption))
                        .tracking(0.4)
                        .foregroundColor(HeyColors.onDarkMuted)
                    // Night 3: the same segmented bar as the required steps, on Ink.
                    if let n = optionalStep { StepBar(at: n, of: 2, onDark: true) }
                }
            }
            .padding(.horizontal, 4)
            .padding(.trailing, 16)
            .frame(minHeight: HeySpace.barHeight)

            switch model.stage {
            case .face: faceStep
            case .idPhoto: idStep
            default: resultStep
            }
        }
        .background(HeyColors.ink.ignoresSafeArea())
        .toastHost(model.toast)
        .onAppear { model.refreshVerifyStatus() }
    }

    /// 1 on the face step, 2 on the ID step, nil on the result.
    private var optionalStep: Int? {
        switch model.stage {
        case .face: return 1
        case .idPhoto: return 2
        default: return nil
        }
    }

    private var stepLabel: String {
        switch model.stage {
        case .face: return "Step 1 of 2 · Optional"
        case .idPhoto: return "Step 2 of 2 · Optional"
        default: return ""
        }
    }

    private var faceStep: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Face check")
                .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                .foregroundColor(.white)
                .fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.isHeader)
            Text("Shows people you're a real person. A few photos go to your Hey server for the check and are deleted right after.")
                .font(HeyFont.body(15))
                .foregroundColor(HeyColors.onDarkMuted)
                .fixedSize(horizontal: false, vertical: true)
            FaceCheckView(mode: .enroll, onDark: true, consented: model.verifyStatus?.consented ?? false,
                          onPassed: { model.faceStepPassed() }, onLater: { model.skipFace() })
        }
        .padding(.horizontal, 24)
        .padding(.bottom, 16)
    }

    /**
     * 8.1: the ID step used to open straight onto `IdCheckView`'s "Which ID do you have?" — the single biggest ask in
     * the app, with no sentence saying why it is being made, who ever sees the photo, or that it can be left; and
     * choosing a document type is also what makes iOS ask for the camera, a dialog that is shown once and is painful
     * to undo. So one screen comes first. It is a separate screen rather than a header above the camera on purpose:
     * `IdCheckView` draws a live preview in a `GeometryReader` and needs the height.
     *
     * `IdCheckView` already says what happens to the photos ("Your full ID number is never stored. The photos are deleted
     * after the check."), so this says the three things it does not: what the seal buys, who sees it, the way out.
     */
    @ViewBuilder private var idStep: some View {
        if idIntroSeen {
            IdCheckView(onResult: { model.idChecked($0) }, onLater: { model.skipId() })
                .padding(.horizontal, 24)
                .padding(.bottom, 16)
        } else {
            VStack(alignment: .leading, spacing: 0) {
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        Text("Photo of your ID")
                            .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                            .foregroundColor(.white)
                            .fixedSize(horizontal: false, vertical: true)
                            .accessibilityAddTraits(.isHeader)
                        idPoint("checkmark.seal",
                                "This is what the seal means: a document showed this name is yours. Nobody else can get a seal with your document.")
                        idPoint("eye.slash",
                                "Other people never see it — only the seal beside your name. If the automatic check is unsure, a person at Hey looks at the photos, which are kept encrypted for at most 7 days.")
                        idPoint("camera",
                                "Next, Hey asks for the camera. You photograph the front of the document, and the back if it has one. You can pick a photo from your library instead.")
                        idPoint("clock.arrow.circlepath",
                                "You can do this later. Hey works without it; you simply won't have the seal until you do. It waits for you in Settings ▸ Verification.")
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.bottom, 16)
                }
                VStack(spacing: 10) {
                    HeyButton("Photograph my ID", variant: .white, fullWidth: true) {
                        Haptics.tap()
                        idIntroSeen = true
                    }
                    HeyButton("Verify later", variant: .ghostLight, fullWidth: true) { model.skipId() }
                }
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 16)
        }
    }

    /// One line of the ID step's three, with its SF Symbol.
    private func idPoint(_ icon: String, _ text: String) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: icon)
                .font(.system(size: 14))
                .foregroundColor(HeyColors.brassBright)
                .frame(width: 18)
                .accessibilityHidden(true)
            Text(text)
                .font(HeyFont.body(14))
                .foregroundColor(HeyColors.onDarkMuted)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .accessibilityElement(children: .combine)
    }

    private var resultStep: some View {
        VStack(spacing: 16) {
            Spacer()
            if let r = model.lastIdResult {
                IdResultView(result: r, onDark: true)
            } else {
                IdResultView(result: IdResult(status: model.me?.idVerified == true ? "verified" : "review"), onDark: true)
            }
            Spacer()
            HeyButton("Continue", variant: .white, fullWidth: true) { model.finishVerification() }
        }
        .padding(.horizontal, 24)
        .padding(.bottom, 16)
    }
}

// MARK: - 4. profile basics

/// Name + username (availability checked as you type) + date of birth (7.1, required) + optional headline.
struct ProfileBasicsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var name = ""
    @State private var username = ""
    @State private var headline = ""
    @State private var dob: Date?
    @State private var check: (available: Bool, reason: String?)?
    /// Night 3: the availability question is out (the hint says "Checking…" instead of the rules line).
    @State private var checking = false
    @State private var seeded = false

    private var canContinue: Bool {
        !model.busy && !name.trimmingCharacters(in: .whitespaces).isEmpty && username.count >= 3 && check?.available != false
            && Dob.isValid(dob)
    }

    /// Night 2 (simulator walk): with the keyboard up, Continue and its footnote sat over the date of birth.
    @State private var keyboardUp = false

    var body: some View {
        VStack(spacing: 0) {
            ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    VStack(alignment: .leading, spacing: 4) {
                        StepLabel(stage: .profile)
                        Text("Set up your profile")
                            .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                            .foregroundColor(HeyColors.ink)
                            .accessibilityAddTraits(.isHeader)
                    }
                    .padding(.bottom, 8)
                    VStack(alignment: .leading, spacing: 6) {
                        HeyTextField(label: "Full name", text: Binding(get: { name }, set: { name = String($0.prefix(80)); model.error = nil }),
                                     contentType: .name, capitalization: .words)
                        hint("As it's written on your ID — the optional ID check compares them", HeyColors.slate)
                    }
                    VStack(alignment: .leading, spacing: 6) {
                        HeyTextField(label: "Username", text: Binding(
                            get: { username },
                            set: { v in
                                username = cleanUsername(v)
                                model.error = nil
                            }
                        ), mono: true, keyboard: .asciiCapable, contentType: .username, capitalization: .never,
                                     prefix: "@", isError: check?.available == false, submitLabel: dob == nil ? .next : .done,
                                     onSubmit: {
                                         // Night 3 (as on Android): Return goes on to the date of birth — the keyboard
                                         // closes and the wheel opens — instead of leaving you to find the next field.
                                         Keyboard.dismiss()
                                         guard dob == nil else { return }
                                         dob = Dob.defaultDate()
                                         DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                                             withAnimation(HeyMotion.medium) { proxy.scrollTo("dob", anchor: .bottom) }
                                         }
                                     })
                        usernameHint
                    }
                    // Night 3: says who sees it before saying what it's for — a date of birth is a lot to ask for.
                    DobField(date: Binding(get: { dob }, set: { dob = $0; model.error = nil }),
                             hint: "Only you can see this. If you verify, it must match your ID.", onOpen: {
                        // After the keyboard has gone and the wheel has its height.
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                            withAnimation(HeyMotion.medium) { proxy.scrollTo("dob", anchor: .bottom) }
                        }
                    })
                    .id("dob")
                    HeyTextField(label: "Headline (optional)", text: Binding(get: { headline }, set: { headline = String($0.prefix(120)) }),
                                 placeholder: "e.g. CEO at Peacehaven", onSubmit: submit)
                    FieldError(text: model.error)
                }
                .padding(.horizontal, 24)
                .padding(.top, keyboardUp ? 16 : 40)
                .padding(.bottom, 16)
            }
            .scrollDismissesKeyboard(.interactively)
            }
            VStack(spacing: 12) {
                HeyButton("Continue", enabled: canContinue || model.busy, fullWidth: true, loading: model.busy, action: submit)
                if !keyboardUp {
                    // Night 3: a greyed-out Continue said nothing about why. Once something has been filled in, the
                    // line under it names what is still missing; before that (and when nothing is) the usual note.
                    Text(stillNeeded.map { "Still needed: \($0)" } ?? "You can add a photo, bio and work details later.")
                        .font(HeyFont.body(13)).foregroundColor(HeyColors.slate)
                        .multilineTextAlignment(.center)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.horizontal, 24)
            .padding(.top, 8)
            .padding(.bottom, 16)
        }
        .onKeyboardChange { up in withAnimation(HeyMotion.medium) { keyboardUp = up } }
        .background(HeyColors.surface.ignoresSafeArea())
        .inkStatusBar()
        .toastHost(model.toast)
        .onAppear {
            guard !seeded else { return }
            seeded = true
            name = model.me?.name ?? ""
            username = model.me?.username ?? ""
            headline = model.me?.headline ?? ""
            dob = Dob.parse(model.me?.dob)
            model.error = nil
        }
        .task(id: username) {
            check = nil
            let u = username.trimmingCharacters(in: .whitespaces).lowercased()
            guard u.count >= 3 else { checking = false; return }
            checking = true
            try? await Task.sleep(nanoseconds: 400_000_000)
            if Task.isCancelled { return }
            let r = await model.checkUsername(u)
            if !Task.isCancelled { check = r; checking = false }
        }
    }

    /// Night 3: what still keeps Continue greyed out, in words ("date of birth", "name and username") — nil before
    /// anything has been filled in, and when nothing is missing.
    private var stillNeeded: String? {
        let touched = !name.isEmpty || !username.isEmpty || dob != nil
        guard touched, !model.busy else { return nil }
        var missing: [String] = []
        if name.trimmingCharacters(in: .whitespaces).isEmpty { missing.append("full name") }
        if username.count < 3 { missing.append("username") }
        if !Dob.isValid(dob) { missing.append("date of birth") }
        return ProfileBasicsView.list(missing)
    }

    /// "a", "a and b", "a, b and c"; nil for none.
    static func list(_ items: [String]) -> String? {
        switch items.count {
        case 0: return nil
        case 1: return items[0]
        default: return items.dropLast().joined(separator: ", ") + " and " + items[items.count - 1]
        }
    }

    @ViewBuilder private var usernameHint: some View {
        if (1...2).contains(username.count) {
            hint("At least 3 characters", HeyColors.slate)
        } else if checking && check == nil {
            hint("Checking @\(username)…", HeyColors.slate)
        } else if let c = check {
            if c.available { hint("@\(username) is available", HeyColors.success) }
            else { hint(c.reason ?? "Not available", HeyColors.danger) }
        } else {
            hint("Letters, numbers, dots and underscores", HeyColors.slate)
        }
    }

    private func hint(_ text: String, _ color: Color) -> some View {
        Text(text).font(HeyFont.body(HeyType.caption, .medium)).foregroundColor(color)
    }

    private func submit() {
        guard canContinue, let dob else { return }
        model.submitProfileBasics(name: name, username: username, headline: headline, dob: dob)
    }
}

/// What a username field keeps of what was typed or pasted: the server's alphabet (`USERNAME_RE` in
/// server/app/routers/auth.py: a–z, 0–9, "_" and ".", at most 32), lower-cased. Night 2: ASCII only — `isLetter`
/// also let "é" or "д" through, which the server then refused with a less helpful message.
func cleanUsername(_ v: String) -> String {
    String(v.lowercased().filter { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "_" || $0 == ".") }.prefix(32))
}

// MARK: - 8.0 A. "We've updated our Terms" (re-consent)

/**
 * 8.0 A: the server says the Terms this account accepted are no longer the current ones (`/api/me` →
 * `terms_current: false`). Both stores require a material change to be accepted again, so this one screen sits over
 * everything (RootView) until the SAME checkbox is ticked and the new version is recorded.
 *
 * Nobody is trapped here: "Sign out" is always offered, and the two pages open from the checkbox's own links.
 */
struct TermsUpdatedView: View {
    @EnvironmentObject private var model: AppModel
    @State private var confirmSignOut: ConfirmSpec? = nil

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Image(systemName: "doc.text")
                        .font(.system(size: 34))
                        .foregroundColor(HeyColors.cobalt)
                        .accessibilityHidden(true)
                    Text("We've updated our Terms")
                        .font(HeyFont.display(HeyType.hero, relativeTo: .largeTitle))
                        .foregroundColor(HeyColors.ink)
                        .fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader)
                    Text("Nothing has changed about your chats — they stay end-to-end encrypted. Please read the updated Terms and Privacy Policy and agree to them to carry on using Hey.")
                        .font(HeyFont.body(HeyType.body, relativeTo: .body))
                        .foregroundColor(HeyColors.slate)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.horizontal, 24)
                .padding(.top, 40)
                .padding(.bottom, 16)
            }
            VStack(spacing: 12) {
                TermsCheckbox(server: model.serverAddress, accepted: model.terms.accepted) { model.toggleTerms() }
                if model.error == AppModel.termsNotTicked { FieldError(text: model.error) }
                HeyButton("Agree and continue",
                          enabled: !model.terms.blocksContinue,
                          fullWidth: true, loading: model.busy) { model.acceptUpdatedTerms() }
                HeyButton("Sign out", variant: .ghost, enabled: !model.busy, fullWidth: true) {
                    confirmSignOut = ConfirmSpec(title: "Sign out?",
                                                 message: "You'll need a code sent to your phone to sign back in on this device.",
                                                 confirmLabel: "Sign out") {
                                                     Task { await model.unregisterPush(); model.signOut() }
                                                 }
                }
            }
            .padding(.horizontal, 24)
            .padding(.bottom, 16)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(HeyColors.surface.ignoresSafeArea())
        .toastHost(model.toast)
        .confirmAlert($confirmSignOut)
        .onAppear { model.loadLegalVersions() }
    }
}
