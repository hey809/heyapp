package co.peacehaven.hey.ui.screens

import android.Manifest
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.CallMade
import androidx.compose.material.icons.automirrored.outlined.CallMissed
import androidx.compose.material.icons.automirrored.outlined.CallReceived
import androidx.compose.material.icons.automirrored.outlined.VolumeUp
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.CallEnd
import androidx.compose.material.icons.outlined.Cameraswitch
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.MicOff
import androidx.compose.material.icons.outlined.TheaterComedy
import androidx.compose.material.icons.outlined.Videocam
import androidx.compose.material.icons.outlined.VideocamOff
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.MainActivity
import co.peacehaven.hey.Screen
import co.peacehaven.hey.net.Call
import co.peacehaven.hey.net.clockTime
import co.peacehaven.hey.net.dayLabel
import co.peacehaven.hey.net.durationText
import co.peacehaven.hey.net.parseTime
import androidx.compose.material.icons.outlined.PictureInPictureAlt
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.findActivity
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ListBottomPadding
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.MainMenuButton
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.SealBadge
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.TabTopBar
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.hasCameraPermission
import co.peacehaven.hey.ui.hasMicPermission
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.voice.VoiceStyle
import kotlinx.coroutines.delay
import org.webrtc.EglBase
import org.webrtc.RendererCommon
import org.webrtc.SurfaceViewRenderer
import org.webrtc.VideoTrack

// ---- Calls tab: history ------------------------------------------------------------------

@Composable
fun CallsScreen(vm: HeyViewModel) {
    LaunchedEffect(Unit) { vm.refreshCalls(); delay(400); vm.markCallsSeen() }
    val calls = vm.callHistory

    Column(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        TabTopBar("Calls") { MainMenuButton(vm) }

        if (calls.isEmpty()) {
            EmptyState(Icons.Outlined.Call, "No calls yet", "Start a voice or video call from any chat.")
        } else {
            LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = ListBottomPadding) {
                items(calls, key = { it.id }) { c -> CallRow(vm, c) }
            }
        }
    }
}

@Composable
private fun CallRow(vm: HeyViewModel, c: Call) {
    val p = c.person
    val otherId = if (c.incoming) c.callerId else c.calleeId
    val name = p?.name ?: vm.contact(otherId)?.name ?: "Unknown"
    val missed = c.incoming && c.status == "missed"
    val (icon, direction) = when {
        missed -> Icons.AutoMirrored.Outlined.CallMissed to "Missed"
        c.incoming -> Icons.AutoMirrored.Outlined.CallReceived to "Incoming"
        else -> Icons.AutoMirrored.Outlined.CallMade to "Outgoing"
    }
    val detail = buildString {
        val day = dayLabel(c.createdAt)
        val clock = clockTime(c.createdAt)
        append(listOf(day, clock).filter { it.isNotBlank() }.joinToString(", "))
        if (c.status == "ended" || c.status == "connected") {
            val a = parseTime(c.answeredAt)
            val e = parseTime(c.endedAt)
            if (a != null && e != null) append(" · " + durationText((e.toEpochMilli() - a.toEpochMilli()).coerceAtLeast(0)))
        }
    }
    val canCall = vm.isConnected(otherId) && !vm.isSelf(otherId)

    ListRow(
        title = { RowTitle(name, p?.verified == true, color = if (missed) HeyColors.Danger else HeyColors.Ink) },
        onClick = { vm.open(Screen.Profile(otherId)) },
        leading = { AvatarImage(otherId, name, p?.hasAvatar == true, { vm.avatar(it) }, HeySpace.ListAvatar) },
        subtitle = {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(
                    icon,
                    contentDescription = direction + if (c.isVideo) " video call" else " voice call",
                    tint = if (missed) HeyColors.Danger else HeyColors.Slate,
                    modifier = Modifier.size(16.dp),
                )
                Spacer(Modifier.width(6.dp))
                RowSubtitle(detail)
            }
        },
        trailing = {
            if (canCall) {
                IconBtn(
                    if (c.isVideo) Icons.Outlined.Videocam else Icons.Outlined.Call,
                    if (c.isVideo) "Video call $name" else "Voice call $name",
                    { vm.startCall(otherId, c.isVideo) },
                    tint = HeyColors.Cobalt,
                )
            }
        },
    )
}

// ---- the call itself (overlay) ----------------------------------------------------------------

