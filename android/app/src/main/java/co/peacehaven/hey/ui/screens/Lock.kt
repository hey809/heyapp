package co.peacehaven.hey.ui.screens

import androidx.biometric.BiometricManager
import androidx.biometric.BiometricPrompt
import androidx.compose.foundation.background
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.offset
import androidx.compose.material3.Icon
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.graphicsLayer
import co.peacehaven.hey.ui.PinStrength
import co.peacehaven.hey.ui.HeyHaptic
import co.peacehaven.hey.ui.rememberHaptics
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Backspace
import androidx.compose.material.icons.outlined.Fingerprint
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.ui.platform.LocalView
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import co.peacehaven.hey.ui.theme.Body
import androidx.compose.material3.TextButton
import androidx.compose.material3.Text
import androidx.compose.material3.AlertDialog
import co.peacehaven.hey.ui.PinWait
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.ui.CipherField
import co.peacehaven.hey.ui.CipherPreset
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.Logo
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.SwitchRow
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.findActivity
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono
import kotlinx.coroutines.delay

private const val PIN_MIN = 4
/** Night 3 (SEC3, AppLock.pinUnreadable): what the lock screen says when the stored PIN can't be read on this phone. */
private const val PIN_LOST = "Hey can't check your PIN on this phone any more. Tap Forgot your PIN? to see the way back."
private const val PIN_MAX = 6

/**
 * Can this phone do fingerprint / face unlock right now?
 *
 * Night 2 (security N2-L3): Class 3 (BIOMETRIC_STRONG) only. BIOMETRIC_WEAK also accepted Class 2 sensors — e.g.
 * camera-only face unlock that a photo or a look-alike can pass — as a way past Hey's own lock. A phone whose only
 * biometric is weak now simply offers the PIN, as an iPhone without Face ID / Touch ID does.
 */
fun biometricsAvailable(context: android.content.Context): Boolean =
    BiometricManager.from(context).canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) == BiometricManager.BIOMETRIC_SUCCESS

/** Shows the phone's own fingerprint / face prompt. */
fun showBiometricPrompt(context: android.content.Context, onSuccess: () -> Unit, onFallback: () -> Unit) {
    val activity = context.findActivity() as? FragmentActivity ?: return onFallback()
    val prompt = BiometricPrompt(activity, ContextCompat.getMainExecutor(context), object : BiometricPrompt.AuthenticationCallback() {
        override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) = onSuccess()
        override fun onAuthenticationError(errorCode: Int, errString: CharSequence) = onFallback()
    })
    val info = BiometricPrompt.PromptInfo.Builder()
        .setTitle("Unlock Hey")
        .setSubtitle("Fingerprint or face")
        .setNegativeButtonText("Use PIN")
        .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG) // N2-L3: Class 3 only
        .build()
    prompt.authenticate(info)
}

// ---- first start: choose a PIN ---------------------------------------------------------

