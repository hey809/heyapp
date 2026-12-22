package co.peacehaven.hey.ui.screens

import co.peacehaven.hey.BuildConfig
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.KeyboardArrowDown
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Stage
import co.peacehaven.hey.net.AuthIntent
import co.peacehaven.hey.net.CountryInfo
import co.peacehaven.hey.net.Dob
import co.peacehaven.hey.net.Terms
import co.peacehaven.hey.ui.CipherField
import co.peacehaven.hey.ui.CipherPreset
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.HeyFieldDefaults
import co.peacehaven.hey.ui.HeyHaptic
import co.peacehaven.hey.ui.rememberHaptics
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.Logo
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import java.time.LocalDate
import kotlinx.coroutines.delay

/*
 * Onboarding: welcome + phone, code, profile basics. The face and ID checks that follow are in Verification.kt.
 * One decision per screen; the primary button sits at the bottom, above the keyboard. See DESIGN.md.
 */

// ---- shared field styling (used by many screens) ---------------------------------------------

/**
 * Colours for every OutlinedTextField in the app. Night 3: one definition, AU1's [HeyFieldDefaults] (ui/Kit.kt) — this
 * name stays because many screens call it.
 */
@Composable
fun heyFieldColors() = HeyFieldDefaults.colors()

/** Text style for fields: 16 sp Figtree, ink. */
val fieldText: TextStyle get() = HeyFieldDefaults.textStyle

// ---- where am I, and how much is left? -------------------------------------------------------

/**
 * Where the person is in sign-up, in words.
 *
 * Only an account being CREATED has a number of steps that is known in advance: number → code → profile → face → ID,
 * always five, because a brand-new account has no profile and no checks behind it. Logging in is different: what
 * comes after the code depends on what that account already has (see `HeyViewModel.nextStage`) — someone logging in
 * on a new phone may be finished at the code, or may still owe a profile, a face check and an ID. A count there
 * could be wrong, and a wrong count is worse than none, so those screens get no number.
 *
 * Plain Kotlin on purpose: this is the one rule here whose behaviour can be proved by a test
 * (`app/src/test/java/co/peacehaven/hey/OnboardingStepsTest.kt`).
 */
object Onboarding {
    /** The five steps of creating an account, in order. */
    val SIGNUP_STEPS = listOf("Your number", "Confirm your number", "Your profile", "Face check", "Photo ID")

    /** 0-based position of [stage] among [SIGNUP_STEPS], or null when the stage is not one of them. */
    fun position(stage: Stage): Int? = when (stage) {
        Stage.PHONE -> 0
        Stage.VERIFY -> 1
        Stage.USERNAME -> 2
        Stage.FACE -> 3
        Stage.ID -> 4
        Stage.WELCOME, Stage.APP -> null
    }

    /** How many of [SIGNUP_STEPS] are required: number, code, profile. Face and ID can be left for later. */
    const val REQUIRED_STEPS = 3

    /**
     * "Step 3 of 3" while an account is being created; null whenever the total is not known for certain.
     *
     * Night 2: the same words as the iPhone (SignUpWalk / onboarding screens). The three required steps count to 3;
     * the face and ID checks, which can be left for later, are counted on their own as "Step 1 of 2 · Optional" and
     * "Step 2 of 2 · Optional". Android said "Step 3 of 5" … "Step 5 of 5", which made the optional checks look
     * required and disagreed with the other app.
     */
    fun stepLabel(stage: Stage, intent: AuthIntent?): String? {
        if (intent != AuthIntent.SIGNUP) return null
        val i = position(stage) ?: return null
        return if (i < REQUIRED_STEPS) "Step ${i + 1} of $REQUIRED_STEPS"
        else "Step ${i - REQUIRED_STEPS + 1} of ${SIGNUP_STEPS.size - REQUIRED_STEPS} · Optional"
    }

    /** How many steps come after this one, or null when that is not known. */
    fun stepsLeft(stage: Stage, intent: AuthIntent?): Int? {
        if (intent != AuthIntent.SIGNUP) return null
        val i = position(stage) ?: return null
        return SIGNUP_STEPS.size - i - 1
    }

    /**
     * Night 3: the same count as [stepLabel], as numbers for the little progress bar beside it — (this step, of how
     * many), 1-based, within its own run (the three required steps, or the two optional checks). Null exactly when
     * [stepLabel] is null, so the bar and the words can never disagree.
     */
    /**
     * Night 3 (the iPhone's ProfileBasicsView.stillNeeded): what still keeps the profile step's Continue greyed out,
     * in words — "date of birth", "full name and username", "full name, username and date of birth". Null before
     * anything has been filled in (an empty form needs no telling off) and when nothing is missing.
     */
    fun stillNeeded(name: String, username: String, dob: LocalDate?, busy: Boolean = false): String? {
        val touched = name.isNotEmpty() || username.isNotEmpty() || dob != null
        if (!touched || busy) return null
        val missing = buildList {
            if (name.isBlank()) add("full name")
            if (username.length < 3) add("username")
            if (dob == null) add("date of birth")
        }
        return when (missing.size) {
            0 -> null
            1 -> missing[0]
            else -> missing.dropLast(1).joinToString(", ") + " and " + missing.last()
        }
    }

    fun progress(stage: Stage, intent: AuthIntent?): Pair<Int, Int>? {
        if (intent != AuthIntent.SIGNUP) return null
        val i = position(stage) ?: return null
        return if (i < REQUIRED_STEPS) (i + 1) to REQUIRED_STEPS
        else (i - REQUIRED_STEPS + 1) to (SIGNUP_STEPS.size - REQUIRED_STEPS)
    }
}

