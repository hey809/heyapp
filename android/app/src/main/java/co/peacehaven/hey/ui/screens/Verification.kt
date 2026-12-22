package co.peacehaven.hey.ui.screens

import android.Manifest
import android.graphics.BitmapFactory
import android.os.SystemClock
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.ImageCapture
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.GenericShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Badge
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Face
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.HourglassEmpty
import androidx.compose.material.icons.outlined.PriorityHigh
import androidx.compose.material.icons.outlined.Warning
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.geometry.RoundRect
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathFillType
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.Stage
import co.peacehaven.hey.net.ApiError
import co.peacehaven.hey.net.AuthIntent
import co.peacehaven.hey.net.Dob
import co.peacehaven.hey.net.DocType
import co.peacehaven.hey.net.FaceFrame
import co.peacehaven.hey.net.IdAction
import co.peacehaven.hey.net.IdResult
import co.peacehaven.hey.net.RecoverOut
import co.peacehaven.hey.net.Recovery
import co.peacehaven.hey.net.idActions
import co.peacehaven.hey.net.idHint
import co.peacehaven.hey.net.longDate
import co.peacehaven.hey.net.needsDifferentId
import co.peacehaven.hey.net.needsDob
import co.peacehaven.hey.ui.CameraPreview
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.hasCameraPermission
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.verify.Challenge
import co.peacehaven.hey.verify.FaceCapture
import co.peacehaven.hey.verify.FrameMath
import co.peacehaven.hey.verify.takeCardPhoto
import co.peacehaven.hey.verify.IdAnalyzer
import co.peacehaven.hey.verify.Jpeg
import co.peacehaven.hey.verify.IdFrameGate
import co.peacehaven.hey.verify.NodGuide
import java.time.LocalDate
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/*
 * Face + ID verification (6.0). The phone collects consent and photos; the SERVER checks liveness, the face, the ID
 * and the name, and is the only one that can give the verified seal (prod/VERIFY-CONTRACT.md). Photos stay in memory
 * until they are uploaded and are never written to the phone's storage.
 *
 *   FaceVerifyFlow   consent → guided challenge (front camera, each pose confirmed live by the server) → upload → result
 *   IdVerifyFlow     ID type → front (→ back) with the card frame, auto-capture when sharp → upload → result
 *   VerificationScreen   Settings → Verification: status, retry, what is stored
 *   FaceGateScreen   "Verify face each time" chats: a live check against the stored face (POST /api/verify/face/check)
 */

private const val RATE_LIMITED = 429

/** What to show for a failed call. */
private fun problemOf(e: Throwable): String = (e as? ApiError)?.message ?: "Something went wrong. Try again."

/**
 * "Step 1 of 2 · Optional" when the face or ID check is part of creating an account, and null everywhere else: reached from
 * Settings → Verification there is no sequence to count, and for a login what still has to be done depends on the
 * account, so a number there could be wrong. A wrong count is worse than none.
 *
 * The ORDER comes from [Stage], so it cannot drift away from the real flow; only the total is written out here.
 * `ui/screens/SignIn.kt` holds the same rule for steps 1–3 (`Onboarding`) and would be the natural home for this
 * one too, but the type-check harness replaces that file with a stub, so this file cannot reference it. See
 * DESIGN.md → "The step counter".
 */
private fun onboardingStep(stage: Stage, intent: AuthIntent?): String? {
    if (intent != AuthIntent.SIGNUP) return null
    return when (stage) {
        // Night 2: as on iPhone — the optional checks are counted on their own (was "Step 4 of 5" / "Step 5 of 5").
        Stage.FACE -> "Step 1 of 2 · Optional"
        Stage.ID -> "Step 2 of 2 · Optional"
        else -> null
    }
}

/** The step caption above an onboarding headline. Draws nothing when the step is not known. */
@Composable
private fun StepCaption(step: String?) {
    if (step == null) return
    T(
        step,
        size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Slate,
        align = TextAlign.Center, letterSpacing = 0.4.sp,
    )
    Spacer(Modifier.height(4.dp))
}

// =====================================================================================================
// Consent
// =====================================================================================================

/** Plain-language biometric consent. Nothing is captured or uploaded before "I agree". */
@Composable
private fun ConsentScreen(busy: Boolean, problem: String?, onBack: () -> Unit, onAgree: () -> Unit, onNotNow: () -> Unit, step: String? = null) {
    StatusBarIcons(darkIcons = true)
    Column(Modifier.fillMaxSize().background(HeyColors.Surface).navigationBarsPadding()) {
        BackRow(onBack = onBack)
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp),
        ) {
            if (step != null) {
                T(step, size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Slate, letterSpacing = 0.4.sp)
            }
            OnbHero("Before we check your face")
            ConsentPoint(
                Icons.Outlined.Face,
                "What Hey collects",
                "A few photos of your face while you follow the prompts on screen. In the next step, a photo of your ID.",
            )
            ConsentPoint(
                Icons.Outlined.Delete,
                "Photos are deleted after the check",
                "Your face photos and ID photos are deleted as soon as the check is done. Only if a person at Hey has to look at your ID, its photos are kept encrypted for up to 7 days, then deleted.",
            )
            ConsentPoint(
                Icons.Outlined.Lock,
                "An encrypted face template is kept",
                "It is a set of numbers that describes your face, not a photo. Hey uses it to check that it's you again, for example when you sign in on a new phone.",
            )
            ConsentPoint(
                Icons.Outlined.Badge,
                "What else is kept",
                "The name on your ID, the type of ID, its country and expiry, its last four characters, and the result. Never your full ID number.",
            )
            ConsentPoint(
                Icons.Outlined.Check,
                "Deleted with your account",
                "When you delete your account, the face template and everything above are deleted too.",
            )
            T(
                "The checks run on Hey's own server. Your photos are not sent to any other company.",
                size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 20.sp,
            )
            FieldError(problem)
            Spacer(Modifier.height(4.dp))
        }
        Column(
            Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 8.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            // Night 3 (AU1's HeyButton loading): the label stays "I agree" while it is recorded; a spinner shows it's working.
            HeyButton("I agree", onClick = onAgree, loading = busy, modifier = Modifier.fillMaxWidth())
            HeyButton("Not now", onClick = onNotNow, variant = Variant.GHOST, enabled = !busy, modifier = Modifier.fillMaxWidth())
            Footnote("By tapping I agree, you allow Hey to use your face data to verify your identity.")
        }
    }
}

/**
 * One promise on the consent page. Night 3: with a small icon in a Ground circle, so the five points can be scanned
 * by their titles before reading — the page is long, and every word of it is checked (docs/trust/CLAIMS-CHECK.md),
 * so it got easier to read rather than shorter. The icon is decoration for TalkBack.
 */
@Composable
private fun ConsentPoint(icon: ImageVector, title: String, body: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(14.dp)) {
        Box(Modifier.size(36.dp).clip(CircleShape).background(HeyColors.Ground), contentAlignment = Alignment.Center) {
            Icon(icon, contentDescription = null, tint = HeyColors.Ink, modifier = Modifier.size(20.dp))
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            T(title, Modifier.semantics { heading() }, size = HeyType.Body, weight = FontWeight.SemiBold, color = HeyColors.Ink)
            T(body, size = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp)
        }
    }
}

// =====================================================================================================
// The live challenge (shared by the face check and the face gate)
// =====================================================================================================

private val OvalShape = GenericShape { size, _ -> addOval(Rect(0f, 0f, size.width, size.height)) }

/** A step may take this long before the app says "Let's try that again" and asks for a new session. */
private const val STEP_TIMEOUT_MS = 30_000L

/**
 * From this many seconds left, the step says so and offers "I need more time" (ACCESSIBILITY.md shared item 2).
 * 20, not 10: WCAG 2.2.1 asks for a warning with at least 20 seconds to act on it. Before this the step simply ran
 * out with no warning, and someone with a tremor, limited neck movement or following the prompt by ear was sent back
 * to the start. "I need more time" restarts this step's clock and can be used again; the server's session is the
 * real bound on a liveness check, and its lifetime is the backend's to set.
 */
private const val STEP_WARN_SECONDS = 20

/** About 3–4 pose frames a second, one in flight at a time. */
private const val POSE_INTERVAL_MS = 280L

/**
 * Day 4: the nod step's pace. Frames go continuously, 3 to 4 a second, one in flight, and none is chosen or dropped
 * by the head's angle on the phone: the server measures the pitch itself and takes a nod either way first
 * (D5 contract, docs/VERIFY-CONTRACT.md "Day 4" B).
 */
private const val NOD_INTERVAL_MS = 280L

/** At most this many accepted frames are uploaded per step (16 in all). */
private const val KEEP_PER_STEP = 4

/**
 * The guided challenge (6.0.1): the camera in an oval, the prompt for the step the SERVER is on, and the server's hint.
 * Nothing here runs on a timer: small frames go to POST /api/verify/face/pose one at a time; the ring moves only with
 * the server's `progress`, the step changes only when the server says `next`, and the full-size twin of every frame the
 * server answered `ok` for is kept and handed to [onCaptured] once the server says `done`.
 * [onTimeout]: a step (named) wasn't completed in 30 s. [onProblem]: the server refused (expired session, limit) or is unreachable.
 */