@Composable
fun CallScreen(vm: HeyViewModel, call: Call) {
    StatusBarIcons(darkIcons = false)
    val context = LocalContext.current
    val person = call.person
    val otherId = if (call.incoming) call.callerId else call.calleeId
    val name = person?.name ?: vm.contact(otherId)?.name ?: "Hey call"
    val ringing = call.status == "ringing"
    val connected = call.status == "connected"
    var granted by remember { mutableStateOf(context.hasMicPermission() && (!call.isVideo || context.hasCameraPermission())) }
    var denied by remember { mutableStateOf(false) }
    var accepted by remember(call.id) { mutableStateOf(!call.incoming) }
    // Night 2: a call answered from the notification arrives here already "connected" with accepted still false, so
    // the microphone was never asked for, media was never started and no "Allow microphone" button showed. Being
    // connected counts as accepted. Keyed on the call: a new call never inherits the last one's answer.
    val acceptedNow = accepted || connected

    val permissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        granted = result.values.all { it }
        if (!granted) denied = true
    }
    val needed = remember(call.isVideo) {
        if (call.isVideo) arrayOf(Manifest.permission.RECORD_AUDIO, Manifest.permission.CAMERA) else arrayOf(Manifest.permission.RECORD_AUDIO)
    }

    // Caller: ask right away. Callee: ask once they accept.
    LaunchedEffect(acceptedNow) {
        if (acceptedNow && !granted) permissions.launch(needed)
    }
    LaunchedEffect(acceptedNow, granted) {
        if (acceptedNow && granted) vm.callMediaReady()
    }
    LaunchedEffect(denied) {
        if (denied) {
            vm.showToast("Microphone / camera permission is needed for calls")
            if (call.incoming) vm.declineCall() else vm.endCall()
        }
    }

    BackHandler { if (ringing && call.incoming) vm.declineCall() else vm.endCall() }

    // Connected timer
    var seconds by remember { mutableLongStateOf(0L) }
    LaunchedEffect(connected) {
        val start = parseTime(call.answeredAt)?.toEpochMilli() ?: System.currentTimeMillis()
        while (connected) {
            seconds = (System.currentTimeMillis() - start) / 1000
            delay(1000)
        }
    }

    val calls = vm.calls
    val remote = if (connected && call.isVideo) calls.remoteVideo else null
    val local = if (acceptedNow && call.isVideo) calls.localVideo else null
    val muted = calls.muted
    val speaker = calls.speaker
    val cameraOff = calls.cameraOff
    val linkState = calls.state
    val isFrontCamera = calls.isFrontCamera

    // ---- voice mask (5.1 §2): said only when it is really working ----
    val style = calls.voiceStyle
    var maskOpen by remember { mutableStateOf(false) }
    var maskWorking by remember { mutableStateOf(false) }
    var maskChecked by remember { mutableStateOf(false) }
    LaunchedEffect(connected, style) {
        maskChecked = false
        var waited = 0
        while (connected && style != VoiceStyle.OFF) {
            maskWorking = calls.maskWorking()
            if (waited >= 3) maskChecked = true // give the audio path a moment to start before warning
            waited++
            delay(1000)
        }
        maskWorking = false
    }
    val maskLine: String? = when {
        style == VoiceStyle.OFF -> if (call.isVideo) "Voice mask: Off" else null
        !calls.maskSupported -> "Voice mask applies to voice notes on this phone"
        maskWorking -> "Voice mask: ${style.label}"
        connected && maskChecked -> "Voice mask isn't running — they hear your real voice"
        else -> "Voice mask: ${style.label}"
    }

    // PiP mode: show only the remote video, no controls
    val activity = context.findActivity() as? MainActivity
    val isInPip = activity?.isInPipMode == true

    val status = when {
        ringing && call.incoming -> "Incoming ${if (call.isVideo) "video" else "voice"} call"
        ringing -> "Calling…"
        connected -> if (linkState == "Connected") durationText(seconds * 1000) else linkState
        else -> "Ending…"
    }
    // What TalkBack says for the status (ACCESSIBILITY.md A11). The same words, except that once the call is
    // connected it says "Connected" rather than the running time — the time changes every second, and a live region
    // that changed every second would talk over the call.
    val spokenStatus = if (connected && linkState == "Connected") "Connected" else status

    // In PiP mode, show only the remote video — no controls, no overlays
    if (isInPip) {
        Box(Modifier.fillMaxSize().background(HeyColors.Navy950)) {
            if (remote != null) {
                VideoView(remote, calls.eglBase, mirror = false, modifier = Modifier.fillMaxSize())
            } else {
                Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    T(name, size = 16.sp, color = Color.White, weight = FontWeight.SemiBold, align = TextAlign.Center, maxLines = 1)
                }
            }
        }
        return
    }

    Box(
        Modifier
            .fillMaxSize()
            .background(HeyColors.Navy950)
            .drawBehind {
                if (remote == null) {
                    drawRect(
                        Brush.radialGradient(
                            colors = listOf(HeyColors.InkSoft, HeyColors.Navy950),
                            center = Offset(size.width / 2f, size.height * 0.3f),
                            radius = size.maxDimension * 0.6f,
                        )
                    )
                }
            }
    ) {
        if (remote != null) {
            VideoView(remote, calls.eglBase, mirror = false, modifier = Modifier.fillMaxSize())
            // Scrims so the name and controls stay readable over video.
            Box(
                Modifier.fillMaxWidth().height(200.dp).align(Alignment.TopCenter)
                    .background(Brush.verticalGradient(listOf(Color.Black.copy(alpha = 0.55f), Color.Transparent)))
            )
            Box(
                Modifier.fillMaxWidth().height(220.dp).align(Alignment.BottomCenter)
                    .background(Brush.verticalGradient(listOf(Color.Transparent, Color.Black.copy(alpha = 0.55f))))
            )
        }

        Column(
            Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding().padding(horizontal = 20.dp, vertical = 16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Spacer(Modifier.height(if (remote != null) 8.dp else 56.dp))
            if (remote == null) {
                AvatarImage(otherId, name, person?.hasAvatar == true, { vm.avatar(it) }, 112.dp, ring = HeyColors.Navy950)
                Spacer(Modifier.height(20.dp))
            }
            Row(verticalAlignment = Alignment.CenterVertically) {
                T(
                    name,
                    Modifier.weight(1f, fill = false),
                    size = 28.sp,
                    family = Display,
                    weight = FontWeight.Bold,
                    color = Color.White,
                    align = TextAlign.Center,
                    maxLines = 1,
                    letterSpacing = (-0.3).sp,
                )
                if (person?.verified == true) SealBadge(20.dp, Modifier.padding(start = 8.dp), color = HeyColors.BrassBright)
            }
            T(
                status,
                Modifier.padding(top = 6.dp).semantics {
                    contentDescription = spokenStatus
                    liveRegion = LiveRegionMode.Polite // announced when it changes: ringing → connected → ending
                },
                size = 15.sp, color = HeyColors.OnDarkMuted, maxLines = 1,
            )
            if (maskLine != null && !(ringing && call.incoming)) {
                // video calls have no room for one more round control: the line itself opens the mask picker
                Row(
                    Modifier.padding(top = 6.dp).clip(RoundedCornerShape(12.dp))
                        .clickable(role = Role.Button, onClickLabel = "Choose a voice style") { maskOpen = true }
                        .padding(horizontal = 8.dp, vertical = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Icon(Icons.Outlined.TheaterComedy, contentDescription = null, tint = HeyColors.OnDarkMuted, modifier = Modifier.size(14.dp))
                    T(maskLine, size = 13.sp, color = if (maskLine.startsWith("Voice mask isn't")) HeyColors.Alert else HeyColors.OnDarkMuted, maxLines = 2, align = TextAlign.Center)
                }
            }

            Spacer(Modifier.weight(1f))

            if (local != null) {
                Box(
                    Modifier.align(Alignment.End).width(104.dp).height(148.dp).clip(RoundedCornerShape(16.dp)).background(HeyColors.InkSoft)
                ) {
                    if (!cameraOff) VideoView(local, calls.eglBase, mirror = isFrontCamera, modifier = Modifier.fillMaxSize(), overlay = true)
                }
                Spacer(Modifier.height(16.dp))
            }

            if (!granted && acceptedNow) {
                HeyButton(
                    "Allow microphone${if (call.isVideo) " and camera" else ""}",
                    onClick = { permissions.launch(needed) },
                    variant = Variant.WHITE,
                    small = true,
                )
                Spacer(Modifier.height(16.dp))
            }

            if (ringing && call.incoming) {
                Row(
                    Modifier.fillMaxWidth().padding(bottom = 24.dp),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.Top,
                ) {
                    LabeledCallButton(Icons.Outlined.CallEnd, "Decline", HeyColors.Danger) { vm.declineCall() }
                    LabeledCallButton(
                        if (call.isVideo) Icons.Outlined.Videocam else Icons.Outlined.Call,
                        "Accept",
                        HeyColors.Online,
                    ) { accepted = true; vm.answerCall() }
                }
            } else {
                // End call sits on its own row under the controls, as on iOS (CallScreen.swift). In one row, a video
                // call needed five 48 dp controls + the 64 dp End button + spacing + padding ≈ 404 dp, which is wider
                // than a 360 dp or 393 dp phone: the row overflowed and the End button — the one control that must
                // always be whole — lost a third of itself off the edge (ACCESSIBILITY.md A3). The widest row now is
                // four controls, 236 dp.
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Row(
                        Modifier
                            .clip(RoundedCornerShape(32.dp))
                            .background(Color.White.copy(alpha = 0.08f))
                            .padding(horizontal = 10.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        CallControl(if (muted) Icons.Outlined.MicOff else Icons.Outlined.Mic, if (muted) "Unmute" else "Mute", active = muted) { calls.toggleMute() }
                        CallControl(Icons.AutoMirrored.Outlined.VolumeUp, if (speaker) "Turn speaker off" else "Turn speaker on", active = speaker) { calls.toggleSpeaker() }
                        if (!call.isVideo) {
                            CallControl(Icons.Outlined.TheaterComedy, if (style == VoiceStyle.OFF) "Voice mask" else "Voice mask: ${style.label}", active = style != VoiceStyle.OFF) { maskOpen = true }
                        }
                        if (call.isVideo) {
                            CallControl(
                                if (cameraOff) Icons.Outlined.VideocamOff else Icons.Outlined.Videocam,
                                if (cameraOff) "Turn camera on" else "Turn camera off",
                                active = cameraOff,
                            ) { calls.toggleCamera() }
                            CallControl(Icons.Outlined.Cameraswitch, "Switch camera", active = false) { calls.switchCamera() }
                            CallControl(Icons.Outlined.PictureInPictureAlt, "Minimise", active = false) {
                                activity?.enterPipIfVideoCall()
                            }
                        }
                    }
                    Spacer(Modifier.height(16.dp))
                    RoundCallButton(Icons.Outlined.CallEnd, "End call", HeyColors.Danger, 64.dp) { vm.endCall() }
                    Spacer(Modifier.height(8.dp))
                }
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.TopCenter).statusBarsPadding().padding(top = 12.dp))
    }

    if (maskOpen) {
        MaskSheet(
            style,
            footnote = if (calls.maskSupported) "Changes your voice for the rest of this call, on this phone, before it's sent."
            else "Voice mask applies to voice notes on this phone: its calling engine can't change your voice live.",
            onPick = { vm.setCallVoiceStyle(it); maskOpen = false },
            onDismiss = { maskOpen = false },
        )
    }
}

/** A 48 dp control in the call bar. [active] = the state is on (muted, speaker on, camera off): white fill, ink icon. */
@Composable
private fun CallControl(icon: ImageVector, label: String, active: Boolean, onClick: () -> Unit) {
    Box(
        Modifier
            .size(48.dp)
            .clip(CircleShape)
            .background(if (active) Color.White else Color.White.copy(alpha = 0.10f))
            .clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = label, tint = if (active) HeyColors.Ink else Color.White, modifier = Modifier.size(22.dp))
    }
}