/**
 * "Step 3 of 3" above the headline of an onboarding screen. Draws nothing at all when the number of steps is not
 * known (logging in), rather than guessing — see [Onboarding].
 *
 * Night 3: with a short segmented bar under the words (one segment per step, done ones filled), so how far along
 * the person is reads at a glance, not only by reading. The bar is decoration for TalkBack: the words say it.
 */
@Composable
private fun StepLine(stage: Stage, intent: AuthIntent?, onDark: Boolean = false) {
    val label = Onboarding.stepLabel(stage, intent) ?: return
    val (at, of) = Onboarding.progress(stage, intent) ?: return
    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
        T(
            label,
            size = HeyType.Caption,
            weight = FontWeight.SemiBold,
            color = if (onDark) HeyColors.OnDarkMuted else HeyColors.Slate,
            letterSpacing = 0.4.sp,
        )
        StepBar(at, of, onDark)
    }
}

/** [of] short rounded segments, the first [at] filled (Cobalt on white, white on Ink); the rest are a quiet track. */
@Composable
private fun StepBar(at: Int, of: Int, onDark: Boolean) {
    Row(Modifier.clearAndSetSemantics { }, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        repeat(of) { i ->
            val done = i < at
            Box(
                Modifier
                    .width(24.dp)
                    .height(4.dp)
                    .clip(RoundedCornerShape(2.dp))
                    .background(
                        when {
                            onDark && done -> HeyColors.White
                            onDark -> HeyColors.Navy700
                            done -> HeyColors.Cobalt
                            else -> HeyColors.Line
                        }
                    )
            )
        }
    }
}

/** From this font scale on (Settings → Display → Font size, the CI walk's "-large" shots), the onboarding bands shrink. */
private const val LARGE_TEXT = 1.15f

// ---- small private building blocks ----------------------------------------------------------

/** Onboarding headline: Display, Hero size. */
@Composable
internal fun OnbHero(text: String, modifier: Modifier = Modifier, color: Color = HeyColors.Ink, align: TextAlign? = null) {
    T(
        text, modifier.semantics { heading() },
        size = HeyType.Hero, weight = FontWeight.Bold, family = Display, color = color, align = align,
        lineHeight = 32.sp, letterSpacing = (-0.3).sp,
    )
}

/** 12 sp slate note under a primary button. */
@Composable
internal fun Footnote(text: String, modifier: Modifier = Modifier, color: Color = HeyColors.Slate) {
    T(text, modifier.fillMaxWidth(), size = HeyType.Caption, color = color, align = TextAlign.Center, lineHeight = 16.sp)
}

/** Inline error, announced by screen readers. */
@Composable
internal fun FieldError(text: String?) {
    if (text == null) return
    T(
        text, Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Danger, lineHeight = 19.sp,
    )
}

/**
 * Night 3 (the iPhone's PrivacyNote): one short privacy fact with a small icon, where it helps someone trust the step
 * they're on. Read as one sentence by TalkBack; the icon is decoration.
 */
@Composable
internal fun PrivacyNote(icon: androidx.compose.ui.graphics.vector.ImageVector, text: String, onDark: Boolean = false) {
    val tint = if (onDark) HeyColors.OnDarkMuted else HeyColors.Slate
    Row(
        Modifier.fillMaxWidth().semantics(mergeDescendants = true) { },
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        // Level with the first line of the text, also when it wraps (CI shot 95-welcome-large).
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.padding(top = 3.dp).size(14.dp))
        T(text, Modifier.weight(1f), size = HeyType.Secondary, color = tint, lineHeight = 19.sp)
    }
}

/** A cobalt text action with a 48 dp touch target. */
@Composable
internal fun TextLink(label: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true, size: TextUnit = 15.sp) {
    Box(
        modifier
            .heightIn(min = 48.dp)
            .clip(RoundedCornerShape(8.dp))
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            .padding(horizontal = 6.dp),
        contentAlignment = Alignment.Center,
    ) {
        T(label, size = size, weight = FontWeight.SemiBold, color = if (enabled) HeyColors.Cobalt else HeyColors.SlateLight, maxLines = 1)
    }
}

/** The back arrow row at the top of a light onboarding screen (ScreenTopBar without a title). */
@Composable
internal fun BackRow(onBack: () -> Unit, label: String = "Back") {
    Row(
        Modifier.fillMaxWidth().statusBarsPadding().heightIn(min = 64.dp).padding(horizontal = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, label, onBack, tint = HeyColors.Ink)
    }
}

// ---- flag emoji from ISO 3166-1 alpha-2 country code ------------------------------------------

/** Converts a two-letter country code (e.g. "IN") to its flag emoji. */
private fun flagEmoji(countryCode: String): String {
    if (countryCode.length != 2) return ""
    val first = 0x1F1E6 - 'A'.code + countryCode[0].uppercaseChar().code
    val second = 0x1F1E6 - 'A'.code + countryCode[1].uppercaseChar().code
    return String(intArrayOf(first, second), 0, 2)
}

// ---- 1. welcome: the server address, then Log in or Create account (7.3 §F) ---------------------

/**
 * 7.3 §F: the first screen. The server address (collapsed once it is known), then one decision: **Log in** or
 * **Create account**. Whichever is chosen goes with every `/api/auth/start` as `intent`, so the server can say
 * "no account on this number" or "this number already has one" instead of quietly doing the other thing.
 */