@Composable
private fun FaceChallengeView(
    vm: HeyViewModel,
    sessionId: String,
    steps: List<String>,
    onCaptured: (List<FaceFrame>) -> Unit,
    onTimeout: (String?) -> Unit,
    onProblem: (Throwable) -> Unit,
    onCameraFailed: () -> Unit,
) {
    val capture = remember { FaceCapture() }
    // Day 4: the nod step's words, tilt meter and gentle tips (the server still decides; verify/NodGuide.kt).
    val nod = remember { NodGuide() }
    var nodTick by remember { mutableIntStateOf(0) }
    var nowMs by remember { mutableStateOf(0L) }
    val haptics = LocalHapticFeedback.current
    val done by rememberUpdatedState(onCaptured)
    val timedOut by rememberUpdatedState(onTimeout)
    val failed by rememberUpdatedState(onProblem)
    var ready by remember { mutableStateOf(false) }
    var step by remember { mutableStateOf(steps.firstOrNull()) }
    var progress by remember { mutableFloatStateOf(0f) }
    var hint by remember { mutableStateOf<String?>(null) }
    var finished by remember { mutableStateOf(false) }
    // When the current step began. State, not a local of the loop below, so the screen can show the time left and
    // "I need more time" can move it; the loop reads it fresh on every pass, so a reset takes effect at once.
    var stepStarted by remember { mutableStateOf(0L) }
    var secondsLeft by remember { mutableIntStateOf((STEP_TIMEOUT_MS / 1000).toInt()) }

    LaunchedEffect(ready) {
        if (!ready) return@LaunchedEffect
        val kept = HashMap<String, ArrayList<ByteArray>>()
        stepStarted = SystemClock.elapsedRealtime()
        var misses = 0
        while (true) {
            val current = step ?: break
            if (SystemClock.elapsedRealtime() - stepStarted > STEP_TIMEOUT_MS) { timedOut(current); return@LaunchedEffect }
            val sentAt = SystemClock.elapsedRealtime()
            // The camera gives the next frame; if it stalls, the step timeout above ends the wait.
            val shot = withTimeoutOrNull(3000) { capture.next() } ?: continue
            val r = try {
                vm.facePose(sessionId, current, shot.small)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val api = e as? ApiError
                when {
                    // The server is on another step: show that one.
                    api?.code == 409 && api.next != null -> {
                        if (api.next != current) { step = api.next; progress = 0f; hint = null; stepStarted = SystemClock.elapsedRealtime() }
                        delay(200)
                        continue
                    }
                    // No answer (network blip): try the next frame; give up after a few in a row.
                    api != null && api.code == 0 && ++misses < 6 -> { delay(400); continue }
                    else -> { failed(e); return@LaunchedEffect }
                }
            }
            misses = 0
            if (r.ok) {
                val list = kept.getOrPut(current) { ArrayList() }
                // Keep the first accepted frame and the latest ones (a nod: the dip and the way back).
                if (list.size >= KEEP_PER_STEP) list.removeAt(1)
                list.add(shot.full)
            }
            hint = r.hint?.takeIf { it.isNotBlank() }
            progress = r.progress.toFloat().coerceIn(0f, 1f)
            if (current == "nod") {
                nod.feed(face = r.face, progress = r.progress, pitchDeg = r.pitch, done = r.done || (r.next != null && r.next != current), nowMs = SystemClock.elapsedRealtime())
                nodTick++
            }
            if (r.done) {
                haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                finished = true
                progress = 1f
                hint = null
                done(steps.flatMap { s -> kept[s].orEmpty().map { FaceFrame(s, it) } }.take(16))
                return@LaunchedEffect
            }
            val next = r.next
            if (next != null && next != current) {
                haptics.performHapticFeedback(HapticFeedbackType.LongPress) // a tick: step complete
                step = next
                progress = 0f
                hint = null
                stepStarted = SystemClock.elapsedRealtime()
            }
            val wait = (if (current == "nod") NOD_INTERVAL_MS else POSE_INTERVAL_MS) - (SystemClock.elapsedRealtime() - sentAt)
            if (wait > 0) delay(wait)
        }
    }

    // A fresh nod guide each time the nod step comes up (first time, or after the server moved there).
    LaunchedEffect(step) { if (step == "nod") { nod.reset(SystemClock.elapsedRealtime()); nodTick++ } }

    // The time left in this step, from the same clock the loop above enforces.
    LaunchedEffect(ready, finished) {
        while (ready && !finished) {
            nowMs = SystemClock.elapsedRealtime()
            if (stepStarted > 0L) {
                val used = SystemClock.elapsedRealtime() - stepStarted
                secondsLeft = ((STEP_TIMEOUT_MS - used + 999) / 1000).toInt().coerceAtLeast(0)
            }
            delay(250)
        }
    }

    val shown = step
    val index = steps.indexOf(shown).coerceAtLeast(0)
    // Both parts come from the server: which step it is on, and how far through it.
    val overall = if (finished) 1f else if (steps.isEmpty()) 0f else ((index + progress) / steps.size).coerceIn(0f, 1f)

    val nodding = ready && !finished && shown == "nod"
    @Suppress("UNUSED_VARIABLE") val nodSeen = nodTick // recompose when the nod guide has news
    Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
      Row(verticalAlignment = Alignment.CenterVertically) {
        // The same width on both sides of the oval, so it stays centred; the right one is the nod's tilt meter.
        Spacer(Modifier.width(28.dp))
        Box(Modifier.size(width = 236.dp, height = 304.dp), contentAlignment = Alignment.Center) {
            Box(
                Modifier.size(width = 216.dp, height = 284.dp).clip(OvalShape).background(HeyColors.Ground),
                contentAlignment = Alignment.Center,
            ) {
                CameraPreview(
                    modifier = Modifier.fillMaxSize(),
                    front = true,
                    onReady = { ready = true },
                    onError = onCameraFailed,
                    onFrame = { image -> capture.analyze(image) },
                    analysisSize = android.util.Size(960, 720),
                )
            }
            Canvas(Modifier.fillMaxSize()) {
                val stroke = 5.dp.toPx()
                val topLeft = Offset(stroke / 2f, stroke / 2f)
                val arcSize = Size(size.width - stroke, size.height - stroke)
                drawArc(
                    color = HeyColors.LineStrong, startAngle = 0f, sweepAngle = 360f, useCenter = false,
                    topLeft = topLeft, size = arcSize, style = Stroke(width = stroke),
                )
                if (overall > 0f) {
                    drawArc(
                        color = HeyColors.Cobalt, startAngle = -90f, sweepAngle = 360f * overall, useCenter = false,
                        topLeft = topLeft, size = arcSize, style = Stroke(width = stroke, cap = StrokeCap.Round),
                    )
                }
            }
        }
        Box(Modifier.width(28.dp).height(200.dp), contentAlignment = Alignment.Center) {
            if (nodding) NodMeter(nod.meter(), nod.phase, Modifier.width(14.dp).height(200.dp))
        }
      }
        Spacer(Modifier.height(20.dp))
        Column(
            Modifier.semantics { liveRegion = LiveRegionMode.Polite },
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            T(
                when {
                    !ready -> "Starting the camera…"
                    finished || shown == null -> "Done"
                    shown == "nod" -> nod.prompt()
                    else -> Challenge.prompt(shown)
                },
                size = 22.sp, weight = FontWeight.SemiBold, color = HeyColors.Ink, align = TextAlign.Center,
            )
            val tip = if (!ready || finished) null else if (shown == "nod") nod.tip(hint, nowMs) else hint
            // One line is always reserved, so the prompt doesn't jump when a hint comes and goes.
            T(
                tip ?: if (ready && !finished && shown != null) "Step ${index + 1} of ${steps.size}" else "",
                size = 15.sp, weight = if (tip != null) FontWeight.SemiBold else FontWeight.Normal,
                // The nod's own guidance is an instruction, not a warning: only the server's problems are in Warn.
                color = if (tip != null && (shown != "nod" || tip == hint)) HeyColors.Warn else HeyColors.Slate, align = TextAlign.Center,
            )
        }
        // A warning with time to act on it, and one tap for more time (STEP_WARN_SECONDS). The space is reserved
        // so nothing jumps when it appears. Outside the live region above on purpose: the number ticks every second,
        // so for TalkBack it carries a FIXED description — announced once when it appears, not once a second.
        Box(Modifier.fillMaxWidth().heightIn(min = 96.dp).padding(top = 12.dp), contentAlignment = Alignment.TopCenter) {
            if (ready && !finished && shown != null && secondsLeft in 1..STEP_WARN_SECONDS) {
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    T(
                        if (secondsLeft == 1) "1 second left for this step" else "$secondsLeft seconds left for this step",
                        Modifier.semantics {
                            contentDescription = "Time is running out for this step"
                            liveRegion = LiveRegionMode.Polite
                        },
                        size = 14.sp, color = HeyColors.Slate, align = TextAlign.Center,
                    )
                    HeyButton(
                        "I need more time",
                        onClick = { stepStarted = SystemClock.elapsedRealtime() },
                        variant = Variant.OUTLINE,
                        small = true,
                    )
                }
            }
        }
    }
}

/**
 * Day 4: the nod step's tilt meter beside the oval: a track, a mark at "level" (the middle), and a dot that follows
 * the chin (down = lower). The dot is Cobalt once the first half is done.
 */
