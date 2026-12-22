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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.CallMade
import androidx.compose.material.icons.automirrored.outlined.CallMissed
import androidx.compose.material.icons.automirrored.outlined.CallReceived
import androidx.compose.material.icons.automirrored.outlined.VolumeUp
import androidx.compose.material.icons.outlined.AddIcCall
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.CallEnd
import androidx.compose.material.icons.outlined.Cameraswitch
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.MicOff
import androidx.compose.material.icons.outlined.Person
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
import androidx.compose.ui.semantics.heading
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
import co.peacehaven.hey.Tab
import co.peacehaven.hey.firstOf
import co.peacehaven.hey.net.Call
import co.peacehaven.hey.net.clockTime
import co.peacehaven.hey.net.dayLabel
import co.peacehaven.hey.net.durationText
import co.peacehaven.hey.net.parseTime
import androidx.compose.material.icons.outlined.PictureInPictureAlt
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.findActivity
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.Fab
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ListBottomPadding
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.MainMenuButton
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.SealBadge
import co.peacehaven.hey.ui.SearchField
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.SkeletonList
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
    // Night 3 (IU4 parity): skeleton rows until this tab's own refresh has answered (the VM has no "calls loaded"
    // flag), so "No calls yet" doesn't flash before the history arrives. launchSafe never throws: a failed load
    // still ends in the empty state.
    var loaded by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.refreshCalls().join(); loaded = true; delay(400); vm.markCallsSeen() }
    val calls = vm.callHistory
    var actionsFor by remember { mutableStateOf<Call?>(null) }
    var picker by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            TabTopBar("Calls") { MainMenuButton(vm) }

            if (calls.isEmpty() && !loaded) {
                SkeletonList(count = 5, lines = 2, label = "Loading your calls…")
            } else if (calls.isEmpty()) {
                // Night 3: the empty tab was a dead end (it said "from any chat" and offered nothing). It now starts a
                // call right here, like the New chat / New group buttons on the other tabs.
                EmptyState(
                    Icons.Outlined.Call, "No calls yet", "Start a voice or video call from any chat.",
                    actionLabel = "Start a call", onAction = { picker = true },
                )
            } else {
                // Night 3: grouped under day headings (Today, Yesterday, …) so each row only needs the time — the day
                // used to take half of every subtitle and pushed the length off the end on a 320 dp phone.
                val byDay = remember(calls) { calls.groupBy { dayLabel(it.createdAt).ifBlank { "Earlier" } } }
                LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = listState, contentPadding = ListBottomPadding) {
                    byDay.forEach { (day, list) ->
                        item(key = "day:$day") { SectionHeader(day) }
                        items(list, key = { it.id }) { c -> CallRow(vm, c, onLongPress = { actionsFor = c }, modifier = Modifier.animateItem()) }
                    }
                }
            }
        }
        // One FAB per tab (Kit.kt): Chats, Groups and People had one; Calls had no way to place a call from here.
        // Not on the empty tab, whose "Start a call" button already says the same (walk 20: two buttons, one action).
        if (calls.isNotEmpty()) Fab(Icons.Outlined.AddIcCall, "New call", { picker = true }, Modifier.align(Alignment.BottomEnd), text = "New call", expanded = listState.firstVisibleItemIndex == 0)
    }

    val act = actionsFor
    if (act != null) CallActionsSheet(vm, act, onDismiss = { actionsFor = null })
    if (picker) NewCallSheet(vm, onDismiss = { picker = false })
}

private fun otherIdOf(c: Call): String = if (c.incoming) c.callerId else c.calleeId

private fun nameOf(vm: HeyViewModel, c: Call): String = c.person?.name ?: vm.contact(otherIdOf(c))?.name ?: "Unknown"

private fun canCall(vm: HeyViewModel, userId: String): Boolean = vm.isConnected(userId) && !vm.isSelf(userId)

/**
 * What happened, in a word, when the arrow alone doesn't say it: "Missed", "No answer", "Declined"; null for a call
 * that was answered (the arrow says which way it went, the length says it connected).
 */
internal fun callOutcome(incoming: Boolean, status: String): String? = when (status) {
    "missed" -> if (incoming) "Missed" else "No answer"
    "declined" -> "Declined"
    else -> null
}