@Composable
fun WelcomeScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false)
    val busy = vm.busy
    val server = vm.server
    var showServerField by remember { mutableStateOf(server.isBlank()) }

    LaunchedEffect(Unit) {
        vm.error = null
        if (server.isNotBlank()) vm.loadCountries()
    }

    fun choose(intent: AuthIntent) {
        if (busy) return
        // 8.0: an https-only build says so about an http:// address here, before anything is tried.
        vm.serverAddressProblem()?.let { vm.error = it; return }
        if (!vm.serverValidated) vm.validateServer()
        vm.chooseIntent(intent)
    }

    // Night 3 (CI shot 95-welcome-large): at large text sizes the half-height sheet clipped its own content (the
    // encryption note was cut in two). With large text the Ink band gives up room to the sheet.
    val large = LocalDensity.current.fontScale >= LARGE_TEXT
    val band = if (large) 0.36f else 0.5f
    val sheetScroll = rememberScrollState()
    Column(Modifier.fillMaxSize().background(HeyColors.Surface).imePadding()) {
        Box(Modifier.fillMaxWidth().weight(band).background(HeyColors.Ink)) {
            CipherField(Modifier.matchParentSize(), preset = CipherPreset.Full)
            // 8.1 (first emulator screenshots): the falling digits ran through the headline and subtitle. The lower
            // part of this panel, where the text sits, fades to solid Ink; the digits stay visible above it.
            Box(
                Modifier.matchParentSize().background(
                    Brush.verticalGradient(0f to Color.Transparent, 0.45f to HeyColors.Ink.copy(alpha = 0.85f), 0.62f to HeyColors.Ink)
                )
            )
            Column(Modifier.fillMaxSize().statusBarsPadding().padding(start = 24.dp, end = 24.dp, top = 20.dp, bottom = 24.dp)) {
                Logo(56.dp, light = true)
                Spacer(Modifier.weight(1f))
                OnbHero("Private by design.", color = HeyColors.White)
                Spacer(Modifier.height(10.dp))
                T(
                    "Verified people. Private chats. Nothing you didn't accept.",
                    size = 15.sp, color = HeyColors.OnDarkMuted, lineHeight = 21.sp,
                )
            }
        }

        Box(Modifier.fillMaxWidth().weight(1f - band).background(HeyColors.Ink)) {
            // Night 3 (AU1 review, 95-welcome-large): with large text the whole sheet scrolls as one column — the
            // buttons are no longer pinned over the notes above them, so nothing is hidden behind "Log in".
            Column(
                Modifier
                    .fillMaxSize()
                    .clip(RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp))
                    .background(HeyColors.Surface)
                    .navigationBarsPadding()
                    .then(if (large) Modifier.verticalScroll(sheetScroll) else Modifier),
            ) {
                Column(
                    Modifier
                        .then(if (large) Modifier else Modifier.weight(1f).verticalScroll(sheetScroll))
                        .fillMaxWidth()
                        .padding(start = 24.dp, end = 24.dp, top = 24.dp, bottom = 8.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    if (showServerField || server.isBlank()) {
                        OutlinedTextField(
                            value = server,
                            onValueChange = { vm.server = it.trim(); vm.error = null; vm.invalidateServer() },
                            label = { T("Server address", size = 14.sp, color = HeyColors.Slate) },
                            placeholder = { T("https://….trycloudflare.com", size = 14.sp, family = Mono, color = HeyColors.SlateLight) },
                            singleLine = true,
                            textStyle = fieldText.copy(fontFamily = Mono, fontSize = 14.sp),
                            shape = RoundedCornerShape(14.dp),
                            colors = heyFieldColors(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Done),
                            modifier = Modifier.fillMaxWidth(),
                        )
                    } else if (showServerRow(server)) {
                        ServerRow(server, onChange = { showServerField = true; vm.invalidateServer() })
                    }
                    FieldError(vm.error)
                    // Night 3 (as on iPhone): one plain fact that builds trust, where the empty space was.
                    PrivacyNote(Icons.Outlined.Lock, "Your chats are end-to-end encrypted.")
                }

                Column(
                    Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 4.dp, bottom = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Toast(vm.toast)
                    HeyButton(
                        AuthIntent.LOGIN.title,
                        onClick = { choose(AuthIntent.LOGIN) },
                        enabled = !busy && server.isNotBlank(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    HeyButton(
                        AuthIntent.SIGNUP.title,
                        onClick = { choose(AuthIntent.SIGNUP) },
                        variant = Variant.OUTLINE,
                        enabled = !busy && server.isNotBlank(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    // Approved wording, both apps: the face and ID checks are optional, so the footnote no longer says they are needed.
                    Footnote("Creating an account takes a phone number, your name and date of birth. The face and ID checks are optional.")
                }
            }
        }
    }
}

// ---- 2. phone number ---------------------------------------------------------------------------

@Composable
fun PhoneScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false)
    val keyboard = LocalSoftwareKeyboardController.current
    val imeVisible = WindowInsets.ime.getBottom(LocalDensity.current) > 0
    val busy = vm.busy
    val server = vm.server
    var showServerField by remember { mutableStateOf(server.isBlank()) }
    // 7.3 §F: which way the person came in. Null only if an older session left the stage behind.
    val intent = vm.authIntent
    val offer = vm.signInOffer

    // Load countries on first compose (server may already be set from a previous session), and the version of the
    // legal pages, which is what the ticked box is recorded as (8.0 §A).
    LaunchedEffect(server) {
        if (server.isNotBlank()) {
            vm.loadCountries()
            vm.loadLegalVersion()
        }
    }

    /** Is everything but the consent box ready? The number is the only field Continue needs. */
    val ready = server.isNotBlank() && vm.phone.filter { it.isDigit() }.length >= 6

    /** One Continue button handles everything: validates server if needed, then sends the OTP. */
    fun submit() {
        if (vm.busy) return
        if (!vm.termsAccepted) { vm.error = Terms.blockedReason(accepted = false, ready = true); return }
        keyboard?.hide()
        // If server isn't saved yet, validate it first (the callback in VM sends the OTP next)
        if (!vm.serverValidated) {
            vm.validateServerThenSignIn()
        } else {
            vm.startSignIn()
        }
    }

    val title = intent?.title ?: "Sign in"
    // Night 3 (CI shot 96-log-in-large): at large text sizes the number field was cut off under the checkbox. With
    // large text the Ink band is shorter (and drops its one-line subtitle), so the sheet has room for the form.
    val large = LocalDensity.current.fontScale >= LARGE_TEXT
    val band = if (large) 0.3f else 0.42f
    val sheetScroll = rememberScrollState()
    Column(Modifier.fillMaxSize().background(HeyColors.Surface).imePadding()) {
        // Ink band with the step's name and the way back to Log in / Create account. Collapses while typing.
        if (imeVisible) {
            Column(
                Modifier.fillMaxWidth().background(HeyColors.Ink).statusBarsPadding().padding(start = 24.dp, end = 24.dp, top = 16.dp, bottom = 20.dp),
            ) {
                StepLine(vm.stage, intent, onDark = true)
                Spacer(Modifier.height(4.dp))
                OnbHero(title, color = HeyColors.White)
            }
        } else {
            Box(Modifier.fillMaxWidth().weight(band).background(HeyColors.Ink)) {
                CipherField(Modifier.matchParentSize(), preset = CipherPreset.Full)
                Box(  // 8.1: the same fade behind the title as on the welcome screen
                    Modifier.matchParentSize().background(
                        Brush.verticalGradient(0f to Color.Transparent, 0.45f to HeyColors.Ink.copy(alpha = 0.85f), 0.62f to HeyColors.Ink)
                    )
                )
                Column(Modifier.fillMaxSize().statusBarsPadding()) {
                    Row(Modifier.fillMaxWidth().height(56.dp).padding(horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                        IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, "Back to Log in or Create account", { vm.backToWelcome() }, tint = HeyColors.White)
                    }
                    Column(Modifier.fillMaxSize().padding(start = 24.dp, end = 24.dp, bottom = 24.dp)) {
                        Spacer(Modifier.weight(1f))
                        StepLine(vm.stage, intent, onDark = true)
                        Spacer(Modifier.height(4.dp))
                        OnbHero(title, color = HeyColors.White)
                        if (!large) {
                            Spacer(Modifier.height(10.dp))
                            T(
                                if (intent == AuthIntent.SIGNUP) "A new Hey account on this number."
                                else "Back into your Hey account.",
                                size = 15.sp, color = HeyColors.OnDarkMuted, lineHeight = 21.sp,
                            )
                        }
                    }
                }
            }
        }

        // The sheet: ink behind it so its rounded corners sit on the welcome band.
        Box(Modifier.fillMaxWidth().weight(if (imeVisible) 1f else 1f - band).background(HeyColors.Ink)) {
            // Night 3 (AU1 review, 96-log-in-large): with large text the whole sheet scrolls as one column, so the
            // checkbox and Continue no longer sit pinned over the number field.
            Column(
                Modifier
                    .fillMaxSize()
                    .clip(RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp))
                    .background(HeyColors.Surface)
                    .navigationBarsPadding()
                    .then(if (large) Modifier.verticalScroll(sheetScroll) else Modifier),
            ) {
                Column(
                    Modifier
                        .then(if (large) Modifier else Modifier.weight(1f).verticalScroll(sheetScroll))
                        .fillMaxWidth()
                        .padding(start = 24.dp, end = 24.dp, top = if (imeVisible) 16.dp else 28.dp, bottom = 12.dp),
                    verticalArrangement = Arrangement.spacedBy(16.dp),
                ) {
                    T(
                        "Your phone number", Modifier.semantics { heading() },
                        size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
                    )

                    // Server address: collapsed when already set, expandable via "Change"
                    if (showServerField || server.isBlank()) {
                        OutlinedTextField(
                            value = server,
                            onValueChange = { vm.server = it.trim(); vm.error = null; vm.invalidateServer() },
                            label = { T("Server address", size = 14.sp, color = HeyColors.Slate) },
                            placeholder = { T("https://….trycloudflare.com", size = 14.sp, family = Mono, color = HeyColors.SlateLight) },
                            singleLine = true,
                            textStyle = fieldText.copy(fontFamily = Mono, fontSize = 14.sp),
                            shape = RoundedCornerShape(14.dp),
                            colors = heyFieldColors(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next),
                            keyboardActions = KeyboardActions(onNext = { /* focus moves to phone field */ }),
                            modifier = Modifier.fillMaxWidth(),
                        )
                    } else if (showServerRow(server)) {
                        ServerRow(server, onChange = { showServerField = true; vm.invalidateServer() })
                    }

                    // Phone entry: ALWAYS visible (not hidden behind server validation)
                    Row(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalAlignment = Alignment.Bottom,
                    ) {
                        CountryPicker(
                            dialCode = vm.countryCode,
                            countries = vm.countries,
                            loading = vm.countriesLoading,
                            onRetry = { vm.loadCountries() },
                            onPick = { dialCode -> vm.countryCode = dialCode; vm.error = null },
                        )
                        OutlinedTextField(
                            value = vm.phone,
                            onValueChange = { v -> vm.phone = v.filter { it.isDigit() }.take(15); vm.error = null },
                            label = { T("Phone number", size = 14.sp, color = HeyColors.Slate) },
                            placeholder = { T("98765 43210", size = 16.sp, color = HeyColors.SlateLight) },
                            singleLine = true,
                            textStyle = fieldText,
                            shape = RoundedCornerShape(14.dp),
                            colors = heyFieldColors(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone, imeAction = ImeAction.Done),
                            keyboardActions = KeyboardActions(onDone = { submit() }),
                            modifier = Modifier.weight(1f),
                        )
                    }

                    FieldError(vm.error)

                    // 7.3 §F: the number doesn't suit the way in that was chosen — the server's own words, and
                    // one button that carries the number over to the other way.
                    if (offer != null) {
                        Column(
                            Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(HeyColors.Ground).padding(14.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            T(
                                offer.message,
                                Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                                size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Ink, lineHeight = 20.sp,
                            )
                            HeyButton(offer.label, onClick = { vm.switchIntent() }, enabled = !busy, small = true, modifier = Modifier.fillMaxWidth())
                        }
                    }
                }

                Column(
                    Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 4.dp, bottom = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    // 8.0 §A: the real checkbox. Unticked, never remembered, and Continue does not work without it.
                    TermsConsent(vm)
                    // Night 2 (emulator 03-signup-number.png): with the keyboard up on a 640 dp phone, this pinned
                    // block left the scrolling part ~120 dp, and the number field — the one being typed in — was cut
                    // in half under it. While typing, the hint line and the footnote step aside (the checkbox and
                    // Continue stay; pressing Done without the tick still says why, in the error line above).
                    val blocked = Terms.blockedReason(accepted = vm.termsAccepted, ready = ready)
                    if (blocked != null && !imeVisible) {
                        T(
                            blocked,
                            Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
                            size = HeyType.Caption, color = HeyColors.Slate, align = TextAlign.Center, lineHeight = 16.sp,
                        )
                    }
                    Toast(vm.toast)
                    // Night 3 (AU1's HeyButton loading): "Continue" stays while the code is sent; a spinner shows it's working.
                    HeyButton(
                        "Continue",
                        onClick = { submit() },
                        enabled = Terms.canContinue(accepted = vm.termsAccepted, busy = false, ready = ready),
                        loading = busy,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    if (!imeVisible) Footnote("Your number is never shown to anyone.")
                }
            }
        }
    }
}

/**
 * 8.1: a store build with its server built in (`hey.serverUrl`) shows no server row at all — an address means
 * nothing to the people these screens are for. Debug builds keep it, to point at a laptop while testing.
 */
private fun showServerRow(server: String): Boolean = BuildConfig.DEBUG || BuildConfig.SERVER_URL.isBlank() || server != BuildConfig.SERVER_URL

/** The server address, collapsed: "Server · host" and a Change action. */
@Composable
private fun ServerRow(server: String, onChange: () -> Unit) {
    val host = server.removePrefix("https://").removePrefix("http://").trimEnd('/')
    Row(
        Modifier
            .fillMaxWidth()
            .heightIn(min = 48.dp)
            .clip(RoundedCornerShape(12.dp))
            .background(HeyColors.Ground)
            .clickable(onClickLabel = "Change server", role = Role.Button, onClick = onChange)
            .padding(start = 14.dp, end = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        T("Server · $host", Modifier.weight(1f), size = 13.sp, family = Mono, color = HeyColors.Slate, maxLines = 1)
        T("Change", size = 14.sp, weight = FontWeight.SemiBold, color = HeyColors.Cobalt)
    }
}

/** Country code button (56 dp, same height as the field) that opens a searchable bottom sheet. */
@Composable
private fun CountryPicker(
    dialCode: String,
    countries: List<CountryInfo>,
    loading: Boolean,
    onRetry: () -> Unit,
    onPick: (String) -> Unit,
) {
    var open by remember { mutableStateOf(false) }
    // Find the country for the current dial code to show its flag
    val current = countries.firstOrNull { it.dialCode == dialCode }
    val flag = current?.let { flagEmoji(it.code) } ?: ""

    Box {
        Row(
            Modifier
                .heightIn(min = 56.dp) // level with the phone field at normal size, grows with it at large sizes
                .clip(RoundedCornerShape(14.dp))
                // Same outline as the phone field next to it (heyFieldColors: Slate unfocused, Ink focused).
                .border(if (open) 2.dp else 1.dp, if (open) HeyColors.Ink else HeyColors.Slate, RoundedCornerShape(14.dp))
                .clickable(onClickLabel = "Change country", role = Role.Button) { open = true; if (countries.isEmpty()) onRetry() }
                .padding(start = 14.dp, end = 8.dp)
                .semantics { contentDescription = "Country code $dialCode" },
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            if (flag.isNotEmpty()) T(flag, size = 20.sp)
            T(dialCode, size = 16.sp, family = Mono, color = HeyColors.Ink)
            Icon(Icons.Outlined.KeyboardArrowDown, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(20.dp))
        }
    }

    if (open) {
        CountryPickerSheet(
            countries = countries,
            selectedDialCode = dialCode,
            loading = loading,
            onRetry = onRetry,
            onPick = { code -> onPick(code); open = false },
            onDismiss = { open = false },
        )
    }
}

/** Full-screen searchable country picker dialog. */
@Composable
private fun CountryPickerSheet(
    countries: List<CountryInfo>,
    selectedDialCode: String,
    loading: Boolean,
    onRetry: () -> Unit,
    onPick: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    var query by remember { mutableStateOf("") }
    val filtered = remember(query, countries) {
        if (query.isBlank()) countries
        else {
            val q = query.trim().lowercase()
            countries.filter { c ->
                c.name.lowercase().contains(q) || c.dialCode.contains(q)
            }
        }
    }

    androidx.compose.ui.window.Dialog(onDismissRequest = onDismiss) {
        Column(
            Modifier
                .fillMaxWidth()
                .heightIn(max = 480.dp)
                .clip(RoundedCornerShape(20.dp))
                .background(HeyColors.Surface)
                .padding(top = 20.dp, bottom = 8.dp),
        ) {
            T(
                "Choose your country",
                Modifier.padding(horizontal = 20.dp).semantics { heading() },
                size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
            )
            Spacer(Modifier.height(12.dp))

            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                placeholder = { T("Search by name or dial code", size = 14.sp, color = HeyColors.SlateLight) },
                singleLine = true,
                textStyle = fieldText.copy(fontSize = 14.sp),
                shape = RoundedCornerShape(12.dp),
                colors = heyFieldColors(),
                modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp),
            )
            Spacer(Modifier.height(8.dp))

            // 8.0: the list used to be silently empty when the fetch had failed, with no way to ask again —
            // and the picker is the only way to change the dial code, so the person was stuck on the default.
            if (filtered.isEmpty()) {
                Column(
                    Modifier.weight(1f).fillMaxWidth().padding(horizontal = 24.dp, vertical = 20.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp, Alignment.CenterVertically),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    T(
                        when {
                            loading -> "Loading countries…"
                            countries.isEmpty() -> "Couldn't load the country list from your Hey server."
                            else -> "No country matches “${query.trim()}”."
                        },
                        size = HeyType.Secondary, color = HeyColors.Slate, align = TextAlign.Center, lineHeight = 20.sp,
                    )
                    if (countries.isEmpty() && !loading) {
                        HeyButton("Try again", onClick = onRetry, small = true)
                    }
                }
            } else {
                val scrollState = rememberLazyListState()
                LazyColumn(
                    state = scrollState,
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                ) {
                    items(filtered, key = { it.code }) { c ->
                        val selected = c.dialCode == selectedDialCode
                        Row(
                            Modifier
                                .fillMaxWidth()
                                .heightIn(min = 48.dp)
                                .clickable(onClickLabel = "Choose ${c.name}", role = Role.Button) { onPick(c.dialCode) }
                                .padding(horizontal = 20.dp, vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            T(flagEmoji(c.code), size = 22.sp)
                            T(c.name, Modifier.weight(1f), size = 15.sp, color = HeyColors.Ink, maxLines = 1)
                            T(c.dialCode, size = 14.sp, family = Mono, color = HeyColors.Slate)
                            if (selected) {
                                Icon(Icons.Outlined.Check, contentDescription = "Selected", tint = HeyColors.Cobalt, modifier = Modifier.size(20.dp))
                            }
                        }
                    }
                }
            }
        }
    }
}

// ---- 2. verify code (can be skipped for now) ------------------------------------------------------

private const val CODE_LENGTH = 6
private const val RESEND_SECONDS = 30

/**
 * The view model's answer to a code the server refused ("Wrong code", HeyViewModel.verify). Night 3, as on iPhone
 * (VerifyCodeView.isWrongCode): only THIS error wipes the boxes and shakes them. A dropped connection or a rate limit
 * used to wipe a right code too, so it had to be typed again; now Verify simply sends the same digits again.
 */
internal fun isWrongCode(error: String?): Boolean = error != null && error.startsWith("Wrong code")

/** What the error line says. The view model says only "Wrong code"; the iPhone adds what to do about it. */
private fun codeErrorText(error: String?): String? = when {
    error == null -> null
    error == "Wrong code" -> "Wrong code. Check the SMS and try again."
    else -> error
}

/**
 * Night 3: a short sideways shake (a wrong code, a wrong PIN) — the iPhone's steps, 14 → 0 dp in 55 ms hops.
 * Driven by [trigger]: every new value plays it once. Plain state and delay, nothing that needs an animation library.
 */
@Composable
internal fun shakeOffset(trigger: Int): androidx.compose.ui.unit.Dp {
    var x by remember { mutableIntStateOf(0) }
    LaunchedEffect(trigger) {
        if (trigger == 0) return@LaunchedEffect
        for (step in intArrayOf(14, -11, 8, -5, 2, 0)) { x = step; delay(55) }
    }
    return x.dp
}

@Composable
fun VerifyScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = true)
    var code by remember { mutableStateOf("") }
    var seconds by remember { mutableIntStateOf(RESEND_SECONDS) }
    /** The code last sent to the server: the same six digits are never sent twice (auto-submit, Done, Verify, Fill in). */
    var sent by remember { mutableStateOf<String?>(null) }
    /** Night 3: "New code sent" under the boxes after Resend (it used to change nothing visible but the timer). */
    var resent by remember { mutableStateOf(false) }
    var shakes by remember { mutableIntStateOf(0) }
    val focus = remember { FocusRequester() }
    val keyboard = LocalSoftwareKeyboardController.current
    val haptics = rememberHaptics()
    val busy = vm.busy
    val demo = vm.demoCode
    val error = vm.error

    LaunchedEffect(Unit) {
        vm.error = null
        runCatching { focus.requestFocus() }
        keyboard?.show()
    }
    LaunchedEffect(seconds) {
        if (seconds > 0) { delay(1000); seconds -= 1 }
    }
    LaunchedEffect(error) {
        if (error == null) return@LaunchedEffect
        sent = null
        resent = false
        if (isWrongCode(error)) {
            code = ""
            haptics.perform(HeyHaptic.Reject)
            shakes++
        }
        runCatching { focus.requestFocus() }
    }

    fun verify(value: String) {
        if (vm.busy || value.length < CODE_LENGTH || value == sent) return
        sent = value
        vm.verify(value)
    }

    fun resend() {
        if (vm.busy) return
        seconds = RESEND_SECONDS
        code = ""
        sent = null
        resent = true
        vm.startSignIn()
        runCatching { focus.requestFocus() }
    }

    fun backToPhone() {
        vm.error = null
        vm.stage = Stage.PHONE
    }

    val shownPhone = run {
        val p = vm.phone.filter { it.isDigit() }
        "${vm.countryCode} " + if (p.length > 5) p.substring(0, 5) + " " + p.substring(5) else p
    }
    // A code that is all there but didn't go through (offline, server busy): the button says what it will do.
    val retry = error != null && !isWrongCode(error) && code.length == CODE_LENGTH

    Column(Modifier.fillMaxSize().background(HeyColors.Surface).navigationBarsPadding().imePadding()) {
        BackRow(onBack = { backToPhone() }, label = "Back to phone number")

        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
        ) {
            Spacer(Modifier.height(4.dp))
            StepLine(vm.stage, vm.authIntent)
            Spacer(Modifier.height(6.dp))
            OnbHero("Enter the code")
            Row(verticalAlignment = Alignment.CenterVertically) {
                T("Sent to $shownPhone", Modifier.weight(1f, fill = false), size = 15.sp, color = HeyColors.Slate, maxLines = 1)
                TextLink("Edit", onClick = { backToPhone() })
            }
            Spacer(Modifier.height(12.dp))

            BasicTextField(
                value = code,
                onValueChange = { v ->
                    // A pasted "Your Hey code is 123456" keeps just the digits.
                    val d = v.filter { it.isDigit() }.take(CODE_LENGTH)
                    code = d
                    vm.error = null
                    if (d.length == CODE_LENGTH) verify(d)
                },
                // Night 3: Number, not NumberPassword — the keyboard's "code from Messages" suggestion and autofill
                // services skip password fields, and these digits are one-time and on screen anyway.
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number, imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { verify(code) }),
                singleLine = true,
                modifier = Modifier
                    .fillMaxWidth()
                    .offset(x = shakeOffset(shakes))
                    .focusRequester(focus)
                    .semantics {
                        contentDescription = "Six-digit code"
                        stateDescription = if (code.isEmpty()) "Empty" else code.toList().joinToString(" ")
                    },
                decorationBox = { _ -> CodeBoxes(code, active = !busy, error = isWrongCode(error)) },
            )

            Spacer(Modifier.height(10.dp))
            FieldError(codeErrorText(error))
            if (resent && error == null && !busy) {
                Box(Modifier.padding(top = 6.dp).semantics { liveRegion = LiveRegionMode.Polite }) {
                    PrivacyNote(Icons.Outlined.Check, "New code sent. It can take a minute to arrive.")
                }
            }

            if (seconds > 0) {
                Box(Modifier.heightIn(min = 48.dp), contentAlignment = Alignment.CenterStart) {
                    T("Resend code in 0:${seconds.toString().padStart(2, '0')}", size = 15.sp, color = HeyColors.Slate)
                }
            } else {
                TextLink(
                    "Resend code",
                    onClick = { resend() },
                    modifier = Modifier.offset(x = (-6).dp),
                    enabled = !busy,
                )
            }

            if (demo != null) {
                Spacer(Modifier.height(8.dp))
                Row(
                    Modifier
                        .fillMaxWidth()
                        .heightIn(min = 52.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .background(HeyColors.Ground)
                        .padding(start = 14.dp, end = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    T("Test code", size = 13.sp, color = HeyColors.Slate)
                    Spacer(Modifier.width(10.dp))
                    T(demo, Modifier.weight(1f), size = 15.sp, family = Mono, color = HeyColors.Ink, letterSpacing = 2.sp, maxLines = 1)
                    TextLink("Fill in", onClick = { code = demo; verify(demo) }, enabled = !busy)
                }
            }
            Spacer(Modifier.height(16.dp))
        }

        Column(
            Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 8.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Toast(vm.toast)
            HeyButton(
                if (retry) "Try again" else "Verify",
                onClick = { verify(code) },
                enabled = code.length == CODE_LENGTH,
                loading = busy,
                modifier = Modifier.fillMaxWidth(),
            )
            if (demo != null) {
                HeyButton(
                    "Skip for now",
                    onClick = { code = demo; verify(demo) },
                    variant = Variant.GHOST,
                    enabled = !busy,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

/** Six 52 dp boxes on Ground; the next box to fill gets a 2 dp ink border. */
@Composable
private fun CodeBoxes(code: String, active: Boolean, error: Boolean) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        repeat(CODE_LENGTH) { i ->
            val current = active && (i == code.length || (code.length == CODE_LENGTH && i == CODE_LENGTH - 1))
            val shape = RoundedCornerShape(14.dp)
            Box(
                Modifier
                    .weight(1f, fill = false)
                    .size(52.dp)
                    .clip(shape)
                    .background(HeyColors.Ground)
                    .then(
                        if (current) Modifier.border(2.dp, if (error) HeyColors.Danger else HeyColors.Ink, shape)
                        else Modifier
                    ),
                contentAlignment = Alignment.Center,
            ) {
                T(code.getOrNull(i)?.toString() ?: "", size = 22.sp, family = Mono, weight = FontWeight.Medium, color = HeyColors.Ink)
            }
        }
    }
}

// ---- 3. name + username + date of birth (4. face and 5. ID live in Verification.kt) -----------------------------

@Composable
fun UsernameScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = true)
    val me = vm.me
    var name by remember { mutableStateOf(me?.name ?: "") }
    var username by remember { mutableStateOf(me?.username ?: "") }
    var headline by remember { mutableStateOf(me?.headline ?: "") }
    var dob by remember { mutableStateOf(Dob.parse(me?.dob)) }
    var check by remember { mutableStateOf<Pair<Boolean, String?>?>(null) }
    /** Night 3 (as on iPhone): an availability question is out — the hint says "Checking @name…" meanwhile. */
    var checking by remember { mutableStateOf(false) }
    /** Raised by the username field's Next key: opens the date picker (DobField.openRequests). */
    var dobAsk by remember { mutableIntStateOf(0) }
    val keyboard = LocalSoftwareKeyboardController.current
    val imeVisible = WindowInsets.ime.getBottom(LocalDensity.current) > 0
    val busy = vm.busy

    LaunchedEffect(username) {
        check = null
        val u = username.trim().lowercase()
        if (u.length < 3) { checking = false; return@LaunchedEffect }
        checking = true
        delay(400)
        check = vm.checkUsername(u)
        checking = false
    }
    LaunchedEffect(Unit) { vm.error = null }

    val result = check
    // 7.1: the date of birth is required (13 or older); the ID check compares it with the ID.
    val dobProblem = if (dob == null) null else Dob.problem(dob, LocalDate.now())
    val formReady = name.isNotBlank() && username.length >= 3 && result?.first != false && dob != null && dobProblem == null
    val canContinue = !busy && formReady

    fun submit() {
        if (!canContinue) return
        keyboard?.hide()
        vm.submitProfileBasics(name, username, headline, dob)
    }

    Column(Modifier.fillMaxSize().background(HeyColors.Surface).statusBarsPadding().navigationBarsPadding().imePadding()) {
        Column(
            Modifier
                .weight(1f)
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(start = 24.dp, end = 24.dp, top = 40.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            StepLine(vm.stage, vm.authIntent)
            OnbHero("Set up your profile", Modifier.padding(bottom = 8.dp))

            OutlinedTextField(
                value = name,
                onValueChange = { name = it.take(80); vm.error = null },
                label = { T("Full name", size = 14.sp, color = HeyColors.Slate) },
                singleLine = true,
                textStyle = fieldText,
                // The ID check compares this with the name printed on the ID, so say that here rather than let the
                // check fail later for a reason the person cannot see.
                // Night 3: the iPhone's words — and that the ID check is optional, so this isn't read as a demand.
                supportingText = { T("As it's written on your ID — the optional ID check compares them", size = HeyType.Caption, color = HeyColors.Slate) },
                shape = RoundedCornerShape(14.dp),
                colors = heyFieldColors(),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Words, imeAction = ImeAction.Next),
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = username,
                // ASCII only: isLetterOrDigit() also let in "é" or "ü", which the server's USERNAME_RE ([a-z0-9_.]) refuses.
                onValueChange = { v -> username = v.lowercase().filter { c -> c.code < 128 && (c.isLetterOrDigit() || c == '_' || c == '.') }.take(32); vm.error = null },
                label = { T("Username", size = 14.sp, color = HeyColors.Slate) },
                prefix = { T("@", size = 16.sp, family = Mono, color = HeyColors.Slate) },
                singleLine = true,
                textStyle = fieldText.copy(fontFamily = Mono),
                supportingText = {
                    when {
                        username.length in 1..2 -> T("At least 3 characters", size = HeyType.Caption, color = HeyColors.Slate)
                        result == null && checking -> T("Checking @$username…", size = HeyType.Caption, color = HeyColors.Slate)
                        result == null -> T("Letters, numbers, dots and underscores", size = HeyType.Caption, color = HeyColors.Slate)
                        result.first -> T("@$username is available", size = HeyType.Caption, weight = FontWeight.Medium, color = HeyColors.Success)
                        else -> T(result.second ?: "Not available", size = HeyType.Caption, weight = FontWeight.Medium, color = HeyColors.Danger)
                    }
                },
                isError = result?.first == false,
                shape = RoundedCornerShape(14.dp),
                colors = heyFieldColors(),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, imeAction = ImeAction.Next),
                // Night 3: Next goes on to the date of birth — the keyboard closes and the picker opens — instead of
                // focusing a field nothing can be typed into, with the keyboard still up over the form.
                keyboardActions = KeyboardActions(onNext = {
                    keyboard?.hide()
                    if (dob == null) dobAsk++
                }),
                modifier = Modifier.fillMaxWidth(),
            )
            DobField(
                openRequests = dobAsk,
                value = dob,
                onChange = { dob = it; vm.error = null; keyboard?.hide() },
                // Night 3 (as on iPhone): who sees it, before what it's for — a date of birth is a lot to ask for.
                note = "Only you can see this. If you verify, it must match your ID.",
                error = dobProblem,
                enabled = !busy,
            )
            OutlinedTextField(
                value = headline,
                onValueChange = { headline = it.take(120) },
                label = { T("Headline (optional)", size = 14.sp, color = HeyColors.Slate) },
                placeholder = { T("e.g. CEO at Peacehaven", size = 16.sp, color = HeyColors.SlateLight) },
                singleLine = true,
                textStyle = fieldText,
                shape = RoundedCornerShape(14.dp),
                colors = heyFieldColors(),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Done),
                keyboardActions = KeyboardActions(onDone = { submit() }),
                modifier = Modifier.fillMaxWidth(),
            )

            FieldError(vm.error)
        }

        Column(
            Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 8.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Toast(vm.toast)
            HeyButton(
                "Continue",
                onClick = { submit() },
                enabled = formReady,
                loading = busy,
                modifier = Modifier.fillMaxWidth(),
            )
            // Night 3 (as on iPhone): a greyed-out Continue said nothing about why. Once something has been filled
            // in, this line names what is still missing; before that, and when nothing is, the usual note. It steps
            // aside while typing, so the field being typed in keeps the room.
            if (!imeVisible) {
                val needed = Onboarding.stillNeeded(name, username, dob, busy)
                Footnote(
                    if (needed != null) "Still needed: $needed" else "You can add a photo, bio and work details later.",
                    Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                )
            }
        }
    }
}