@Composable
private fun NodMeter(value: Float, phase: NodGuide.Phase, modifier: Modifier = Modifier) {
    Canvas(modifier.semantics { contentDescription = if (phase == NodGuide.Phase.FIRST) "Head tilt: lower your chin" else "Head tilt: back to level" }) {
        val cx = size.width / 2f
        val r = size.width / 2f
        val top = r
        val bottom = size.height - r
        drawLine(HeyColors.LineStrong, Offset(cx, top), Offset(cx, bottom), strokeWidth = 4.dp.toPx(), cap = StrokeCap.Round)
        val mid = (top + bottom) / 2f
        drawLine(HeyColors.Slate, Offset(0f, mid), Offset(size.width, mid), strokeWidth = 2.dp.toPx(), cap = StrokeCap.Round)
        val y = mid + value.coerceIn(-1f, 1f) * (bottom - top) / 2f
        drawCircle(if (phase == NodGuide.Phase.FIRST) HeyColors.Slate else HeyColors.Cobalt, radius = r, center = Offset(cx, y))
    }
}

/** Day 4: what the problem page says after a step ran out of time; the nod gets its own, gentler words. */
internal fun stepTimeoutText(step: String?): String = when (step) {
    "nod" -> "The nod wasn't picked up. Look at the screen, slowly lower your chin a little, then bring it back. Small moves are fine."
    else -> "Follow each prompt until the ring moves on. There's no rush."
}

/** A round status mark for results: check, hourglass or exclamation. */
@Composable
private fun ResultMark(icon: ImageVector, color: Color, label: String) {
    Box(Modifier.size(88.dp).clip(CircleShape).background(color), contentAlignment = Alignment.Center) {
        Icon(icon, contentDescription = label, tint = HeyColors.White, modifier = Modifier.size(44.dp))
    }
}

/** The white page used by the face screens: back arrow, headline, one line under it, content, buttons at the bottom. */
@Composable
private fun FacePage(
    title: String,
    subtitle: String?,
    onBack: () -> Unit,
    toast: String?,
    buttons: @Composable () -> Unit,
    step: String? = null,
    content: @Composable () -> Unit,
) {
    StatusBarIcons(darkIcons = true)
    Column(Modifier.fillMaxSize().background(HeyColors.Surface).navigationBarsPadding()) {
        BackRow(onBack = onBack)
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            StepCaption(step)
            OnbHero(title, align = TextAlign.Center)
            if (subtitle != null) {
                Spacer(Modifier.height(8.dp))
                T(subtitle, size = 15.sp, color = HeyColors.Slate, align = TextAlign.Center, lineHeight = 21.sp)
            }
            Spacer(Modifier.height(28.dp))
            content()
            Spacer(Modifier.height(16.dp))
        }
        Column(
            Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = 8.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Toast(toast)
            buttons()
        }
    }
}

/** Camera permission for a face screen: returns true when the camera may be used; shows nothing itself. */
@Composable
private fun rememberCameraAccess(): CameraAccess {
    val context = LocalContext.current
    var granted by remember { mutableStateOf(context.hasCameraPermission()) }
    var denied by remember { mutableStateOf(false) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        granted = ok
        denied = !ok
    }
    return CameraAccess(granted, denied) { launcher.launch(Manifest.permission.CAMERA) }
}

private class CameraAccess(val granted: Boolean, val denied: Boolean, val ask: () -> Unit)

// =====================================================================================================
// Face check: consent → challenge → upload → result
// =====================================================================================================

private enum class FacePhase { LOADING, CONSENT, READY, CHALLENGE, UPLOADING, PASSED, PROBLEM }

/**
 * The face check. [onPassed] runs from the button on the "passed" page ([passedLabel]); [onLater] is "Verify later" /
 * "Not now". [redo]: start a new check even when the face is already verified (Settings → Verification).
 */