@Composable
fun SetPinScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false)
    var first by remember { mutableStateOf<String?>(null) }
    var pin by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var shakes by remember { mutableIntStateOf(0) }
    val haptics = rememberHaptics()
    /** The most digits this entry takes: up to 6 while choosing, the first PIN's length while confirming (Night 3). */
    val maxLength = first?.length ?: PIN_MAX

    fun confirm() {
        val f = first
        if (f == null) {
            if (pin.length < PIN_MIN) { error = "Use at least $PIN_MIN digits."; return }
            first = pin
            pin = ""
            error = null
        } else if (pin == f) {
            vm.setPin(pin)
        } else {
            // Night 3 (as on iPhone): a mismatch used to throw the first PIN away too ("Start again"), so one slip
            // on the second entry meant choosing and typing everything twice more. Now only the second entry is
            // redone; "Start over" is there for a first PIN that was itself the mistake.
            haptics.perform(HeyHaptic.Reject)
            error = "That doesn't match. Try again."
            shakes++
            pin = ""
        }
    }

    val choosing = first == null
    PinShell(
        title = if (choosing) "Choose a PIN" else "Enter it again",
        // 8.1 on iPhone, Night 3 here: a PIN that can't be recovered is chosen in five seconds and regretted for a
        // long time, so the screen that asks for it says so (only a one-way hash is kept: security/AppLock.kt).
        subtitle = if (choosing) "$PIN_MIN to $PIN_MAX digits, to open Hey on this phone. Hey can't recover it, so pick one you won't forget."
        else "To make sure it's right.",
        pin = pin,
        error = error,
        onDigit = { if (pin.length < maxLength) { pin += it; error = null } },
        onDelete = { pin = pin.dropLast(1) },
        primary = if (choosing) "Continue" else "Save PIN",
        // Night 3: the second entry is complete at exactly as many digits as the first had.
        primaryEnabled = if (choosing) pin.length >= PIN_MIN else pin.length == maxLength,
        onPrimary = { confirm() },
        footer = if (choosing) null else "Start over",
        onFooter = { first = null; pin = ""; error = null },
        dotCount = maxLength,
        // Night 3: an easy-to-guess PIN (1111, 1234, 2580…) gets a quiet word before it's chosen — a nudge, not a rule.
        hint = if (choosing && pin.length >= PIN_MIN && PinStrength.isEasy(pin)) PinStrength.HINT else null,
        shakes = shakes,
        primaryHaptic = if (choosing) null else HeyHaptic.Confirm,
    )
}

// ---- every start: unlock ---------------------------------------------------------------

@Composable
fun LockScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false)
    val context = LocalContext.current
    var pin by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    val haptics = rememberHaptics()
    // Night 3 (SEC3): the fingerprint / face prompt only when a success would actually unlock — not after a biometric
    // was added to the phone, until Hey's PIN has been entered once (vm.biometricUsable, security/LockRules.kt).
    val canBio = remember { vm.biometricUsable && biometricsAvailable(context) }
    // Night 3 (SEC3): the PIN's encrypted store can't be read any more, so no PIN can be checked. Every try would be
    // "Wrong PIN" and feed the wait; instead the keys rest and the screen points at "Forgot your PIN?".
    val pinLost = vm.lock.pinUnreadable
    val bioNotice = remember { if (biometricsAvailable(context)) vm.biometricNotice else null }
    var bioShown by remember { mutableStateOf(false) }
    var forgotOpen by remember { mutableStateOf(false) }
    // Too many wrong tries: a pause between attempts. Night 2 (N2-L4): the pause is AppLock's, kept on disk with the
    // failure count (security/PinCooldown.kt, the same schedule as iPhone's AppLock.cooldown), so closing and
    // reopening Hey no longer skips it. It used to be a delay in this screen's state, which a restart reset to zero.
    var misses by remember { mutableIntStateOf(0) }
    var lastWasMiss by remember { mutableStateOf(false) }
    val waitMs = pinWaitMs(vm, misses)
    val cooling = waitMs > 0

    fun tryPin() {
        if (cooling || pinLost) return
        if (vm.unlockWithPin(pin)) return
        haptics.perform(HeyHaptic.Reject)
        pin = ""
        misses++ // also shakes the dots (PinShell's shakes)
        lastWasMiss = true
        error = "Wrong PIN."
    }

    fun askBiometric() {
        showBiometricPrompt(context, onSuccess = { vm.unlocked() }, onFallback = {})
    }

    LaunchedEffect(Unit) {
        if (canBio && !bioShown) {
            bioShown = true
            askBiometric()
        }
    }

    PinShell(
        title = "Enter your PIN",
        subtitle = null,
        pin = pin,
        // The iPhone's words (PinWait); the count ticks on screen, TalkBack hears it once (pinWaitSpoken).
        error = when {
            pinLost -> PIN_LOST
            cooling -> PinWait.message(waitMs, wrong = lastWasMiss)
            else -> error
        },
        // Night 3 (SEC3): why a fingerprint that was recognised still didn't open Hey (toasts aren't drawn over this
        // screen). A wrong PIN or a wait, said in the same line, comes first.
        // Before any attempt, vm.biometricNotice says why fingerprint / face is off right now (e.g. the phone's
        // fingerprints changed), only when this phone can do biometrics at all.
        hint = vm.lockNotice ?: bioNotice,
        errorSpoken = pinWaitSpoken(vm, misses, cooling, lastWasMiss),
        onDigit = {
            if (!cooling && pin.length < PIN_MAX) {
                pin += it
                error = null
                if (pin.length == PIN_MAX) tryPin()
            }
        },
        onDelete = { pin = pin.dropLast(1) },
        primary = "Unlock",
        primaryEnabled = pin.length >= PIN_MIN && !cooling && !pinLost,
        onPrimary = { tryPin() },
        onBiometric = if (canBio) ({ askBiometric() }) else null,
        footer = "Forgot your PIN?",
        onFooter = { forgotOpen = true },
        // Night 3 (as on iPhone): during a wait the keys look as unavailable as they are — they used to look
        // tappable and do nothing.
        keysEnabled = !cooling && !pinLost,
        shakes = misses,
    )
    // Night 2: there was no way out of a forgotten PIN at all — not even the truth about what to do. Same words as
    // iPhone (LockViews.swift).
    if (forgotOpen) {
        AlertDialog(
            onDismissRequest = { forgotOpen = false },
            containerColor = HeyColors.Surface,
            shape = RoundedCornerShape(20.dp),
            title = { Text("Forgot your PIN?", fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = HeyColors.Ink) },
            text = {
                Text(
                    "Hey keeps only a scrambled form of your PIN, on this phone, so it can't be shown or sent to you, not by Hey and not by your server.\n\n" +
                        "The way back is to delete Hey, install it again and sign in with your phone number. Your account, your profile and your connections come back. " +
                        "Your older messages don't: they were sealed to the keys on this phone, and a new install has new keys.",
                    fontFamily = Body, fontSize = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp,
                    modifier = Modifier.verticalScroll(rememberScrollState()),
                )
            },
            confirmButton = {
                TextButton(onClick = { forgotOpen = false }) { Text("OK", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Cobalt) }
            },
        )
    }
}