@Composable
private fun CallRow(vm: HeyViewModel, c: Call, onLongPress: () -> Unit, modifier: Modifier = Modifier) {
    val p = c.person
    val otherId = otherIdOf(c)
    val name = nameOf(vm, c)
    val missed = c.incoming && c.status == "missed"
    val (icon, direction) = when {
        missed -> Icons.AutoMirrored.Outlined.CallMissed to "Missed"
        c.incoming -> Icons.AutoMirrored.Outlined.CallReceived to "Incoming"
        else -> Icons.AutoMirrored.Outlined.CallMade to "Outgoing"
    }
    val outcome = callOutcome(c.incoming, c.status)
    val length = if (c.status == "ended" || c.status == "connected") {
        val a = parseTime(c.answeredAt)
        val e = parseTime(c.endedAt)
        if (a != null && e != null) durationText((e.toEpochMilli() - a.toEpochMilli()).coerceAtLeast(0)) else null
    } else null
    // Night 3 (as on iPhone, 8.1): the word is shown, not only the red colour — "Missed · 11:43 PM", "No answer · …".
    val detail = listOfNotNull(outcome, clockTime(c.createdAt).ifBlank { null }, length).joinToString(" · ")
    val kind = if (c.isVideo) "video call" else "voice call"
    val spoken = listOfNotNull(
        when (outcome) { null -> "$direction $kind"; "Missed" -> "Missed $kind"; else -> "$direction $kind, ${outcome.lowercase()}" },
        dayLabel(c.createdAt).ifBlank { null }, clockTime(c.createdAt).ifBlank { null }, length,
    ).joinToString(", ")
    val callable = canCall(vm, otherId)

    ListRow(
        modifier = modifier,
        title = { RowTitle(name, p?.verified == true, color = if (missed) HeyColors.Danger else HeyColors.Ink) },
        // As on iPhone: a tap opens the chat with them (where calls live), or their profile if you aren't connected.
        onClick = { if (callable) vm.open(Screen.Chat(otherId)) else vm.open(Screen.Profile(otherId)) },
        onLongClick = onLongPress,
        leading = { AvatarImage(otherId, name, p?.hasAvatar == true, { vm.avatar(it) }, HeySpace.ListAvatar, version = vm.avatarVersion) },
        subtitle = {
            Row(Modifier.clearAndSetSemantics { contentDescription = spoken }, verticalAlignment = Alignment.CenterVertically) {
                Icon(icon, contentDescription = null, tint = if (missed) HeyColors.Danger else HeyColors.Slate, modifier = Modifier.size(16.dp))
                Spacer(Modifier.width(6.dp))
                RowSubtitle(detail, color = if (missed) HeyColors.Danger else HeyColors.Slate)
            }
        },
        trailing = {
            if (callable) {
                IconBtn(
                    if (c.isVideo) Icons.Outlined.Videocam else Icons.Outlined.Call,
                    when {
                        missed -> "Call $name back"
                        c.isVideo -> "Video call $name"
                        else -> "Voice call $name"
                    },
                    { vm.startCall(otherId, c.isVideo) },
                    tint = HeyColors.Cobalt,
                )
            }
        },
    )
}

/** The name line at the top of a sheet about one person. */
@Composable
private fun PersonSheetTitle(vm: HeyViewModel, id: String, name: String, hasAvatar: Boolean) {
    Row(
        Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 4.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        AvatarImage(id, name, hasAvatar, { vm.avatar(it) }, 40.dp, version = vm.avatarVersion)
        T(name, Modifier.weight(1f).semantics { heading() }, size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink, maxLines = 1)
    }
}

/** Long-press on a call: the same four choices as on iPhone (voice, video, message, profile). */
@Composable
private fun CallActionsSheet(vm: HeyViewModel, c: Call, onDismiss: () -> Unit) {
    val otherId = otherIdOf(c)
    val name = nameOf(vm, c)
    val callable = canCall(vm, otherId)
    HeySheet(onDismiss = onDismiss) {
        PersonSheetTitle(vm, otherId, name, c.person?.hasAvatar == true)
        if (callable) {
            SettingsRow(Icons.Outlined.Call, "Voice call", onClick = { onDismiss(); vm.startCall(otherId, false) })
            SettingsRow(Icons.Outlined.Videocam, "Video call", onClick = { onDismiss(); vm.startCall(otherId, true) })
            SettingsRow(Icons.Outlined.ChatBubbleOutline, "Message", onClick = { onDismiss(); vm.open(Screen.Chat(otherId)) })
        }
        SettingsRow(Icons.Outlined.Person, "View profile", onClick = { onDismiss(); vm.open(Screen.Profile(otherId)) })
    }
}