@Composable
fun FaceVerifyFlow(
    vm: HeyViewModel,
    onBack: () -> Unit,
    onPassed: () -> Unit,
    onLater: () -> Unit,
    passedLabel: String = "Continue",
    laterLabel: String = "Verify later",
    redo: Boolean = false,
) {
    val scope = rememberCoroutineScope()
    val camera = rememberCameraAccess()
    var phase by remember { mutableStateOf(FacePhase.LOADING) }
    var busy by remember { mutableStateOf(false) }
    var problem by remember { mutableStateOf<String?>(null) }
    /** False after a rate limit: no more tries today. */
    var canRetry by remember { mutableStateOf(true) }
    var problemTitle by remember { mutableStateOf<String?>(null) }
    var cameraFailed by remember { mutableStateOf(false) }
    var sessionId by remember { mutableStateOf("") }
    var steps by remember { mutableStateOf<List<String>>(emptyList()) }
    var run by remember { mutableIntStateOf(0) }

    BackHandler { if (phase != FacePhase.UPLOADING) onBack() }

    fun fail(e: Throwable) {
        problemTitle = null
        problem = problemOf(e)
        canRetry = (e as? ApiError)?.code != RATE_LIMITED
        phase = FacePhase.PROBLEM
    }

    /** A step wasn't completed in 30 s: a new session (POST /face/start) on "Try again". */
    fun stepTimedOut(step: String? = null) {
        problemTitle = "Let's try that again"
        problem = stepTimeoutText(step)
        canRetry = true
        phase = FacePhase.PROBLEM
    }

    LaunchedEffect(Unit) {
        // Consent already given (an earlier try)? Face already verified (came back from the ID step)?
        val status = try {
            vm.loadVerifyStatus()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            null // the consent page is shown; a real problem shows up on "I agree"
        }
        phase = when {
            status == null || !status.consented -> FacePhase.CONSENT
            status.face == "passed" && !redo -> FacePhase.PASSED
            else -> FacePhase.READY
        }
    }

    fun start() {
        if (busy) return
        busy = true
        problem = null
        scope.launch {
            try {
                val s = vm.startFaceSession()
                if (s.challenges.isEmpty()) throw ApiError("The server didn't send a face check. Try again.")
                sessionId = s.sessionId
                steps = s.challenges
                run += 1
                phase = FacePhase.CHALLENGE
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                fail(e)
            } finally {
                busy = false
            }
        }
    }

    fun agree() {
        if (busy) return
        busy = true
        problem = null
        scope.launch {
            try {
                vm.giveVerifyConsent()
                phase = FacePhase.READY
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                problem = problemOf(e)
            } finally {
                busy = false
            }
        }
    }

    fun upload(frames: List<FaceFrame>) {
        if (frames.isEmpty()) {
            problemTitle = null
            problem = "The camera didn't give any pictures. Try again."
            phase = FacePhase.PROBLEM
            return
        }
        phase = FacePhase.UPLOADING
        scope.launch {
            try {
                val r = vm.submitFace(sessionId, frames)
                when (r.status) {
                    "passed" -> phase = FacePhase.PASSED
                    else -> {
                        // "retry" and "failed" both come with the server's short reason ("Move closer", "Hold still"…).
                        problemTitle = null
                        problem = r.reason?.takeIf { it.isNotBlank() } ?: "That didn't work. Try again."
                        canRetry = true
                        phase = FacePhase.PROBLEM
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                fail(e)
            }
        }
    }

    val first = (vm.me?.name ?: "").trim().substringBefore(' ').takeIf { it.isNotBlank() }
    // "Step 1 of 2 · Optional" only while this is part of creating an account; null from Settings → Verification.
    val step = onboardingStep(vm.stage, vm.authIntent)
    when (phase) {
        FacePhase.LOADING -> FacePage("Verify it's you", null, onBack, vm.toast, buttons = {}) {
            T("One moment…", size = 15.sp, color = HeyColors.Slate)
        }

        FacePhase.CONSENT -> ConsentScreen(busy, problem, step = step, onBack = onBack, onAgree = { agree() }, onNotNow = onLater)

        FacePhase.READY -> FacePage(
            title = if (first != null) "Verify it's you, $first" else "Verify it's you",
            subtitle = "Hold the phone at eye level and follow a few short prompts. The ring fills as you do each one.",
            onBack = onBack,
            toast = vm.toast,
            step = step,
            buttons = {
                when {
                    camera.granted && !cameraFailed ->
                        HeyButton("Start", onClick = { start() }, loading = busy, modifier = Modifier.fillMaxWidth())
                    camera.denied || cameraFailed -> Footnote(
                        if (cameraFailed) "The camera isn't available on this phone right now."
                        else "Hey needs the camera for this. Allow it in the phone's Settings → Apps → Hey → Permissions.",
                    )
                    else -> HeyButton("Allow camera", onClick = camera.ask, modifier = Modifier.fillMaxWidth())
                }
                HeyButton(laterLabel, onClick = onLater, variant = Variant.GHOST, enabled = !busy, modifier = Modifier.fillMaxWidth())
            },
        ) {
            Box(Modifier.size(width = 216.dp, height = 284.dp).clip(OvalShape).background(HeyColors.Ground), contentAlignment = Alignment.Center) {
                Icon(Icons.Outlined.Face, contentDescription = null, tint = HeyColors.SlateLight, modifier = Modifier.size(96.dp))
            }
            // Night 3 (as on iPhone): what makes the check pass, said before it starts rather than after it fails.
            Spacer(Modifier.height(16.dp))
            T(
                "Good light, no hat or sunglasses.",
                size = HeyType.Secondary, color = HeyColors.Slate, align = TextAlign.Center, lineHeight = 20.sp,
            )
        }

        FacePhase.CHALLENGE -> FacePage(
            title = "Follow the prompts",
            subtitle = null,
            onBack = onBack,
            toast = vm.toast,
            step = step,
            buttons = { Footnote("Your photos go to Hey's server for the check and are deleted right after it.") },
        ) {
            key(run) {
                FaceChallengeView(
                    vm = vm,
                    sessionId = sessionId,
                    steps = steps,
                    onCaptured = { upload(it) },
                    onTimeout = { stepTimedOut(it) },
                    onProblem = { fail(it) },
                    onCameraFailed = { cameraFailed = true; phase = FacePhase.READY },
                )
            }
        }

        FacePhase.UPLOADING -> FacePage("Checking…", "This can take a few seconds.", onBack = {}, toast = vm.toast, buttons = {}) {
            ResultMark(Icons.Outlined.HourglassEmpty, HeyColors.Slate, "Checking")
        }

        FacePhase.PASSED -> FacePage(
            title = "Face verified",
            subtitle = "Next, your ID. Your badge appears when both are done.".takeIf { vm.me?.idVerified != true },
            onBack = onBack,
            toast = vm.toast,
            step = step,
            buttons = { HeyButton(passedLabel, onClick = onPassed, modifier = Modifier.fillMaxWidth()) },
        ) {
            ResultMark(Icons.Outlined.Check, HeyColors.Success, "Passed")
        }

        FacePhase.PROBLEM -> FacePage(
            title = problemTitle ?: if (canRetry) "Try again" else "Try again later",
            subtitle = problem,
            onBack = onBack,
            toast = vm.toast,
            step = step,
            buttons = {
                if (canRetry) HeyButton("Try again", onClick = { start() }, loading = busy, modifier = Modifier.fillMaxWidth())
                HeyButton(laterLabel, onClick = onLater, variant = Variant.GHOST, enabled = !busy, modifier = Modifier.fillMaxWidth())
            },
        ) {
            ResultMark(Icons.Outlined.PriorityHigh, HeyColors.Warn, "Not passed")
        }
    }
}

// =====================================================================================================
// Face gate: "Verify face each time" chats
// =====================================================================================================

/** Opening a chat with someone who asked for a face check every time: a live check against the stored face. */
@Composable
fun FaceGateScreen(vm: HeyViewModel, userId: String) {
    val scope = rememberCoroutineScope()
    val camera = rememberCameraAccess()
    val name = vm.contact(userId)?.first ?: "This person"
    val enrolled = vm.me?.faceVerified == true
    var phase by remember { mutableStateOf(FacePhase.READY) }
    var busy by remember { mutableStateOf(false) }
    var problem by remember { mutableStateOf<String?>(null) }
    var canRetry by remember { mutableStateOf(true) }
    var problemTitle by remember { mutableStateOf<String?>(null) }
    var cameraFailed by remember { mutableStateOf(false) }
    var sessionId by remember { mutableStateOf("") }
    var steps by remember { mutableStateOf<List<String>>(emptyList()) }
    var run by remember { mutableIntStateOf(0) }
    val back: () -> Unit = { if (phase != FacePhase.UPLOADING) vm.back() }

    BackHandler { back() }

    fun fail(e: Throwable) {
        problemTitle = null
        problem = problemOf(e)
        canRetry = (e as? ApiError)?.code != RATE_LIMITED
        phase = FacePhase.PROBLEM
    }

    /** A step wasn't completed in 30 s: a new session (POST /face/start) on "Try again". */
    fun stepTimedOut(step: String? = null) {
        problemTitle = "Let's try that again"
        problem = stepTimeoutText(step)
        canRetry = true
        phase = FacePhase.PROBLEM
    }

    fun start() {
        if (busy) return
        busy = true
        problem = null
        scope.launch {
            try {
                val s = vm.startFaceSession()
                if (s.challenges.isEmpty()) throw ApiError("The server didn't send a face check. Try again.")
                sessionId = s.sessionId
                steps = s.challenges
                run += 1
                phase = FacePhase.CHALLENGE
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                fail(e)
            } finally {
                busy = false
            }
        }
    }

    fun check(frames: List<FaceFrame>) {
        if (frames.isEmpty()) {
            problemTitle = null
            problem = "The camera didn't give any pictures. Try again."
            phase = FacePhase.PROBLEM
            return
        }
        phase = FacePhase.UPLOADING
        scope.launch {
            try {
                val r = vm.checkFace(sessionId, frames)
                if (r.match) {
                    vm.faceGatePassed(userId)
                } else {
                    problemTitle = null
                    problem = r.reason?.takeIf { it.isNotBlank() } ?: "That didn't match your verified face."
                    canRetry = true
                    phase = FacePhase.PROBLEM
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                fail(e)
            }
        }
    }

    val subtitle = "$name asks for a face check each time this chat is opened."
    when {
        !enrolled -> FacePage(
            title = "Verify your face first",
            subtitle = "$subtitle Hey compares you with your verified face, so do the face check once.",
            onBack = back,
            toast = vm.toast,
            buttons = {
                HeyButton("Verify my face", onClick = { vm.back(); vm.open(Screen.VerifyFace) }, modifier = Modifier.fillMaxWidth())
            },
        ) {
            ResultMark(Icons.Outlined.Face, HeyColors.Slate, "Face check needed")
        }

        phase == FacePhase.CHALLENGE -> FacePage("Follow the prompts", null, back, vm.toast, buttons = {}) {
            key(run) {
                FaceChallengeView(
                    vm, sessionId, steps,
                    onCaptured = { check(it) },
                    onTimeout = { stepTimedOut(it) },
                    onProblem = { fail(it) },
                    onCameraFailed = { cameraFailed = true; phase = FacePhase.READY },
                )
            }
        }

        phase == FacePhase.UPLOADING -> FacePage("Checking…", null, onBack = {}, toast = vm.toast, buttons = {}) {
            ResultMark(Icons.Outlined.HourglassEmpty, HeyColors.Slate, "Checking")
        }

        phase == FacePhase.PROBLEM -> FacePage(
            title = problemTitle ?: if (canRetry) "Try again" else "Try again later",
            subtitle = problem,
            onBack = back,
            toast = vm.toast,
            buttons = {
                if (canRetry) HeyButton(if (busy) "Starting…" else "Try again", onClick = { start() }, enabled = !busy, modifier = Modifier.fillMaxWidth())
            },
        ) {
            ResultMark(Icons.Outlined.PriorityHigh, HeyColors.Warn, "Not passed")
        }

        else -> FacePage(
            title = "Show your face to chat",
            subtitle = subtitle,
            onBack = back,
            toast = vm.toast,
            buttons = {
                when {
                    camera.granted && !cameraFailed ->
                        HeyButton(if (busy) "Starting…" else "Start", onClick = { start() }, enabled = !busy, modifier = Modifier.fillMaxWidth())
                    camera.denied || cameraFailed -> Footnote(
                        if (cameraFailed) "The camera isn't available on this phone right now."
                        else "Hey needs the camera for this. Allow it in the phone's Settings → Apps → Hey → Permissions.",
                    )
                    else -> HeyButton("Allow camera", onClick = camera.ask, modifier = Modifier.fillMaxWidth())
                }
            },
        ) {
            Box(Modifier.size(width = 216.dp, height = 284.dp).clip(OvalShape).background(HeyColors.Ground), contentAlignment = Alignment.Center) {
                Icon(Icons.Outlined.Face, contentDescription = null, tint = HeyColors.SlateLight, modifier = Modifier.size(96.dp))
            }
        }
    }
}

// =====================================================================================================
// ID check: type → front (→ back) → upload → result
// =====================================================================================================

private enum class IdPhase { PICK, CAPTURE, REVIEW, UPLOADING, RESULT, PROBLEM, RECOVER, RECOVERING }

/**
 * The ID check. [onDone] ends it (result seen), [onLater] is "Verify later", [onBack] leaves from the first page,
 * [onEditName] opens the place where the profile name is changed, [onNeedFace] starts the face check when it is missing.
 * 7.1: the date of birth is asked for inside the flow (missing, the server's 409, or "Edit date of birth" on a result).
 */
@Composable
fun IdVerifyFlow(
    vm: HeyViewModel,
    onBack: () -> Unit,
    onDone: () -> Unit,
    onLater: () -> Unit,
    onEditName: () -> Unit,
    onNeedFace: () -> Unit,
    doneLabel: String = "Continue",
    laterLabel: String = "Verify later",
) {
    val scope = rememberCoroutineScope()
    var phase by remember { mutableStateOf(IdPhase.PICK) }
    var docType by remember { mutableStateOf<DocType?>(null) }
    var backSide by remember { mutableStateOf(false) }
    var front by remember { mutableStateOf<ByteArray?>(null) }
    var back by remember { mutableStateOf<ByteArray?>(null) }
    var shot by remember { mutableStateOf<ByteArray?>(null) }
    var result by remember { mutableStateOf<IdResult?>(null) }
    var problem by remember { mutableStateOf<String?>(null) }
    var canRetry by remember { mutableStateOf(true) }
    // 7.3 §C: the server refused the ID TYPE (422) — the only way on is a different kind of ID.
    var pickAnother by remember { mutableStateOf(false) }
    // 7.1: the date of birth is asked for here when the account has none (accounts made before 7.1), when the server
    // answers 409 "Add your date of birth first", and for "Edit date of birth" on a result.
    var askDob by remember { mutableStateOf(false) }
    var dob by remember { mutableStateOf(Dob.parse(vm.me?.dob)) }
    var dobProblem by remember { mutableStateOf<String?>(null) }
    var dobSaving by remember { mutableStateOf(false) }
    // 7.3 §D: the same person on a new number. [recover] is the offer the server sent; [typed] is the DELETE the
    // person has to write out before the OLD account is deleted.
    var recover by remember { mutableStateOf<RecoverOut?>(null) }
    var typed by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { vm.refreshVerifyStatus() }

    fun restart(keepType: Boolean) {
        front = null; back = null; shot = null; backSide = false; result = null; problem = null
        recover = null; typed = ""; pickAnother = false
        phase = if (keepType && docType != null) IdPhase.CAPTURE else IdPhase.PICK
    }

    fun upload() {
        val type = docType ?: return
        val f = front ?: return
        phase = IdPhase.UPLOADING
        scope.launch {
            try {
                val r = vm.submitId(type, f, back)
                result = r
                // 7.3 §D: "recover" means this ID already verified another live account AND the face, the name
                // and the date of birth all agree. Only a complete, token-carrying offer opens that screen.
                val offer = Recovery.of(r)
                if (offer != null) { recover = offer; typed = ""; phase = IdPhase.RECOVER } else phase = IdPhase.RESULT
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val api = e as? ApiError
                problem = problemOf(e)
                canRetry = api?.code != RATE_LIMITED
                // 7.3 §C: a 422 "This ID isn't accepted" is about the TYPE — offer another kind, never "Try again".
                pickAnother = api != null && needsDifferentId(api.code, api.message)
                if (pickAnother) canRetry = false
                phase = IdPhase.PROBLEM
                if (api != null && needsDob(api.code, api.message)) {
                    // 409 "Add your date of birth first": straight to the field. The photos stay in memory and are
                    // sent again once the date is saved.
                    dobProblem = null
                    askDob = true
                }
            }
        }
    }

    fun saveDob() {
        val d = dob
        dobProblem = Dob.problem(d, LocalDate.now())
        if (d == null || dobProblem != null || dobSaving) return
        // "Edit date of birth" on a result without a change: back to the result, no new try used up.
        if (phase == IdPhase.RESULT && d == Dob.parse(vm.me?.dob)) { askDob = false; return }
        dobSaving = true
        scope.launch {
            try {
                vm.saveDob(d)
                askDob = false
                // Photos already taken (the 409, or "Edit date of birth" on a result): check them against the new date.
                if (docType != null && front != null) upload()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                dobProblem = problemOf(e)
            } finally {
                dobSaving = false
            }
        }
    }

    /** 7.3 §D: the typed DELETE is in — delete the old account and verify this one. */
    fun doRecover() {
        val offer = recover ?: return
        if (!Recovery.confirmed(typed)) return
        phase = IdPhase.RECOVERING
        scope.launch {
            try {
                result = vm.recoverIdentity(offer)
                recover = null
                phase = IdPhase.RESULT
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // A token that expired, was used already, or a server that refused: say so, nothing was deleted.
                problem = problemOf(e)
                canRetry = (e as? ApiError)?.code != RATE_LIMITED
                phase = IdPhase.PROBLEM
            }
        }
    }

    fun goBack() {
        if (dobSaving) return
        if (askDob) {
            // Leaving the date of birth page without saving: back to the result it was opened from, else to the start.
            askDob = false
            if (phase != IdPhase.RESULT) restart(keepType = false)
            return
        }
        if (Dob.missing(vm.me?.dob, vm.verifyStatus?.dobSet)) { onBack(); return }
        when (phase) {
            IdPhase.PICK -> onBack()
            IdPhase.CAPTURE -> if (backSide) { backSide = false; shot = front; phase = IdPhase.REVIEW } else phase = IdPhase.PICK
            IdPhase.REVIEW -> { shot = null; phase = IdPhase.CAPTURE }
            IdPhase.UPLOADING, IdPhase.RECOVERING -> Unit
            IdPhase.RESULT -> if (result?.status == "verified" || result?.status == "review") onDone() else restart(keepType = false)
            IdPhase.PROBLEM -> restart(keepType = false)
            // Back out of the recovery screen = Cancel: both accounts are left exactly as they were.
            IdPhase.RECOVER -> restart(keepType = false)
        }
    }
    BackHandler { goBack() }

    // "Step 2 of 2 · Optional" only while this is part of creating an account; null from Settings → Verification.
    val step = onboardingStep(vm.stage, vm.authIntent)

    if (vm.me?.faceVerified != true) {
        IdPage("Verify your ID", onBack = onBack, toast = vm.toast, step = step, buttons = {
            HeyButton("Do the face check", onClick = onNeedFace, modifier = Modifier.fillMaxWidth())
            HeyButton(laterLabel, onClick = onLater, variant = Variant.GHOST, modifier = Modifier.fillMaxWidth())
        }) {
            IdMessage(Icons.Outlined.Face, HeyColors.Slate, "Face check first", "Hey compares the photo on your ID with your verified face, so the face check comes first.")
        }
        return
    }

    if (askDob || Dob.missing(vm.me?.dob, vm.verifyStatus?.dobSet)) {
        IdPage("Verify your ID", onBack = { goBack() }, toast = vm.toast, step = step, buttons = {
            HeyButton(if (dobSaving) "Saving…" else "Continue", onClick = { saveDob() }, enabled = dob != null && !dobSaving, modifier = Modifier.fillMaxWidth())
            HeyButton(laterLabel, onClick = onLater, variant = Variant.GHOST, modifier = Modifier.fillMaxWidth())
        }) {
            T(
                "Your date of birth", Modifier.fillMaxWidth().padding(horizontal = 24.dp).semantics { heading() },
                size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
            )
            Spacer(Modifier.height(4.dp))
            T(
                "Hey compares it with the date of birth on your ID. Only you see it.",
                Modifier.fillMaxWidth().padding(horizontal = 24.dp), size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 20.sp,
            )
            Spacer(Modifier.height(16.dp))
            DobField(
                value = dob,
                onChange = { dob = it; dobProblem = Dob.problem(it, LocalDate.now()) },
                modifier = Modifier.padding(horizontal = 24.dp),
                error = dobProblem,
                enabled = !dobSaving,
            )
        }
        return
    }

    val type = docType
    when (phase) {
        IdPhase.PICK -> IdPage("Verify your ID", onBack = { goBack() }, toast = vm.toast, step = step, buttons = {
            HeyButton(laterLabel, onClick = onLater, variant = Variant.GHOST, modifier = Modifier.fillMaxWidth())
        }) {
            T(
                "Which ID will you use?", Modifier.fillMaxWidth().padding(horizontal = 24.dp).semantics { heading() },
                size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
            )
            Spacer(Modifier.height(4.dp))
            T(
                "The name on it must match your profile name: ${vm.me?.name.orEmpty().ifBlank { "(no name yet)" }}",
                Modifier.fillMaxWidth().padding(horizontal = 24.dp), size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 20.sp,
            )
            Spacer(Modifier.height(12.dp))
            // Photographing an ID is the biggest thing Hey asks for. The consent page said all of this before the
            // face check, but that can be minutes ago — or skipped entirely, coming in from Settings → Verification.
            // The same promises, in the same words, at the moment the photo is actually asked for.
            IdPromise("Checked, then deleted", "The photo is deleted as soon as the check is done. If someone at Hey has to look at it, it is kept encrypted for up to 7 days, then deleted.")
            // Night 2 (lead): says what is actually kept — the last four characters and a keyed duplicate check.
            IdPromise("Your full ID number is never kept", "Hey keeps the name, the type of ID, its country and expiry, the result, the last four characters of the number, and a keyed code that lets it spot the same ID on a second account.")
            IdPromise("It stays on Hey's own server", "The check runs there. Your ID is not sent to any other company.")
            Spacer(Modifier.height(12.dp))
            DocType.entries.forEach { d ->
                SettingsRow(
                    Icons.Outlined.Badge, d.label,
                    onClick = { docType = d; restart(keepType = true) },
                    subtitle = when (d) {
                        DocType.AADHAAR -> "Front and back (the side with the QR code)"
                        DocType.PASSPORT -> "The page with your photo"
                        DocType.AUTO -> "Hey works out what it is"
                        else -> "Front and back"
                    },
                )
            }
        }

        IdPhase.CAPTURE -> if (type != null) {
            // key: a fresh camera + analyser for each side
            key(backSide) {
                IdCamera(
                    title = if (backSide) "Back of your ${type.label.lowercaseFirst()}" else if (type.twoSided) "Front of your ${type.label.lowercaseFirst()}" else idTitle(type),
                    onBack = { goBack() },
                    onShot = { shot = it; phase = IdPhase.REVIEW },
                    onSkip = if (backSide) ({ back = null; upload() }) else null,
                    vm = vm,
                )
            }
        }

        IdPhase.REVIEW -> IdReview(
            photo = shot,
            onBack = { goBack() },
            onRetake = { shot = null; phase = IdPhase.CAPTURE },
            onUse = {
                val s = shot
                if (s != null && type != null) {
                    if (backSide) { back = s; upload() }
                    else {
                        front = s
                        if (type.twoSided) { backSide = true; shot = null; phase = IdPhase.CAPTURE } else upload()
                    }
                }
            },
            useLabel = if (!backSide && type?.twoSided == true) "Use photo, next the back" else "Use photo",
            toast = vm.toast,
        )

        IdPhase.UPLOADING -> IdPage("Checking your ID", onBack = {}, toast = vm.toast, buttons = {}) {
            IdMessage(Icons.Outlined.HourglassEmpty, HeyColors.Slate, "Checking…", "Reading the ID and comparing it with your face. This can take up to a minute.")
        }

        IdPhase.PROBLEM -> IdPage("Verify your ID", onBack = { goBack() }, toast = vm.toast, buttons = {
            if (pickAnother) HeyButton(IdAction.DIFFERENT_ID.label, onClick = { restart(keepType = false) }, modifier = Modifier.fillMaxWidth())
            else if (canRetry) HeyButton("Try again", onClick = { upload() }, modifier = Modifier.fillMaxWidth())
            HeyButton(laterLabel, onClick = onLater, variant = Variant.GHOST, modifier = Modifier.fillMaxWidth())
        }) {
            IdMessage(
                Icons.Outlined.PriorityHigh, HeyColors.Warn,
                when {
                    pickAnother -> problem.orEmpty().ifBlank { "This ID isn't accepted" }
                    canRetry -> "That didn't go through"
                    else -> "Try again later"
                },
                if (pickAnother) idHint(listOf(IdAction.DIFFERENT_ID), problem) else problem.orEmpty(),
            )
        }

        // ---- 7.3 §D: the same person on a new number ----
        IdPhase.RECOVER -> {
            val offer = recover
            if (offer == null) {
                IdPage("Verify your ID", onBack = { goBack() }, toast = vm.toast, buttons = {
                    HeyButton("Start again", onClick = { restart(keepType = false) }, modifier = Modifier.fillMaxWidth())
                }) {
                    IdMessage(Icons.Outlined.PriorityHigh, HeyColors.Warn, "That didn't go through", "Try the ID check again.")
                }
            } else {
                val ready = Recovery.confirmed(typed)
                IdPage("Move your account", onBack = { goBack() }, toast = vm.toast, buttons = {
                    HeyButton(
                        "Delete the old account and verify this one",
                        onClick = { doRecover() },
                        variant = Variant.DANGER,
                        enabled = ready,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    HeyButton("Cancel", onClick = { restart(keepType = false) }, variant = Variant.GHOST, modifier = Modifier.fillMaxWidth())
                }) {
                    IdMessage(
                        Icons.Outlined.Warning, HeyColors.Danger,
                        "You already have a Hey account",
                        result?.reason?.takeIf { it.isNotBlank() }
                            ?: "This ID already verified another Hey account, and your face, your name and your date of birth all match it.",
                    )
                    NameLine("That account's number", offer.maskedPhone)
                    Recovery.whenMade(offer.createdAt).takeIf { it.isNotBlank() }?.let { NameLine("Made on", it) }
                    Spacer(Modifier.height(16.dp))
                    Column(
                        Modifier.fillMaxWidth().padding(horizontal = 24.dp).clip(RoundedCornerShape(14.dp))
                            .background(HeyColors.DangerBg).padding(14.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        T(
                            "Going on deletes that account for good:",
                            size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Danger,
                        )
                        Recovery.DELETES.forEach { line ->
                            T("•  $line", size = HeyType.Secondary, color = HeyColors.Ink, lineHeight = 20.sp)
                        }
                        T(
                            "Nothing from it can be moved over, and it can't be undone. This number keeps the seal instead.",
                            size = HeyType.Caption, color = HeyColors.Slate, lineHeight = 17.sp,
                        )
                    }
                    Spacer(Modifier.height(16.dp))
                    T(
                        "Type ${Recovery.CONFIRM} to confirm",
                        Modifier.fillMaxWidth().padding(horizontal = 24.dp),
                        size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Ink,
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = typed,
                        onValueChange = { typed = it.take(10) },
                        placeholder = { T(Recovery.CONFIRM, size = 16.sp, color = HeyColors.SlateLight) },
                        singleLine = true,
                        textStyle = fieldText,
                        shape = RoundedCornerShape(14.dp),
                        colors = heyFieldColors(),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters, imeAction = ImeAction.Done),
                        keyboardActions = KeyboardActions(onDone = { doRecover() }),
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp),
                    )
                    if (typed.isNotBlank() && !ready) {
                        Spacer(Modifier.height(6.dp))
                        Box(Modifier.fillMaxWidth().padding(horizontal = 24.dp)) {
                            FieldError("Type ${Recovery.CONFIRM} exactly, in capitals.")
                        }
                    }
                }
            }
        }

        IdPhase.RECOVERING -> IdPage("Move your account", onBack = {}, toast = vm.toast, buttons = {}) {
            IdMessage(
                Icons.Outlined.HourglassEmpty, HeyColors.Slate, "Moving your account…",
                "Deleting the old account and verifying this one. Don't close Hey.",
            )
        }

        IdPhase.RESULT -> {
            val r = result
            when (r?.status) {
                "verified" -> IdPage("Verify your ID", onBack = { goBack() }, toast = vm.toast, buttons = {
                    HeyButton(doneLabel, onClick = onDone, modifier = Modifier.fillMaxWidth())
                }) {
                    IdMessage(Icons.Outlined.Check, HeyColors.Success, "Verified ✓", "Your face and your ID match. People now see the seal next to your name.")
                    if (!r.nameOnId.isNullOrBlank()) NameLine("Name on ID", r.nameOnId)
                }

                "review" -> IdPage("Verify your ID", onBack = { goBack() }, toast = vm.toast, buttons = {
                    HeyButton(doneLabel, onClick = onDone, modifier = Modifier.fillMaxWidth())
                }) {
                    IdMessage(
                        Icons.Outlined.HourglassEmpty, HeyColors.Cobalt, "Under review",
                        (r.reason?.takeIf { it.isNotBlank() }?.let { "$it. " } ?: "") +
                            "A person at Hey will look at your ID. Your seal appears once it is approved. The ID photos are kept encrypted for at most 7 days, then deleted.",
                    )
                    if (!r.nameOnId.isNullOrBlank()) NameLine("Name on ID", r.nameOnId)
                }

                else -> {
                    val reason = r?.reason?.takeIf { it.isNotBlank() } ?: "Hey couldn't verify this ID."
                    // 7.1: the server's reason decides the buttons (net/Verify.kt idActions, tested in kc/work/PureTest.kt).
                    val actions = idActions(r?.reason, r?.dobMatch?.result)
                    IdPage("Verify your ID", onBack = { goBack() }, toast = vm.toast, buttons = {
                        actions.forEachIndexed { i, action ->
                            HeyButton(
                                action.label,
                                onClick = {
                                    when (action) {
                                        IdAction.EDIT_DOB -> { dob = Dob.parse(vm.me?.dob); dobProblem = null; askDob = true }
                                        IdAction.EDIT_NAME -> onEditName()
                                        IdAction.RETAKE -> restart(keepType = true)
                                        IdAction.DIFFERENT_ID -> restart(keepType = false)
                                    }
                                },
                                variant = if (i == 0) Variant.PRIMARY else Variant.OUTLINE,
                                modifier = Modifier.fillMaxWidth(),
                            )
                        }
                        HeyButton(laterLabel, onClick = onLater, variant = Variant.GHOST, modifier = Modifier.fillMaxWidth())
                    }) {
                        // The server's reason is the headline.
                        IdMessage(Icons.Outlined.PriorityHigh, HeyColors.Warn, reason, idResultHint(actions, r?.reason))
                        if (IdAction.EDIT_NAME in actions) {
                            if (!r?.nameOnId.isNullOrBlank()) NameLine("Name on ID", r?.nameOnId.orEmpty())
                            val profile = r?.nameMatch?.profileName?.takeIf { it.isNotBlank() } ?: vm.me?.name.orEmpty()
                            if (profile.isNotBlank()) NameLine("Profile name", profile)
                        }
                        if (IdAction.EDIT_DOB in actions) {
                            val mine = Dob.displayOf(vm.me?.dob)
                            if (mine.isNotBlank()) NameLine("Your date of birth", mine)
                        }
                    }
                }
            }
        }
    }
}

private fun String.lowercaseFirst(): String = if (this == "Aadhaar" || this == "National ID card") this else replaceFirstChar { it.lowercase() }

private fun idTitle(type: DocType): String = when (type) {
    DocType.PASSPORT -> "Photo page of your passport"
    DocType.AUTO -> "Front of your ID"
    else -> "Front of your ${type.label.lowercaseFirst()}"
}

/** A white page with the Ink top bar: used for the ID type list and the ID results. */
@Composable
private fun IdPage(title: String, onBack: () -> Unit, toast: String?, buttons: @Composable () -> Unit, step: String? = null, content: @Composable () -> Unit) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    Column(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        // "Step 2 of 2 · Optional" rides in the bar's own subtitle slot rather than as another element on the page.
        ScreenTopBar(title, onBack = onBack, subtitle = step)
        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()).padding(top = 20.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            content()
            Spacer(Modifier.height(16.dp))
        }
        Column(
            Modifier.fillMaxWidth().navigationBarsPadding().padding(start = 24.dp, end = 24.dp, top = 8.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Toast(toast)
            buttons()
        }
    }
}

/**
 * One promise about the ID photo, on the screen that asks for it: a small check, a short title, one plain sentence.
 * Deliberately not the brass seal — the seal means a verified person, not a reassurance (DESIGN.md).
 */
@Composable
private fun IdPromise(title: String, body: String) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 5.dp),
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Icon(Icons.Outlined.Check, contentDescription = null, tint = HeyColors.Success, modifier = Modifier.padding(top = 2.dp).size(18.dp))
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            T(title, size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Ink)
            T(body, size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 19.sp)
        }
    }
}