@Composable
private fun RoundCallButton(icon: ImageVector, label: String, bg: Color, size: Dp, onClick: () -> Unit) {
    Box(
        Modifier.size(size).clip(CircleShape).background(bg).clickable(role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = label, tint = Color.White, modifier = Modifier.size(size * 0.42f))
    }
}

/** Incoming call: a 68 dp round button with its label underneath. */
@Composable
private fun LabeledCallButton(icon: ImageVector, label: String, bg: Color, onClick: () -> Unit) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        RoundCallButton(icon, label, bg, 68.dp, onClick)
        Spacer(Modifier.height(10.dp))
        // The button above already says [label]; without this TalkBack reads it twice ("Decline… Decline", A12).
        T(label, Modifier.clearAndSetSemantics {}, size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.OnDarkMuted)
    }
}

/** Renders a WebRTC video track. [mirror] should be true only for the local preview when the front camera is active. */
@Composable
private fun VideoView(track: VideoTrack, eglBase: EglBase, mirror: Boolean, modifier: Modifier = Modifier, overlay: Boolean = false) {
    AndroidView(
        modifier = modifier,
        factory = { ctx ->
            SurfaceViewRenderer(ctx).apply {
                init(eglBase.eglBaseContext, null)
                setMirror(mirror)
                setScalingType(RendererCommon.ScalingType.SCALE_ASPECT_FILL)
                setEnableHardwareScaler(true)
                if (overlay) setZOrderMediaOverlay(true)
            }
        },
        update = { view ->
            // Update mirror state when camera switches (front ↔ back)
            view.setMirror(mirror)
            val previous = view.tag as? VideoTrack
            if (previous !== track) {
                runCatching { previous?.removeSink(view) }
                runCatching { track.addSink(view) }
                view.tag = track
            }
        },
        onRelease = { view ->
            runCatching { (view.tag as? VideoTrack)?.removeSink(view) }
            view.release()
        },
    )
}
