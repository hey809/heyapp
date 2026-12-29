package co.peacehaven.hey.ui.screens

import android.Manifest
import android.util.Size
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.HourglassEmpty
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material.icons.outlined.Warning
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.rotate
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.compose.ui.graphics.ImageBitmap
import co.peacehaven.hey.net.ApiError
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.ui.CameraPreview
import co.peacehaven.hey.ui.viewOnceFrame
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.hasCameraPermission
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.Mono
import co.peacehaven.hey.verify.ViewOnceBlock
import co.peacehaven.hey.verify.ViewOnceChecks
import co.peacehaven.hey.verify.ViewOnceFail
import co.peacehaven.hey.verify.ViewOnceGate
import kotlinx.coroutines.delay
import java.time.LocalDateTime

/*
 * 7.3 §A — strict view-once (prod/VERIFY-CONTRACT.md).
 *
 * The front camera's frames go through three checks, cheapest first (verify/ViewOnceGate.kt): the room is bright
 * enough (the Y plane only — no model), at least 80 % of your face is in the frame, and no camera is pointed at the
 * screen. The photo is drawn ONLY while all three pass. Darkness and the face are given two bad frames in a row; a
 * camera closes the photo on the first. Closing destroys the photo here and now and leaves this screen at once —
 * the server is told afterwards, in the background, with the screen already gone.
 *
 * 8.0 — there is no longer a ten-second timer (docs/ACCESSIBILITY.md, shared item 1). The promise is "view ONCE",
 * not "view for ten seconds", so the fixed limit bought no privacy while costing real people the photo: someone who
 * reads slowly, who magnifies the screen and has to pan around it, or who is working out what they are looking at,
 * lost it mid-look with no way to ask for it back (WCAG 2.2.1). The photo now stays up until the viewer closes it
 * or leaves the screen. "Once" is unchanged and is still enforced by the two things that actually enforce it: the
 * message is marked opened on the way out, and every room check below still closes the photo on the spot.
 */