@Composable
private fun IdMessage(icon: ImageVector, color: Color, title: String, body: String) {
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 24.dp).semantics { liveRegion = LiveRegionMode.Polite },
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Spacer(Modifier.height(24.dp))
        ResultMark(icon, color, title)
        Spacer(Modifier.height(20.dp))
        OnbHero(title, align = TextAlign.Center)
        if (body.isNotBlank()) {
            Spacer(Modifier.height(8.dp))
            T(body, size = 15.sp, color = HeyColors.Slate, align = TextAlign.Center, lineHeight = 21.sp)
        }
        Spacer(Modifier.height(20.dp))
    }
}

@Composable
private fun NameLine(label: String, value: String) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 4.dp).clip(RoundedCornerShape(12.dp)).background(HeyColors.Ground).padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        T(label, Modifier.width(104.dp), size = HeyType.Secondary, color = HeyColors.Slate)
        T(value, Modifier.weight(1f), size = HeyType.Body, weight = FontWeight.SemiBold, color = HeyColors.Ink)
    }
}

/**
 * Back camera with the card frame. Day 4: takes the photo by itself only when an ID card is really in the window
 * (IdAnalyzer / CardFinder: card-shaped edges, big enough, writing on it, sharp, held still for a moment), with live
 * words on what to fix; the shutter button always works too. Without a camera, a photo can be chosen instead.
 */