/** New call: your connections, each with a voice and a video button. Search appears once the list is long. */
@Composable
private fun NewCallSheet(vm: HeyViewModel, onDismiss: () -> Unit) {
    var query by remember { mutableStateOf("") }
    val people = vm.conversations.map { it.contact }.filter { !vm.isSelf(it.id) }.sortedBy { it.name.lowercase() }
    val q = query.trim()
    val shown = if (q.isEmpty()) people else people.filter { it.name.contains(q, ignoreCase = true) || (it.username ?: "").contains(q, ignoreCase = true) }
    HeySheet(onDismiss = onDismiss, title = "New call") {
        if (people.isEmpty()) {
            T(
                "You can call people you're connected with. Connect with someone on the People tab first.",
                Modifier.padding(horizontal = HeySpace.Gutter, vertical = 12.dp),
                size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 20.sp,
            )
            HeyButton(
                "Go to People",
                onClick = { onDismiss(); vm.tab = Tab.PEOPLE },
                modifier = Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
            )
        } else {
            if (people.size > 6) SearchField(query, { query = it }, "Search people", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 6.dp))
            LazyColumn(Modifier.fillMaxWidth().heightIn(max = 460.dp)) {
                items(shown, key = { it.id }) { p ->
                    val uname = p.username
                    ListRow(
                        title = { RowTitle(p.name, verified = p.verified) },
                        subtitle = if (!uname.isNullOrBlank()) ({ RowSubtitle("@$uname") }) else null,
                        leading = { AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, version = vm.avatarVersion) },
                        trailing = {
                            Row {
                                IconBtn(Icons.Outlined.Call, "Voice call ${p.name}", { onDismiss(); vm.startCall(p.id, false) }, tint = HeyColors.Cobalt)
                                IconBtn(Icons.Outlined.Videocam, "Video call ${p.name}", { onDismiss(); vm.startCall(p.id, true) }, tint = HeyColors.Cobalt)
                            }
                        },
                        onClick = null,
                    )
                }
                if (shown.isEmpty()) {
                    item(key = "nomatch") {
                        T("No one matches “$q”.", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 12.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                    }
                }
            }
        }
    }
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
            // Night 3: say what is missing and where to turn it on — "permission is needed" told nobody what to do.
            vm.showToast(
                if (call.isVideo) "Video calls need the microphone and camera. You can allow them in your phone's Settings › Apps › Hey."
                else "Calls need the microphone. You can allow it in your phone's Settings › Apps › Hey."
            )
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
        connected && maskChecked -> "Voice mask isn't running, so they hear your real voice"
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
            // Night 3: Minimise (picture-in-picture, video calls only) moved from the control row to the top-left
            // corner, where iPhone has it (CallScreen.swift topBar) — it isn't a call control, and five controls with
            // labels don't fit a 320 dp row. The 48 dp slot is kept on voice calls so the name doesn't jump.
            Box(Modifier.fillMaxWidth().height(48.dp)) {
                if (call.isVideo && acceptedNow && !(ringing && call.incoming) && activity != null) {
                    IconBtn(Icons.Outlined.PictureInPictureAlt, "Minimise call", { activity.enterPipIfVideoCall() }, tint = Color.White)
                }
            }
            Spacer(Modifier.height(if (remote != null) 0.dp else 16.dp))
            if (remote == null) {
                AvatarImage(otherId, name, person?.hasAvatar == true, { vm.avatar(it) }, 112.dp, ring = HeyColors.Navy950, version = vm.avatarVersion)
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
                // A dropped link is the one status that needs noticing: Alert (an existing token), not the quiet grey.
                size = 15.sp, color = if (connected && linkState != "Connected" && linkState != "Connecting…") HeyColors.Alert else HeyColors.OnDarkMuted, maxLines = 1,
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
                // Night 3: why before the system prompt — the button alone didn't say what the access is for.
                val them = firstOf(name)
                T(
                    if (call.isVideo) "Hey needs your microphone and camera so $them can hear and see you. Nothing is recorded."
                    else "Hey needs your microphone so $them can hear you. Nothing is recorded.",
                    Modifier.padding(horizontal = 12.dp, vertical = 0.dp),
                    size = HeyType.Secondary, color = Color.White, align = TextAlign.Center, lineHeight = 20.sp,
                )
                Spacer(Modifier.height(12.dp))
                HeyButton(
                    "Allow microphone${if (call.isVideo) " and camera" else ""}",
                    onClick = { permissions.launch(needed) },
                    variant = Variant.WHITE,
                    small = true,
                )
                Spacer(Modifier.height(20.dp))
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
                // Night 3: every control has its word under it, as on iPhone (RoundControl) — an icon-only row of
                // white circles asked a first-time caller to guess which one was the speaker. 56 dp circles in 64 dp
                // columns: four (video) fit 280 dp, the width there is on a 320 dp phone; three (voice) get 80 dp each.
                val columnWidth = if (call.isVideo) 64.dp else 80.dp
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(4.dp),
                        verticalAlignment = Alignment.Top,
                    ) {
                        CallControl(
                            if (muted) Icons.Outlined.MicOff else Icons.Outlined.Mic,
                            label = if (muted) "Unmute" else "Mute", spoken = if (muted) "Unmute" else "Mute",
                            active = muted, width = columnWidth,
                        ) { calls.toggleMute() }
                        CallControl(
                            Icons.AutoMirrored.Outlined.VolumeUp,
                            label = "Speaker", spoken = if (speaker) "Turn speaker off" else "Turn speaker on",
                            active = speaker, width = columnWidth,
                        ) { calls.toggleSpeaker() }
                        if (!call.isVideo) {
                            CallControl(
                                Icons.Outlined.TheaterComedy,
                                label = "Voice mask", spoken = if (style == VoiceStyle.OFF) "Voice mask" else "Voice mask: ${style.label}",
                                active = style != VoiceStyle.OFF, width = columnWidth,
                            ) { maskOpen = true }
                        }
                        if (call.isVideo) {
                            CallControl(
                                if (cameraOff) Icons.Outlined.VideocamOff else Icons.Outlined.Videocam,
                                label = if (cameraOff) "Camera on" else "Camera off", spoken = if (cameraOff) "Turn camera on" else "Turn camera off",
                                active = cameraOff, width = columnWidth,
                            ) { calls.toggleCamera() }
                            CallControl(Icons.Outlined.Cameraswitch, label = "Flip", spoken = "Switch camera", active = false, width = columnWidth) { calls.switchCamera() }
                        }
                    }
                    Spacer(Modifier.height(20.dp))
                    LabeledCallButton(Icons.Outlined.CallEnd, "End", HeyColors.Danger, spoken = "End call") { vm.endCall() }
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