/** Ink full-screen PIN pad shared by "choose a PIN" and "unlock". */
@Composable
private fun PinShell(
    title: String,
    subtitle: String?,
    pin: String,
    error: String?,
    onDigit: (Char) -> Unit,
    onDelete: () -> Unit,
    primary: String,
    primaryEnabled: Boolean,
    onPrimary: () -> Unit,
    onBiometric: (() -> Unit)? = null,
    /** What TalkBack says for [error] when it differs from the drawn text (a ticking count is said once). */
    errorSpoken: String? = null,
    /** A quiet text link under the main button ("Forgot your PIN?", "Start over"). */
    footer: String? = null,
    onFooter: () -> Unit = {},
    /** Night 3: how many dots — the second entry of a new PIN shows as many as the first PIN has. */
    dotCount: Int = PIN_MAX,
    /** Night 3: false while a wrong-PIN wait runs — the keys dim and don't respond. */
    keysEnabled: Boolean = true,
    /** Night 3: a neutral line under the dots when there is no error (the easy-PIN nudge). Brass, not alert red. */
    hint: String? = null,
    /** Night 3: each new value shakes the dots once (a wrong or mismatched PIN). */
    shakes: Int = 0,
    /** Night 3: the main button's haptic (Save PIN: Confirm). */
    primaryHaptic: HeyHaptic? = null,
) {
    // Night 3 (SEC3 Low, tapjacking on Android 8–11): while a PIN pad is up, touches that come through another
    // app's overlay are dropped, so a see-through window can't trick taps onto the keys or Unlock / Save PIN.
    // Android 12+ blocks untrusted overlays itself. Restored when the pad goes away.
    val window = LocalView.current
    DisposableEffect(window) {
        val before = window.filterTouchesWhenObscured
        window.filterTouchesWhenObscured = true
        onDispose { window.filterTouchesWhenObscured = before }
    }
    Box(Modifier.fillMaxSize().background(HeyColors.Ink)) {
        // Quiet, sparse and touch-free so it never competes with the PIN pad.
        CipherField(Modifier.matchParentSize(), preset = CipherPreset.Full, density = 0.45f, interactive = false)
        // 8.1 (first screenshots from a real emulator): the falling digits ran straight through the title and
        // subtitle ("open 0 Hey"). The top of the screen now fades to solid Ink behind the text; the keys are
        // opaque circles and need no scrim.
        Box(
            Modifier.fillMaxWidth().fillMaxHeight(0.42f).background(
                Brush.verticalGradient(0f to HeyColors.Ink, 0.75f to HeyColors.Ink.copy(alpha = 0.92f), 1f to Color.Transparent)
            )
        )
        Column(
            Modifier
                .fillMaxSize()
                .statusBarsPadding()
                .navigationBarsPadding()
                .padding(horizontal = 24.dp, vertical = 16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            // 8.1: on a 640 dp-tall screen the primary button was cut off, and at 1.3x text it was gone entirely —
            // a person with larger text could not get past the first screen. Now the header and keypad share the
            // space above the button and scroll if they must; the button is pinned and always on screen; and keys
            // shrink on short screens (never below 56 dp, above the 48 dp touch-target minimum).
            BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
                val key = when {
                    maxHeight < 480.dp -> 56.dp
                    maxHeight < 560.dp -> 64.dp
                    else -> 72.dp
                }
                val gap = if (key < 72.dp) 8.dp else 12.dp
                Column(
                    Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).heightIn(min = maxHeight),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Spacer(Modifier.height(if (key < 72.dp) 4.dp else 16.dp))
                        Logo(if (key < 72.dp) 40.dp else 48.dp, light = true)
                        Spacer(Modifier.height(if (key < 72.dp) 12.dp else 20.dp))
                        T(
                            title, Modifier.semantics { heading() },
                            size = HeyType.Hero, weight = FontWeight.Bold, family = Display, color = HeyColors.White,
                            align = TextAlign.Center, letterSpacing = (-0.3).sp,
                        )
                        if (subtitle != null) {
                            T(subtitle, Modifier.padding(top = 8.dp), size = 14.sp, color = HeyColors.OnDarkMuted, align = TextAlign.Center, lineHeight = 20.sp)
                        }
                        Spacer(Modifier.height(if (key < 72.dp) 18.dp else 28.dp))
                        PinDots(filled = pin.length, error = error != null, count = dotCount, modifier = Modifier.offset(x = shakeOffset(shakes)))
                        // The line under the dots: the error, else the hint, else an empty line that keeps the layout still.
                        T(
                            error ?: hint ?: " ",
                            Modifier.padding(top = 14.dp).then(
                                if (error != null && errorSpoken != null) Modifier.clearAndSetSemantics { contentDescription = errorSpoken; liveRegion = LiveRegionMode.Polite }
                                else Modifier.semantics { liveRegion = LiveRegionMode.Polite }
                            ),
                            size = 14.sp, weight = FontWeight.Medium,
                            color = if (error != null) HeyColors.Alert else HeyColors.BrassBright,
                            align = TextAlign.Center, lineHeight = 19.sp,
                        )
                    }
                    Keypad(
                        onDigit = onDigit, onDelete = onDelete, onClear = { repeat(pin.length) { onDelete() } },
                        onBiometric = onBiometric, key = key, gap = gap,
                        keysEnabled = keysEnabled, canDelete = pin.isNotEmpty() && keysEnabled,
                    )
                }
            }
            Spacer(Modifier.height(16.dp))
            HeyButton(primary, onClick = onPrimary, enabled = primaryEnabled, variant = Variant.WHITE, modifier = Modifier.fillMaxWidth(), haptic = primaryHaptic)
            if (footer != null) {
                // A quiet link, not a second button (as on iPhone). Blue400 on Ink: the cobalt used on white is too dark here.
                Box(
                    Modifier.heightIn(min = 48.dp).clip(RoundedCornerShape(8.dp))
                        .clickable(role = Role.Button, onClick = onFooter).padding(horizontal = 12.dp),
                    contentAlignment = Alignment.Center,
                ) { T(footer, size = 15.sp, weight = FontWeight.Medium, color = HeyColors.Blue400, maxLines = 1) }
            }
        }
    }
}