@Composable
private fun IdCamera(title: String, onBack: () -> Unit, onShot: (ByteArray) -> Unit, onSkip: (() -> Unit)?, vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false)
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var granted by remember { mutableStateOf(context.hasCameraPermission()) }
    var cameraFailed by remember { mutableStateOf(false) }
    var capture by remember { mutableStateOf<ImageCapture?>(null) }
    var taking by remember { mutableStateOf(false) }
    var auto by remember { mutableIntStateOf(0) }
    var hint by remember { mutableStateOf(IdFrameGate.Hint.NONE) }
    var steady by remember { mutableFloatStateOf(0f) }
    /** When this side's camera started looking (for the "tap Take photo" tip if it never takes itself). */
    var lookingSince by remember { mutableStateOf(0L) }
    var now by remember { mutableStateOf(0L) }
    val analyzer = remember { IdAnalyzer() }
    /** The preview's size on screen: the card window is mapped from it into the photo and the analysis frames. */
    var viewSize by remember { mutableStateOf(IntSize.Zero) }
    val shotDone by rememberUpdatedState(onShot)

    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        granted = ok
        if (!ok) cameraFailed = true
    }
    // If the camera can't be used, a photo of the ID from the gallery is accepted instead.
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) {
            scope.launch {
                val bytes = withContext(Dispatchers.IO) {
                    runCatching {
                        context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                            ?.let { Jpeg.fit(it, Jpeg.ID_MAX_SIDE, Jpeg.ID_MAX_BYTES, Jpeg.ID_QUALITY) }
                    }.getOrNull()
                }
                if (bytes != null) shotDone(bytes) else vm.showToast("Couldn't read that photo.")
            }
        }
    }

    fun snap() {
        val c = capture ?: return
        if (taking) return
        taking = true
        analyzer.disarm()
        // Cropped to the card window on screen (+6 %), from the full-size still.
        takeCardPhoto(context, c, viewSize.width, viewSize.height) { bytes ->
            taking = false
            if (bytes == null) {
                vm.showToast("Couldn't take the photo. Try again.")
                analyzer.arm()
                lookingSince = SystemClock.elapsedRealtime()
            } else {
                shotDone(bytes)
            }
        }
    }

    // The analyser (camera thread) raises `auto` when a real card is sharp and steady; the photo is taken here.
    LaunchedEffect(auto) { if (auto > 0) snap() }
    // The hint under the frame, refreshed several times a second.
    LaunchedEffect(Unit) {
        while (true) { delay(150); hint = analyzer.hint; steady = analyzer.steady; now = SystemClock.elapsedRealtime() }
    }

    val cameraOn = granted && !cameraFailed
    Column(Modifier.fillMaxSize().background(HeyColors.Stage)) {
        Box(Modifier.weight(1f).fillMaxWidth().onSizeChanged { viewSize = it; analyzer.setView(it.width, it.height) }) {
            if (cameraOn) {
                CameraPreview(
                    modifier = Modifier.fillMaxSize(),
                    front = false,
                    onReady = { analyzer.arm(); lookingSince = SystemClock.elapsedRealtime() },
                    onError = { cameraFailed = true },
                    onFrame = { image -> if (analyzer.analyze(image)) auto += 1 },
                    captureRef = { capture = it },
                )
                // Same box as the preview, so the window drawn here is the window that is cut out of the photo.
                val cardSeen = taking || hint == IdFrameGate.Hint.STEADYING || hint == IdFrameGate.Hint.READY
                CardViewfinder(Modifier.fillMaxSize(), ready = cardSeen, progress = if (taking) 1f else if (cardSeen) steady else 0f)
            } else {
                Column(
                    Modifier.align(Alignment.Center).padding(32.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Icon(Icons.Outlined.Badge, contentDescription = null, tint = HeyColors.OnDarkMuted, modifier = Modifier.size(48.dp))
                    T(
                        // What Hey does with the camera, and what still works if the answer is no. Saying no is one
                        // tap away from the gallery instead (`cameraFailed` is set the moment the request is refused).
                        if (cameraFailed) "The camera isn't available. Choose a photo of your ID instead."
                        else "Hey uses the camera to take the photo of your ID. Nothing is sent until you have seen the photo and tapped Use photo. If you'd rather not allow the camera, you can pick a photo of your ID from this phone instead.",
                        size = 15.sp, color = HeyColors.White, align = TextAlign.Center, lineHeight = 21.sp,
                    )
                }
            }
            // Translucent top bar over the camera.
            Row(
                Modifier.fillMaxWidth().background(HeyColors.Stage.copy(alpha = 0.6f)).statusBarsPadding().heightIn(min = 64.dp).padding(horizontal = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, "Back", onBack, tint = HeyColors.White)
                T(title, Modifier.weight(1f).padding(start = 4.dp).semantics { heading() }, size = 17.sp, weight = FontWeight.SemiBold, color = HeyColors.White, maxLines = 1)
            }
        }
        Column(
            Modifier.fillMaxWidth().background(HeyColors.Stage).navigationBarsPadding().padding(start = 20.dp, end = 20.dp, top = 16.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            // Day 4: the big line says what to do now; the small one what happens next.
            val waitedLong = lookingSince > 0L && now - lookingSince > ID_TIP_AFTER_MS && !taking
            T(
                if (cameraOn) idCameraPrompt(hint, taking) else "",
                Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
                size = 17.sp, weight = FontWeight.SemiBold, color = HeyColors.White, align = TextAlign.Center,
            )
            if (cameraOn) {
                T(
                    when {
                        taking -> "Only what's inside the frame is kept."
                        waitedLong && hint != IdFrameGate.Hint.STEADYING -> "Not working? A plain, darker surface behind the card helps, or tap Take photo."
                        else -> "Only what's inside the frame is kept. The photo takes itself when your ID is in place."
                    },
                    Modifier.fillMaxWidth(),
                    size = 14.sp, color = HeyColors.OnDarkMuted, align = TextAlign.Center,
                )
            }
            when {
                cameraOn -> HeyButton(
                    if (taking) "Taking…" else "Take photo",
                    onClick = { snap() },
                    variant = Variant.WHITE,
                    enabled = !taking && capture != null,
                    modifier = Modifier.fillMaxWidth(),
                )
                !granted && !cameraFailed -> HeyButton(
                    "Allow camera",
                    onClick = { permission.launch(Manifest.permission.CAMERA) },
                    variant = Variant.WHITE,
                    modifier = Modifier.fillMaxWidth(),
                )
                else -> HeyButton(
                    "Choose a photo of your ID",
                    onClick = { picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) },
                    variant = Variant.WHITE,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            if (onSkip != null) {
                HeyButton("My ID has no back side", onClick = onSkip, variant = Variant.GHOST_LIGHT, enabled = !taking, modifier = Modifier.fillMaxWidth())
            }
            Toast(vm.toast)
        }
    }
}

/** The photo just taken: retake it or use it. */
@Composable
private fun IdReview(photo: ByteArray?, onBack: () -> Unit, onRetake: () -> Unit, onUse: () -> Unit, useLabel: String, toast: String?) {
    StatusBarIcons(darkIcons = false)
    var preview by remember(photo) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(photo) {
        preview = if (photo == null) null else withContext(Dispatchers.Default) {
            // Half size is plenty for the screen and keeps a 2000 px photo from costing 16 MB.
            runCatching { BitmapFactory.decodeByteArray(photo, 0, photo.size, BitmapFactory.Options().apply { inSampleSize = 2 })?.asImageBitmap() }.getOrNull()
        }
    }
    val image = preview
    Column(Modifier.fillMaxSize().background(HeyColors.Stage)) {
        Box(Modifier.weight(1f).fillMaxWidth()) {
            if (image != null) {
                Image(
                    image,
                    contentDescription = "Your ID photo",
                    contentScale = ContentScale.Fit,
                    modifier = Modifier.fillMaxSize().statusBarsPadding().padding(start = 16.dp, end = 16.dp, top = 80.dp, bottom = 16.dp).clip(RoundedCornerShape(12.dp)),
                )
            }
            Row(
                Modifier.fillMaxWidth().statusBarsPadding().heightIn(min = 64.dp).padding(horizontal = 4.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, "Back", onBack, tint = HeyColors.White)
                T("Check the photo", Modifier.weight(1f).padding(start = 4.dp).semantics { heading() }, size = 17.sp, weight = FontWeight.SemiBold, color = HeyColors.White, maxLines = 1)
            }
        }
        Column(
            Modifier.fillMaxWidth().navigationBarsPadding().padding(start = 20.dp, end = 20.dp, top = 16.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            T(
                "The whole card is visible and the text is sharp, with no glare.", Modifier.fillMaxWidth(),
                size = 14.sp, color = HeyColors.OnDarkMuted, align = TextAlign.Center,
            )
            HeyButton(useLabel, onClick = onUse, variant = Variant.WHITE, enabled = photo != null, modifier = Modifier.fillMaxWidth())
            HeyButton("Retake", onClick = onRetake, variant = Variant.GHOST_LIGHT, modifier = Modifier.fillMaxWidth())
            Toast(toast)
        }
    }
}

/**
 * Day 4: the line under an ID answer. No portrait found on the card (server PORTRAIT_REASON, a retry that costs no
 * attempt) gets its own words; everything else as net/Verify.kt idHint says.
 */
internal fun idResultHint(actions: List<IdAction>, reason: String?): String {
    val r = reason.orEmpty().lowercase()
    return if ("photo on your id" in r || "portrait" in r) "Make sure the photo on your ID is visible" else idHint(actions, reason)
}

/** Day 4: what the ID camera tells the person, from the analyser's hint. No em dash anywhere. */
internal fun idCameraPrompt(hint: IdFrameGate.Hint, taking: Boolean): String = when {
    taking || hint == IdFrameGate.Hint.READY -> "Taking the photo…"
    hint == IdFrameGate.Hint.MOVE_CLOSER -> "Move closer"
    hint == IdFrameGate.Hint.TOO_CLOSE -> "Move the phone back a little"
    hint == IdFrameGate.Hint.DARK -> "More light needed"
    hint == IdFrameGate.Hint.NO_TEXT -> "Make sure the writing on your ID is clear, with no glare"
    hint == IdFrameGate.Hint.BLURRY -> "Hold still so the text is sharp"
    hint == IdFrameGate.Hint.HOLD_STILL -> "Hold still"
    hint == IdFrameGate.Hint.STEADYING -> "Hold still…"
    else -> "Hold your ID inside the frame"
}

/** After this long with no photo, the ID camera suggests a darker surface or the shutter button. */
private const val ID_TIP_AFTER_MS = 12_000L

/**
 * A card-shaped (ID-1, 1.586:1) window: dimmed surroundings and four corner brackets (green when [ready], i.e. a card
 * is seen). [progress] 0..1 fills a line under the window while the card is held still.
 */
@Composable
private fun CardViewfinder(modifier: Modifier = Modifier, ready: Boolean = false, progress: Float = 0f) {
    val bracketColor = if (ready) HeyColors.Ok else Color.White
    Canvas(modifier) {
        // One definition of the window for drawing, sharpness and cropping.
        val card = FrameMath.cardInView(size.width, size.height)
        val left = card.left
        val top = card.top
        val right = card.right
        val bottom = card.bottom
        val radius = 14.dp.toPx()

        val scrim = Path().apply {
            fillType = PathFillType.EvenOdd
            addRect(Rect(0f, 0f, size.width, size.height))
            addRoundRect(RoundRect(left = left, top = top, right = right, bottom = bottom, cornerRadius = CornerRadius(radius, radius)))
        }
        drawPath(scrim, Color.Black.copy(alpha = 0.45f))

        val len = 30.dp.toPx()
        val line = Stroke(width = 3.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round)
        val k = 0.45f
        // (x, y) is the card corner; (dx, dy) point into the card.
        listOf(
            Triple(left, top, 1f to 1f),
            Triple(right, top, -1f to 1f),
            Triple(left, bottom, 1f to -1f),
            Triple(right, bottom, -1f to -1f),
        ).forEach { (x, y, d) ->
            val (dx, dy) = d
            val bracket = Path().apply {
                moveTo(x, y + dy * len)
                lineTo(x, y + dy * radius)
                cubicTo(x, y + dy * radius * k, x + dx * radius * k, y, x + dx * radius, y)
                lineTo(x + dx * len, y)
            }
            drawPath(bracket, bracketColor, style = line)
        }
        if (progress > 0f) {
            val y = bottom + 14.dp.toPx()
            val inset = radius
            val full = (right - left) - 2 * inset
            drawLine(Color.White.copy(alpha = 0.3f), Offset(left + inset, y), Offset(right - inset, y), strokeWidth = 4.dp.toPx(), cap = StrokeCap.Round)
            drawLine(HeyColors.Ok, Offset(left + inset, y), Offset(left + inset + full * progress.coerceIn(0f, 1f), y), strokeWidth = 4.dp.toPx(), cap = StrokeCap.Round)
        }
    }
}

// =====================================================================================================
// Settings → Verification
// =====================================================================================================

@Composable
fun VerificationScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(Unit) { vm.refreshVerifyStatus() }
    val me = vm.me
    val status = vm.verifyStatus
    var confirmDelete by remember { mutableStateOf(false) }

    // The server's status when it has answered; the profile's flags until then.
    val face = status?.face ?: if (me?.faceVerified == true) "passed" else "none"
    val id = status?.id ?: if (me?.idVerified == true) "verified" else "none"
    val facePassed = face == "passed"
    val noTries = status != null && status.attemptsLeft <= 0

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Verification", onBack = { vm.back() })
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                SectionHeader("Status")
                SettingsRow(
                    Icons.Outlined.Face, "Face check",
                    onClick = { vm.open(Screen.VerifyFace) },
                    subtitle = when (face) {
                        "passed" -> "Verified"
                        "failed" -> "Didn't pass"
                        else -> "Not done"
                    },
                    trailing = { RowAction(if (facePassed) "Check again" else if (face == "failed") "Try again" else "Start") },
                )
                SettingsRow(
                    Icons.Outlined.Badge, "ID",
                    onClick = if (facePassed) ({ vm.open(Screen.VerifyId) }) else null,
                    subtitle = when {
                        !facePassed -> "Do the face check first"
                        id == "verified" -> listOfNotNull("Verified", DocType.of(status?.docType)?.takeIf { it != DocType.AUTO }?.label, status?.nameOnId?.takeIf { it.isNotBlank() }).joinToString(" · ")
                        id == "review" -> "Under review"
                        id == "failed" -> "Didn't pass"
                        else -> "Not done"
                    },
                    trailing = if (facePassed && id != "review") ({ RowAction(if (id == "verified") "Redo" else if (id == "failed") "Try again" else "Start") }) else null,
                )
                val note = listOfNotNull(
                    when {
                        me?.verified == true -> "People see the seal next to your name."
                        id == "review" -> "A person at Hey is checking your ID. The seal appears once it is approved."
                        else -> "The seal appears next to your name when both are verified."
                    },
                    when {
                        status == null -> null
                        noTries -> "No tries left today."
                        status.attemptsLeft == 1 -> "1 try left today."
                        else -> "${status.attemptsLeft} tries left today."
                    },
                    status?.updatedAt?.let { longDate(it) }?.takeIf { it.isNotBlank() }?.let { "Last checked $it." },
                ).joinToString(" ")
                T(note, Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp), size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 20.sp)

                SectionHeader("What Hey keeps")
                T(
                    // Night 3: "Never your ID number: only a one-way fingerprint" was not true — the server also keeps the
                    // last four characters (docs/trust/CLAIMS-CHECK.md row 6, VerifyState.id_number_masked). Now the
                    // same words as the ID page (IdPromise "Your full ID number is never kept").
                    "An encrypted face template (numbers that describe your face, not a photo), the name on your ID, the type of ID, " +
                        "its country and expiry, and the result. Your full ID number is never kept: only its last four characters, " +
                        "and a keyed code that lets Hey spot the same ID on a second account. Your date of birth is on your profile " +
                        "and only you see it.\n\n" +
                        "Your face photos and ID photos are deleted right after each check. If your ID is under review, its photos " +
                        "are kept encrypted for at most 7 days.",
                    Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
                    size = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp,
                )
                if (status?.canDelete == true) {
                    SettingsRow(Icons.Outlined.Delete, "Delete my verification data", onClick = { confirmDelete = true }, danger = true)
                } else {
                    T(
                        "All of it is deleted when you delete your account (Settings → Delete account).",
                        Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
                        size = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp,
                    )
                }
                Spacer(Modifier.navigationBarsPadding().height(32.dp))
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }

    if (confirmDelete) {
        ConfirmDialog(
            title = "Delete verification data?",
            body = "Your face template and ID details are deleted and the seal is removed. You can verify again later.",
            confirmLabel = "Delete",
            onConfirm = { vm.deleteVerificationData() },
            onDismiss = { confirmDelete = false },
        )
    }
}

@Composable
private fun RowAction(label: String) {
    T(label, size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Cobalt)
}