/**
 * A call control: a 56 dp circle with its [label] underneath; the whole column is the button. [active] = the state is
 * on (muted, speaker on, camera off): white fill, ink icon. [spoken] is what TalkBack says (the action, e.g. "Turn
 * speaker off"); the visible [label] is the short word, so the two are not read twice.
 */
@Composable
private fun CallControl(icon: ImageVector, label: String, spoken: String, active: Boolean, width: Dp, onClick: () -> Unit) {
    Column(
        Modifier
            .width(width)
            .clip(RoundedCornerShape(16.dp))
            .clickable(role = Role.Button, onClick = onClick)
            .semantics { contentDescription = spoken }
            .padding(vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Box(
            Modifier
                .size(56.dp)
                .clip(CircleShape)
                .background(if (active) Color.White else Color.White.copy(alpha = 0.14f)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(icon, contentDescription = null, tint = if (active) HeyColors.Ink else Color.White, modifier = Modifier.size(24.dp))
        }
        Spacer(Modifier.height(6.dp))
        T(label, Modifier.clearAndSetSemantics {}, size = 12.sp, color = Color.White, maxLines = 1, align = TextAlign.Center)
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

/** Accept / Decline / End: a 68 dp round button with its label underneath. [spoken] defaults to the label. */
@Composable
private fun LabeledCallButton(icon: ImageVector, label: String, bg: Color, spoken: String = label, onClick: () -> Unit) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        RoundCallButton(icon, spoken, bg, 68.dp, onClick)
        Spacer(Modifier.height(8.dp))
        // The button above already says [spoken]; without this TalkBack reads it twice ("Decline… Decline", A12).
        // White, like the control labels: OnDarkMuted grey sat over live video with only a scrim behind it.
        T(label, Modifier.clearAndSetSemantics {}, size = HeyType.Secondary, weight = FontWeight.Medium, color = Color.White)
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