@Composable
fun ViewOnceScreen(vm: HeyViewModel, userId: String, messageId: Long) {
    StatusBarIcons(darkIcons = false)
    val context = LocalContext.current
    val haptics = LocalHapticFeedback.current
    // Keep the message as it was when the screen opened (marking it opened clears its photo id).
    val message = remember { vm.message(userId, messageId) }
    val sender = vm.contact(userId)
    var photo by remember { mutableStateOf<ImageBitmap?>(null) }
    var gone by remember { mutableStateOf<String?>(null) }

    var granted by remember { mutableStateOf(context.hasCameraPermission()) }
    var cameraFailed by remember { mutableStateOf(false) }
    var modelMissing by remember { mutableStateOf(false) }
    var frames by remember { mutableIntStateOf(0) }
    var away by remember { mutableStateOf(false) }
    var seen by remember { mutableStateOf(false) }

    // ---- the gate: one per screen, fed from the one analyser thread ----
    val gate = remember { ViewOnceGate() }
    val scratch = remember { ByteArray(ViewOnceChecks.LUMA_SCRATCH) }
    // Written from the analyser thread, read by the UI: snapshot state, so a change is picked up on the very next
    // frame of the UI instead of the 150 ms poll 7.2 used.
    var passing by remember { mutableStateOf(false) }
    var hint by remember { mutableStateOf<ViewOnceFail?>(null) }
    var closedBy by remember { mutableStateOf<ViewOnceFail?>(null) }
    var destroyed by remember { mutableStateOf(false) }
    // Night 5 (B4, N5-B4-2): `passing` is only the LAST frame's verdict. When the newest frame was analysed
    // (SystemClock.elapsedRealtime; 0 = none since Hey last came to the front), and this screen's own clock, refreshed
    // a few times a second, so a pass that has gone stale hides the photo (ViewOnceChecks.checksLive).
    var lastFrameAt by remember { androidx.compose.runtime.mutableLongStateOf(0L) }
    var nowTick by remember { androidx.compose.runtime.mutableLongStateOf(android.os.SystemClock.elapsedRealtime()) }
    LaunchedEffect(Unit) {
        while (true) {
            delay(250L)
            nowTick = android.os.SystemClock.elapsedRealtime()
        }
    }

    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        granted = ok
        if (!ok) cameraFailed = true
    }

    // Why this phone can't run the checks, if it can't. There is no setting that can make this null.
    val block = ViewOnceChecks.blockedBy(granted, cameraFailed, modelMissing)
    val cameraOn = block == null && !destroyed
    val available = message != null && !message.opened && message.attachmentId != null && gone == null
    // The one rule for whether the photo is on screen (verify/ViewOnceGate.kt, unit-tested). No skip, no switch.
    // Night 5 (B4): and only on a FRESH pass. Back from Home the photo used to be drawn on the verdict from before
    // leaving until the camera was up again; in split screen, for good once the other app took the camera.
    val clear = available && ViewOnceChecks.mayShowNow(block, passing, photo != null, !away, lastFrameAt, nowTick)

    // A check failed: destroy the photo here, tell the server in the background, and leave NOW.
    LaunchedEffect(closedBy) {
        val fail = closedBy ?: return@LaunchedEffect
        if (destroyed || !available) return@LaunchedEffect
        destroyed = true
        photo = null
        haptics.performHapticFeedback(HapticFeedbackType.LongPress)
        // Local state first (the photo is already gone from this screen), the server call is fired and forgotten.
        vm.viewOnceClosed(userId, messageId, fail.flagReason)
        vm.showToast(fail.message)
        vm.back()
    }

    // Fetch the photo once, and only onto a phone that can actually run the checks: no point holding someone's
    // view-once photo in memory here if it can never be shown. It's never saved on the phone.
    // Fetched once, checked against its hash and decrypted in memory only (§2.2).
    LaunchedEffect(messageId, block) {
        val m = message ?: return@LaunchedEffect
        if (m.attachmentId == null) return@LaunchedEffect
        if (block != null) {
            // A phone that can't check must not be holding the plaintext. The message is left UNOPENED and
            // nothing is sent to the sender, so the same photo can still be opened on a phone that works.
            photo = null
            return@LaunchedEffect
        }
        if (photo != null) return@LaunchedEffect
        try {
            photo = vm.viewOncePhoto(m)
        } catch (e: ApiError) {
            gone = e.message
        } catch (e: Exception) {
            gone = "This photo couldn't be loaded."
        }
    }

    // Hide the photo when the app goes to the background.
    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_PAUSE) away = true
            // Night 5 (B4): back in front, the photo waits for a frame analysed from now on (lastFrameAt = 0).
            if (event == Lifecycle.Event.ON_RESUME) { away = false; lastFrameAt = 0L }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    // The moment the photo actually goes on screen, this viewing counts as THE viewing. `seen` is what makes
    // `markOpened` run on the way out (below), so it is the whole of "once" — it used to be set inside the
    // ten-second countdown, and when that went it had to come with it, or the photo would have stayed openable
    // for ever. It is deliberately latched: it is never set back to false once the photo has been seen.
    LaunchedEffect(clear) {
        if (clear && !seen) {
            seen = true
            // The phone's own record, written the moment the photo is first on screen (net/ViewOnceRecord.kt): from
            // here on, nothing the server says can get this photo shown again on this phone.
            vm.viewOnceShown(messageId)
        }
    }

    // Once seen, it's gone for good when this screen closes.
    DisposableEffect(messageId) {
        onDispose {
            photo = null
            if (seen && !destroyed) vm.markOpened(userId, messageId)
        }
    }

    val stamp = remember {
        val now = LocalDateTime.now()
        val me = vm.me
        val num = me?.phone?.takeIf { it.length >= 4 }?.let { " · ••••${it.takeLast(4)}" } ?: ""
        "${me?.name ?: "You"}$num · ${now.dayOfMonth}/${now.monthValue} " + "%02d:%02d".format(now.hour, now.minute)
    }

    Column(
        Modifier
            .fillMaxSize()
            .background(HeyColors.Navy950)
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(bottom = 10.dp)
    ) {
        if (!available) {
            Column(
                Modifier.fillMaxSize().padding(32.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
            ) {
                Icon(Icons.Outlined.VerifiedUser, contentDescription = null, tint = HeyColors.OnDarkMuted, modifier = Modifier.size(40.dp))
                T("This photo is no longer available", size = 22.sp, family = Display, weight = FontWeight.Bold, color = HeyColors.White, align = TextAlign.Center)
                T(gone ?: "View-once photos can only be opened once.", color = HeyColors.OnDarkMuted, align = TextAlign.Center)
                HeyButton("Back to chat", onClick = { vm.back() }, variant = Variant.WHITE, modifier = Modifier.fillMaxWidth())
            }
        } else {

        // header
        Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            IconBtn(Icons.Outlined.Close, "Close photo", { vm.back() }, tint = HeyColors.White)
            Column(Modifier.weight(1f).padding(start = 6.dp)) {
                T("Photo from ${sender?.first ?: "your contact"}", size = 18.sp, weight = FontWeight.Bold, family = Display, color = HeyColors.White)
                T("View once · gone when you close it", size = 12.sp, color = HeyColors.OnDarkMuted)
            }
            // Was a countdown and a draining bar. With no timer there is nothing to count down, but whether the
            // photo is on screen right now still matters a great deal — and a blind user has no other way to know
            // the room check just hid it, so this is the one live region on the screen.
            T(
                if (clear) "Showing" else "Paused",
                Modifier.semantics { liveRegion = LiveRegionMode.Polite },
                size = 13.sp, family = Mono,
                color = if (clear) HeyColors.White else HeyColors.OnDarkMuted,
            )
        }

        // stage
        Box(
            Modifier
                .weight(1f)
                .fillMaxWidth()
                .padding(horizontal = 12.dp)
                .clip(RoundedCornerShape(20.dp))
                .background(HeyColors.Stage)
                .padding(14.dp),
            contentAlignment = Alignment.Center,
        ) {
            if (clear) {
                Box(Modifier.fillMaxSize().clip(RoundedCornerShape(10.dp)), contentAlignment = Alignment.Center) {
                    photo?.let { Image(it, contentDescription = "View-once photo", contentScale = ContentScale.Fit, modifier = Modifier.fillMaxSize()) }
                    // Name + number stamped across the photo, so a leak can be traced. It is 16 copies of the same
                    // line, which TalkBack would otherwise read out one after another — the viewer's own name and
                    // the last four digits of their number, sixteen times, over the description of the photo they
                    // are trying to look at. It is a watermark for whoever photographs the screen, not information
                    // for the person holding the phone, so it is hidden from the semantics tree entirely.
                    Box(Modifier.fillMaxSize().clearAndSetSemantics {}, contentAlignment = Alignment.Center) {
                        Column(
                            Modifier.requiredSize(900.dp).rotate(-24f),
                            verticalArrangement = Arrangement.spacedBy(28.dp, Alignment.CenterVertically),
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            repeat(16) { T(stamp, size = 11.sp, family = Mono, color = Color(0x2E0B1F4B), maxLines = 1) }
                        }
                    }
                }
            } else {
                Column(
                    Modifier.widthIn(max = 360.dp).padding(horizontal = 12.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Box(
                        Modifier.size(78.dp).clip(CircleShape).background(Color(0x1FFF8F85)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Icon(if (block == null) Icons.Outlined.Warning else Icons.Outlined.CameraAlt, contentDescription = null, tint = HeyColors.Alert, modifier = Modifier.size(34.dp))
                    }
                    // A phone that can't check says so in the gate's own words (verify/ViewOnceGate.kt), which
                    // also promise what happens next: the photo stays unopened and the sender is told nothing.
                    T(
                        when {
                            block != null -> block.title
                            photo == null -> "Opening…"
                            hint != null -> "Photo hidden"
                            else -> "Checking the room…"
                        },
                        size = 24.sp, family = Display, weight = FontWeight.Bold, color = HeyColors.White,
                    )
                    T(
                        when {
                            block != null -> block.message
                            away -> "The photo hides while Hey is in the background."
                            photo == null -> "Getting the photo from the server…"
                            hint != null -> hint?.message.orEmpty()
                            else -> "Hold the phone so your face is in the frame."
                        },
                        color = Color(0xFFD2DBF2), align = TextAlign.Center,
                    )
                    when (block) {
                        ViewOnceBlock.NO_PERMISSION ->
                            HeyButton("Allow camera", onClick = { permission.launch(Manifest.permission.CAMERA) }, variant = Variant.WHITE, modifier = Modifier.fillMaxWidth())
                        ViewOnceBlock.NO_CAMERA, ViewOnceBlock.NO_MODEL -> {
                            T("The photo has not been opened. It is still in the chat.", size = 13.sp, color = HeyColors.OnDarkMuted, align = TextAlign.Center)
                            HeyButton("Back to chat", onClick = { vm.back() }, variant = Variant.GHOST_LIGHT, modifier = Modifier.fillMaxWidth())
                        }
                        // Night 3: there has been no timer since Night 2 (the photo stays until it's closed); this said one was paused.
                        null -> T("It shows again as soon as the checks pass.", size = 13.sp, color = HeyColors.OnDarkMuted, align = TextAlign.Center)
                    }
                }
            }
        }

        // the three checks
        Row(
            Modifier
                .fillMaxWidth()
                .padding(start = 12.dp, end = 12.dp, top = 12.dp)
                .clip(RoundedCornerShape(18.dp))
                .background(HeyColors.Navy700)
                .padding(12.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Box(
                Modifier
                    .size(96.dp, 124.dp)
                    .clip(RoundedCornerShape(14.dp))
                    .background(HeyColors.Stage)
                    .border(2.dp, if (clear) HeyColors.Ok else HeyColors.Alert, RoundedCornerShape(14.dp)),
                contentAlignment = Alignment.Center,
            ) {
                if (cameraOn) {
                    CameraPreview(
                        Modifier.fillMaxSize(), front = true, onError = { cameraFailed = true },
                        // 320×240 is the smallest 4:3 the sensor offers: a quarter of the pixels of CameraX's
                        // default 640×480 for the same 320×320 model input (7.3 §A).
                        analysisSize = Size(ViewOnceChecks.ANALYSIS, ViewOnceChecks.ANALYSIS * 3 / 4),
                        onFrame = { image ->
                            val v = viewOnceFrame(context, image, gate, scratch)
                            if (v == null) {
                                modelMissing = true
                                passing = false
                            } else {
                                frames++
                                lastFrameAt = android.os.SystemClock.elapsedRealtime() // Night 5 (B4): this verdict is fresh
                                passing = v.show
                                hint = v.fail
                                if (v.close && closedBy == null) closedBy = v.fail
                            }
                        },
                    )
                } else {
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Icon(Icons.Outlined.CameraAlt, contentDescription = null, tint = Color(0xFF8D9CC2), modifier = Modifier.size(22.dp))
                        T("Camera off", size = 12.sp, color = Color(0xFFB9C4DE))
                    }
                }
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    T("Room check", Modifier.weight(1f), size = 16.sp, family = Display, weight = FontWeight.Bold, color = HeyColors.White)
                    val (label, color) = when {
                        clear -> "Clear" to HeyColors.Ok
                        closedBy == ViewOnceFail.CAMERA -> "Camera" to HeyColors.Alert
                        else -> "Hidden" to HeyColors.Alert
                    }
                    Row(
                        Modifier.clip(RoundedCornerShape(13.dp)).background(color.copy(alpha = 0.14f)).padding(horizontal = 10.dp, vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(Modifier.size(7.dp).clip(CircleShape).background(color))
                        T("  $label", size = 12.sp, weight = FontWeight.SemiBold, color = color)
                    }
                }
                // One line per check, in the order they run. None of them can be switched off.
                val running = block == null
                CheckLine(
                    if (hint == ViewOnceFail.DARK) ViewOnceFail.DARK.message else "The room is bright enough",
                    running && hint != ViewOnceFail.DARK,
                )
                CheckLine(
                    if (hint == ViewOnceFail.FACE) ViewOnceFail.FACE.message else "Your face is in the frame",
                    running && passing,
                )
                CheckLine(
                    when {
                        closedBy == ViewOnceFail.CAMERA -> "A camera was pointed at the screen"
                        block != null -> "The check can't run on this phone"
                        frames == 0 -> "Starting the detector…"
                        else -> "No camera pointed at the screen"
                    },
                    running && closedBy != ViewOnceFail.CAMERA,
                    // Night 3: before the first frame the detector is starting, not failing — no red ✗ for that.
                    pending = running && frames == 0 && closedBy == null,
                )
                CheckLine("Screenshots blocked", true)
            }
        }

        T(
            if (block == null) "On-device model · $frames frames checked" else "Nothing leaves this phone for the check",
            size = 12.sp, color = HeyColors.OnDarkMuted, align = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(top = 10.dp),
        )
        }
    }
}

@Composable
private fun CheckLine(label: String, ok: Boolean, pending: Boolean = false) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(
            when {
                pending -> Icons.Outlined.HourglassEmpty
                ok -> Icons.Outlined.Check
                else -> Icons.Outlined.Close
            },
            contentDescription = when {
                pending -> "Checking"
                ok -> "Passed"
                else -> "Failed"
            },
            tint = when {
                pending -> HeyColors.OnDarkMuted
                ok -> HeyColors.Ok
                else -> HeyColors.Alert
            },
            modifier = Modifier.size(16.dp),
        )
        T("  $label", size = 13.sp, color = Color(0xFFD2DBF2), lineHeight = 18.sp)
    }
}