/**
 * [count] dots (six, or the first PIN's length while confirming): filled white for typed digits, outlined for the
 * rest, red outlines with an error. Night 3: a filled dot grows a little (115 %), as on iPhone, so each press shows.
 */
@Composable
private fun PinDots(filled: Int, error: Boolean, count: Int = PIN_MAX, modifier: Modifier = Modifier) {
    Row(
        modifier.semantics { contentDescription = "$filled of $count digits entered" },
        horizontalArrangement = Arrangement.spacedBy(16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        repeat(count) { i ->
            val on = i < filled
            val grow by animateFloatAsState(if (on) 1.15f else 1f, label = "pin-dot")
            Box(
                Modifier
                    .size(14.dp)
                    .graphicsLayer { scaleX = grow; scaleY = grow }
                    .clip(CircleShape)
                    .background(if (on) HeyColors.White else Color.Transparent)
                    .border(1.5.dp, if (error) HeyColors.Alert else if (on) HeyColors.White else HeyColors.OnDarkMuted, CircleShape)
            )
        }
    }
}

/**
 * 3 × 4 keypad of 72 dp circles. Bottom row: fingerprint (when available) · 0 · delete.
 * Night 3: [keysEnabled] false dims the digits and they don't respond (a wrong-PIN wait); delete dims when there is
 * nothing to delete, and a long press on it clears everything typed.
 */
@Composable
private fun Keypad(
    onDigit: (Char) -> Unit,
    onDelete: () -> Unit,
    onClear: () -> Unit,
    onBiometric: (() -> Unit)?,
    key: Dp = 72.dp,
    gap: Dp = 12.dp,
    keysEnabled: Boolean = true,
    canDelete: Boolean = true,
) {
    val haptics = LocalHapticFeedback.current
    val press: (Char) -> Unit = { d ->
        haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
        onDigit(d)
    }
    Column(verticalArrangement = Arrangement.spacedBy(gap)) {
        Column(
            Modifier.alpha(if (keysEnabled) 1f else 0.4f),
            verticalArrangement = Arrangement.spacedBy(gap),
        ) {
            listOf("123", "456", "789").forEach { row ->
                Row(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                    row.forEach { d -> Key(d, key, enabled = keysEnabled) { press(d) } }
                }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(20.dp), verticalAlignment = Alignment.CenterVertically) {
            if (onBiometric != null) {
                IconBtn(Icons.Outlined.Fingerprint, "Unlock with fingerprint or face", onBiometric, tint = HeyColors.White, size = key)
            } else {
                Spacer(Modifier.size(key))
            }
            Box(Modifier.alpha(if (keysEnabled) 1f else 0.4f)) { Key('0', key, enabled = keysEnabled) { press('0') } }
            DeleteKey(
                size = key,
                enabled = canDelete,
                onDelete = { haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove); onDelete() },
                onClear = { haptics.performHapticFeedback(HapticFeedbackType.LongPress); onClear() },
            )
        }
    }
}

/**
 * One digit. Night 3 (the iPhone's PinKeyStyle): while pressed, the circle goes from Ink Soft to Navy 700 (both
 * existing tokens) and dips to 94 % — the ripple alone was hard to see under a thumb.
 */
@Composable
private fun Key(digit: Char, size: Dp = 72.dp, enabled: Boolean = true, onClick: () -> Unit) {
    val source = remember { MutableInteractionSource() }
    val pressed by source.collectIsPressedAsState()
    val dip by animateFloatAsState(if (pressed) 0.94f else 1f, label = "pin-key")
    Box(
        Modifier
            .size(size)
            .graphicsLayer { scaleX = dip; scaleY = dip }
            .clip(CircleShape)
            .background(if (pressed) HeyColors.Navy700 else HeyColors.Navy800)
            .clickable(interactionSource = source, indication = null, enabled = enabled, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        T(digit.toString(), size = 26.sp, family = Mono, weight = FontWeight.Medium, color = HeyColors.White)
    }
}

/** Delete: one press removes a digit, a long press clears them all. Dimmed (and announced as unavailable) when empty. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun DeleteKey(size: Dp, enabled: Boolean, onDelete: () -> Unit, onClear: () -> Unit) {
    Box(
        Modifier
            .size(size)
            .clip(CircleShape)
            .alpha(if (enabled) 1f else 0.35f)
            .combinedClickable(
                enabled = enabled,
                role = Role.Button,
                onLongClickLabel = "Clear all digits",
                onLongClick = onClear,
                onClick = onDelete,
            )
            .semantics { contentDescription = "Delete" },
        contentAlignment = Alignment.Center,
    ) {
        Icon(Icons.AutoMirrored.Outlined.Backspace, contentDescription = null, tint = HeyColors.White, modifier = Modifier.size(24.dp))
    }
}

// ---- the PIN cool-down, for every screen that asks for the PIN ---------------------------------------------

/**
 * Night 2 (N2-L4): milliseconds left of AppLock's cool-down (security/PinCooldown.kt — kept on disk, so closing Hey
 * doesn't skip it), refreshed about once a second while it runs. Read when the screen opens, so a PIN screen opened
 * during a wait says so at once. Pass a counter that goes up after each wrong PIN as [misses] to restart the clock.
 * Lock screen, Change PIN, Delete account (Profile.kt) and Wipe now (Safety.kt) all use it.
 */
@Composable
internal fun pinWaitMs(vm: HeyViewModel, misses: Int): Long {
    var ms by remember { mutableLongStateOf(vm.lock.cooldownRemainingMs()) }
    LaunchedEffect(misses) {
        while (true) {
            val left = vm.lock.cooldownRemainingMs()
            ms = left
            if (left <= 0L) break
            val toNextSecond = left % 1000L
            delay(if (toNextSecond > 10L) toNextSecond else 1000L) // wake as the shown second changes, as on iPhone
        }
    }
    return ms
}

/**
 * The wait message as a screen reader should hear it: worked out once when a wait starts (or the screen opens in
 * one), not every second — the line is a live region, and TalkBack would otherwise read the count out each tick.
 */
@Composable
internal fun pinWaitSpoken(vm: HeyViewModel, misses: Int, cooling: Boolean, wrong: Boolean): String? =
    remember(misses, cooling) { if (cooling) PinWait.message(vm.lock.cooldownRemainingMs(), wrong) else null }

/** The wait line under a PIN field in a sheet or dialog (Change PIN, Delete account, Wipe now). */
@Composable
internal fun PinWaitLine(vm: HeyViewModel, misses: Int, waitMs: Long, wrong: Boolean) {
    if (waitMs <= 0L) return
    val spoken = pinWaitSpoken(vm, misses, true, wrong) ?: return
    T(
        PinWait.message(waitMs, wrong),
        Modifier.clearAndSetSemantics { contentDescription = spoken; liveRegion = LiveRegionMode.Polite },
        size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Danger,
    )
}

// ---- Settings > App lock --------------------------------------------------------------------

private val LOCK_AFTER = listOf(
    "Immediately" to 0,
    "After 1 minute" to 60,
    "After 5 minutes" to 300,
    "After 30 minutes" to 1800,
)

@Composable
fun LockSettingsScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    val context = LocalContext.current
    val canBio = remember { biometricsAvailable(context) }
    var bio by remember { mutableStateOf(vm.lock.biometrics) }
    var after by remember { mutableIntStateOf(vm.lock.lockAfterSeconds) }
    var changing by remember { mutableStateOf(false) }
    var newPin by remember { mutableStateOf("") }
    var again by remember { mutableStateOf("") }
    var sheetError by remember { mutableStateOf<String?>(null) }
    // Night 2: the current PIN first, as on iPhone (Current PIN → new PIN → again). Anyone holding the unlocked phone
    // could set a PIN of their own and lock its owner out. Wrong guesses here count towards the same cool-down.
    var current by remember { mutableStateOf("") }
    var misses by remember { mutableIntStateOf(0) }
    var lastWasMiss by remember { mutableStateOf(false) }
    val waitMs = pinWaitMs(vm, misses)

    fun closeSheet() {
        changing = false
        current = ""
        newPin = ""
        again = ""
        sheetError = null
    }

    fun savePin() {
        when {
            waitMs > 0L -> Unit // the wait line says why
            newPin.length < PIN_MIN -> sheetError = "Use at least $PIN_MIN digits."
            newPin != again -> sheetError = "The PINs don't match."
            !vm.lock.checkPin(current) -> {
                current = ""
                misses++
                lastWasMiss = true
                sheetError = if (vm.lock.cooldownRemainingMs() > 0L) null else "That isn't your current PIN."
            }
            else -> {
                vm.changePin(newPin)
                closeSheet()
            }
        }
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("App lock", onBack = { vm.back() })
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).navigationBarsPadding()) {
                SwitchRow(
                    icon = Icons.Outlined.Fingerprint,
                    title = "Fingerprint / face unlock",
                    subtitle = if (canBio) null else "Not set up on this phone. Add a fingerprint or face in the Settings app.",
                    checked = bio && canBio,
                    enabled = canBio,
                ) { on ->
                    bio = on
                    vm.lock.biometrics = on
                }

                SectionHeader("Lock after")
                Column(Modifier.selectableGroup()) {
                    LOCK_AFTER.forEach { (label, secs) ->
                        RadioRow(label, selected = after == secs) {
                            after = secs
                            vm.lock.lockAfterSeconds = secs
                        }
                    }
                }

                Spacer(Modifier.height(12.dp))
                SettingsRow(Icons.Outlined.Lock, "Change PIN", onClick = { changing = true })
                Spacer(Modifier.height(24.dp))
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }

    if (changing) {
        HeySheet(onDismiss = { closeSheet() }, title = "Change PIN") {
            Column(
                Modifier.fillMaxWidth().imePadding().padding(start = 24.dp, end = 24.dp, top = 4.dp, bottom = 8.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                PinField("Current PIN", current, ImeAction.Next) { current = it; sheetError = null }
                PinField("New PIN", newPin, ImeAction.Next) { newPin = it; sheetError = null }
                PinField("New PIN again", again, ImeAction.Done) { again = it; sheetError = null }
                PinWaitLine(vm, misses, waitMs, wrong = lastWasMiss)
                val e = sheetError
                if (e != null) {
                    T(e, Modifier.semantics { liveRegion = LiveRegionMode.Polite }, size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Danger)
                }
                HeyButton(
                    "Save",
                    onClick = { savePin() },
                    enabled = current.length >= PIN_MIN && newPin.length >= PIN_MIN && again.length >= PIN_MIN && waitMs <= 0L,
                    modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                )
            }
        }
    }
}

/** A Material radio row aligned with SettingsRow text (24 dp control + 20 dp gap). The whole row selects. */
@Composable
private fun RadioRow(label: String, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .selectable(selected = selected, role = Role.RadioButton, onClick = onClick)
            .heightIn(min = 56.dp)
            .padding(horizontal = HeySpace.Gutter),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(20.dp),
    ) {
        RadioButton(
            selected = selected,
            onClick = null,
            colors = RadioButtonDefaults.colors(selectedColor = HeyColors.Cobalt, unselectedColor = HeyColors.Slate),
        )
        T(label, size = HeyType.Body, color = HeyColors.Ink)
    }
}

@Composable
private fun PinField(label: String, value: String, imeAction: ImeAction, onChange: (String) -> Unit) {
    OutlinedTextField(
        value = value,
        onValueChange = { v -> onChange(v.filter { it.isDigit() }.take(PIN_MAX)) },
        label = { T(label, size = 14.sp, color = HeyColors.Slate) },
        singleLine = true,
        textStyle = fieldText.copy(fontFamily = Mono, letterSpacing = 4.sp),
        shape = RoundedCornerShape(14.dp),
        colors = heyFieldColors(),
        visualTransformation = PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword, imeAction = imeAction),
        modifier = Modifier.fillMaxWidth(),
    )
}
