package co.peacehaven.hey.ui.screens

import android.Manifest
import android.content.Intent
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.scaleIn
import androidx.compose.animation.scaleOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.InsertDriveFile
import androidx.compose.material.icons.automirrored.outlined.Send
import androidx.compose.material.icons.outlined.AttachFile
import androidx.compose.material.icons.outlined.Block
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.Done
import androidx.compose.material.icons.outlined.DoneAll
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.ErrorOutline
import androidx.compose.material.icons.outlined.Key
import androidx.compose.material.icons.outlined.KeyboardArrowDown
import androidx.compose.material.icons.outlined.Flag
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.LooksOne
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Pause
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.PushPin
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.TheaterComedy
import androidx.compose.material.icons.outlined.Timer
import androidx.compose.material.icons.outlined.Videocam
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import co.peacehaven.hey.ChatRef
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.crypto.Opened
import co.peacehaven.hey.disappearLabel
import co.peacehaven.hey.links.LinkAnalyser
import co.peacehaven.hey.net.Message
import co.peacehaven.hey.net.parseTime
import co.peacehaven.hey.scheduleLabel
import co.peacehaven.hey.net.clockTime
import co.peacehaven.hey.net.dayLabel
import co.peacehaven.hey.net.durationText
import co.peacehaven.hey.net.lastSeenText
import co.peacehaven.hey.net.sizeText
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.BarCipher
import co.peacehaven.hey.ui.CipherField
import co.peacehaven.hey.ui.CipherPreset
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.FollowEndWhileKeyboardOpens
import co.peacehaven.hey.ui.HeyHaptic
import co.peacehaven.hey.ui.rememberAnimationsRemoved
import co.peacehaven.hey.ui.rememberHaptics
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.RemoteImage
import co.peacehaven.hey.ui.ReportSheet
import co.peacehaven.hey.ui.ReportTarget
import co.peacehaven.hey.ui.SealBadge
import co.peacehaven.hey.ui.SealMark
import co.peacehaven.hey.ui.SheetAction
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.UnreadBadge
import co.peacehaven.hey.ui.hasMicPermission
import co.peacehaven.hey.ui.longPressOnly
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono
import co.peacehaven.hey.verify.ViewOnceFlag
import co.peacehaven.hey.voice.MaskedRecorder
import co.peacehaven.hey.voice.VoiceStyle
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File

// ---- chat-only tokens ------------------------------------------------------------------------------

/** Widest a bubble may get (~78% of a typical phone width). */
private val MaxBubble = 300.dp
private val ImageW = 240.dp
private val ImageH = 280.dp
/** Read ticks on my (ink) bubbles: a light cobalt that stays readable on dark. */
private val ReadOnDark = Color(0xFF8FB4FF)
private val OnInkMuted = Color.White.copy(alpha = 0.7f)
private val VideoPurple = Color(0xFF7A4CC2)
private val DocGreen = Color(0xFF1E9E62)

/**
 * 18 dp corners; the tail side gets a 4 dp corner only on the last bubble of a run.
 *
 * Night 3: inside a run the sender's side is drawn 6 dp where one bubble meets the next ([joinedAbove] / not [tail]),
 * so a run of messages reads as one block from one person — the WhatsApp / iMessage grouping — instead of a stack
 * of identical pills where only the side says who wrote what.
 */
private fun bubbleShape(mine: Boolean, tail: Boolean, joinedAbove: Boolean = false): RoundedCornerShape {
    val big = 18.dp
    val top = if (joinedAbove) 6.dp else big
    val bottom = if (tail) 4.dp else 6.dp
    return if (mine) RoundedCornerShape(topStart = big, topEnd = top, bottomEnd = bottom, bottomStart = big)
    else RoundedCornerShape(topStart = top, topEnd = big, bottomEnd = big, bottomStart = bottom)
}

/**
 * Night 3: a text message on its way out, shown at once in the thread (the composer empties the moment Send is
 * pressed, but the real message only appears when the server has answered — on a slow line that was seconds of
 * nothing). It leaves this list when the real message arrives; if the send fails it stays, red, with Retry.
 * Lives only on this screen: Hey has no outbox (8.0), and nothing here is written to disk.
 */
private class Outgoing(val key: Long, val text: String, val before: Set<Long>, val time: String) {
    var failed by mutableStateOf(false)
}

/** The [outgoing] texts not yet matched, one to one, by a message of mine in [messages] that wasn't there before. */
private fun unsettled(outgoing: List<Outgoing>, messages: List<Message>, myId: String?, vm: HeyViewModel): List<Outgoing> {
    if (outgoing.isEmpty()) return emptyList()
    val used = HashSet<Long>()
    return outgoing.filter { o ->
        if (o.failed) return@filter true
        val hit = messages.lastOrNull { m ->
            m.id !in used && m.id !in o.before && m.senderId == myId && (vm.openedOf(m) as? Opened.Ok)?.plain?.text == o.text
        }
        if (hit != null) used += hit.id
        hit == null
    }
}

/** Night 3 (as on iPhone): the first of the [n] newest messages from [from] — where "N unread messages" goes. */
private fun unreadStartOf(list: List<Message>, from: String, n: Int): Long? {
    if (n <= 0) return null
    val incoming = list.filter { it.senderId == from && !it.scheduled }
    if (incoming.isEmpty()) return null
    return incoming[maxOf(0, incoming.size - n)].id
}

/** Scroll bookkeeping kept out of Compose state on purpose: writing it redraws nothing. */
private class EndTracker {
    /** The end of the list was on screen the last time the list held still (not counting a change in its length). */
    var atEnd = true
    var count = -1
    /** How many messages / pending texts the follow logic has already seen. */
    var seen = 0
    var outSeen = 0
}

@Composable
fun ChatScreen(vm: HeyViewModel, userId: String) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    val context = LocalContext.current
    val haptics = LocalHapticFeedback.current
    val self = vm.isSelf(userId)
    val contact = vm.contact(userId)
    val name = if (self) "You" else contact?.name ?: "Contact"
    val first = contact?.first ?: "them"
    val thread = vm.threads[userId]
    val messages = vm.visible(thread.orEmpty())
    val typing = !self && vm.typing[userId] == true
    val connected = vm.isConnected(userId)
    val online = !self && contact != null && vm.isOnline(contact)
    val theirs = contact?.theirs
    // The seal in a chat means the LINE is verified on this phone (codes compared, §1.3); profiles keep the identity seal.
    val sealed = vm.lineVerified(userId)
    val reissued = vm.lineReissued(userId)
    val alias = vm.pairAlias(userId)
    // null = keys not fetched yet (sending allowed); empty = they have no device on the new Hey yet
    val theirDevices = vm.lineDevices[userId]
    val notOnNewHey = !self && theirDevices != null && theirDevices.isEmpty()

    val canPhoto = theirs?.allowImages != false
    val canViewOnce = !self && canPhoto
    val canVideo = theirs?.allowVideo != false
    val canFiles = theirs?.allowFiles != false
    val canAudio = theirs?.allowAudio != false
    val canAttach = canPhoto || canVideo || canFiles
    val canVoiceCall = !self && connected && theirs?.allowVoiceCalls == true
    val canVideoCall = !self && connected && theirs?.allowVideoCalls == true

    var text by remember { mutableStateOf("") }
    var viewOnce by remember { mutableStateOf(false) }
    var menuOpen by remember { mutableStateOf(false) }
    var attachOpen by remember { mutableStateOf(false) }
    var confirm by remember { mutableStateOf<String?>(null) } // "block" | "disconnect"
    var deleteId by remember { mutableStateOf<Long?>(null) }
    var serverSees by remember { mutableStateOf<Message?>(null) }
    var sheet by remember { mutableStateOf<ToolSheet?>(null) }
    var cancelScheduledId by remember { mutableStateOf<Long?>(null) }
    var report by remember { mutableStateOf<ReportTarget?>(null) } // Night 2: Report (Play UGC policy)
    val listState = rememberLazyListState()
    val scope = rememberCoroutineScope()
    val ref = remember(userId) { ChatRef(userId = userId) }
    val lockedOut = vm.lockedOut(ref.key)
    LaunchedEffect(userId) { if (vm.placeLocks.containsKey(ref.key)) vm.checkPlaces() }

    val photoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) vm.sendFromUri(userId, uri, if (viewOnce) "viewonce" else "image")
        viewOnce = false
    }
    val host = ChatToolHost(
        ref = ref,
        onViewOnce = if (canViewOnce && connected) ({
            viewOnce = true
            photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
        }) else null,
        sendText = { t, silent -> vm.sendText(userId, t, silent) },
    )
    val notices = vm.chatNotices[ref.key].orEmpty()
    val slots = remember(messages, notices) { slotNotices(messages, notices) }
    val videoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) vm.sendFromUri(userId, uri, "video")
    }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) vm.sendFromUri(userId, uri, "file")
    }

    // ---- Night 3: texts on their way out, the unread divider, following the end, "jump to latest" ----
    val myId = vm.me?.id
    val outgoing = remember(userId) { mutableStateListOf<Outgoing>() }
    val shownOut = unsettled(outgoing, messages, myId, vm)
    LaunchedEffect(shownOut.size, outgoing.size) {
        // a pending text whose real message has arrived is done
        if (shownOut.size < outgoing.size) outgoing.retainAll(shownOut.toSet())
    }
    // Read before this screen's thread loads (loading it marks the chat read), as iPhone does.
    val initialUnread = remember(userId) { vm.conversations.firstOrNull { it.contact.id == userId }?.unread ?: 0 }
    var unreadStart by remember(userId) { mutableStateOf<Long?>(null) }
    var unreadCount by remember(userId) { mutableIntStateOf(0) }
    var didInitialScroll by remember(userId) { mutableStateOf(false) }
    var newBelow by remember(userId) { mutableIntStateOf(0) }
    val tracker = remember(userId) { EndTracker() }
    // item 0 = the encryption header; then the messages, the pending texts, the typing bubble, the footer
    val endIndex = 1 + messages.size + shownOut.size + (if (typing) 1 else 0)

    LaunchedEffect(listState) {
        snapshotFlow { listState.layoutInfo.let { (it.visibleItemsInfo.lastOrNull()?.index ?: -1) to it.totalItemsCount } }
            .collect { (last, total) ->
                // A change in length is the list growing under a still screen, not the person scrolling: ignore it.
                if (total == tracker.count) tracker.atEnd = last >= total - 2
                tracker.count = total
                if (tracker.atEnd && newBelow != 0) newBelow = 0
            }
    }

    LaunchedEffect(thread != null, messages.lastOrNull()?.id, shownOut.size, typing, notices.size) {
        if (thread == null) return@LaunchedEffect
        if (!didInitialScroll) {
            // First look: straight (no animated trip through the whole history) to the first unread message, under
            // its "N unread messages" line, with the message before it for context — or to the end.
            // Night 3 (walk 36): when everything in the chat is new, "1 unread message" above the first message says
            // nothing the chat doesn't — no divider then.
            val start = unreadStartOf(messages, userId, if (self) 0 else initialUnread)?.takeIf { it != messages.firstOrNull()?.id }
            unreadStart = start
            unreadCount = if (start != null) initialUnread else 0
            val at = if (start != null) messages.indexOfFirst { it.id == start } else -1
            listState.scrollToItem(if (at >= 0) at else endIndex)
            tracker.seen = messages.size
            tracker.outSeen = shownOut.size
            didInitialScroll = true
            return@LaunchedEffect
        }
        val added = if (messages.size > tracker.seen) messages.subList(tracker.seen, messages.size) else emptyList()
        val sentNow = shownOut.size > tracker.outSeen || added.any { self || it.senderId != userId }
        tracker.seen = messages.size
        tracker.outSeen = shownOut.size
        // Follow the end when I sent something or was already at the end. Someone reading older messages stays
        // where they are; what arrived is counted on the "jump to latest" button instead.
        if (sentNow || tracker.atEnd) listState.animateScrollToItem(endIndex)
        else newBelow += added.count { it.senderId == userId && !it.scheduled }
    }
    val showJump by remember {
        derivedStateOf {
            val info = listState.layoutInfo
            val last = info.visibleItemsInfo.lastOrNull()?.index ?: -1
            info.totalItemsCount > 0 && last < info.totalItemsCount - 3
        }
    }

    FollowEndWhileKeyboardOpens(listState) // Night 2: the keyboard no longer hides the newest messages

    val heyHaptics = rememberHaptics()
    fun sendOut(o: Outgoing) {
        o.failed = false
        // a failed send is felt as well as seen (AU1's Reject tick)
        vm.sendText(userId, o.text) { o.failed = true; heyHaptics.perform(HeyHaptic.Reject) }
    }

    fun send() {
        val value = text.trim()
        if (value.isEmpty()) return
        // a slash command runs on this phone and is never sent (5.1 §4)
        if (runSlash(vm, host, value, { text = it }, { sheet = it })) return
        // Night 3: the text shows in the thread at once, with a clock; if the send fails it stays there, red, with
        // Retry and Edit — instead of the 8.0 behaviour of jumping back into the composer, which looked like the
        // message had never been sent at all. Hey still has no outbox: nothing is retried on its own.
        val o = Outgoing(System.nanoTime(), value, messages.mapTo(HashSet()) { it.id }, clockTime(java.time.Instant.now().toString()))
        outgoing.add(o)
        sendOut(o)
        text = ""
        haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
    }

    // ---- voice notes (with a voice style: raw PCM in memory, masked before encryption, 5.1 §2) ----
    val recorder = remember { VoiceRecorder(context) }
    val maskedRecorder = remember { MaskedRecorder(context) }
    var recordingStyle by remember { mutableStateOf(VoiceStyle.OFF) }
    var recording by remember { mutableStateOf(false) }
    var recordMs by remember { mutableLongStateOf(0L) }

    fun begin(): Boolean {
        recordingStyle = vm.voiceStyle
        return if (recordingStyle == VoiceStyle.OFF) recorder.start() else maskedRecorder.start()
    }

    fun stopRecording(sendIt: Boolean) {
        recording = false
        if (recordingStyle == VoiceStyle.OFF) {
            val result = recorder.stop()
            if (sendIt && result != null && result.second >= 700) vm.sendVoiceNote(userId, result.first, result.second)
            else { result?.first?.delete(); if (sendIt) vm.showToast("Hold a little longer to record") }
        } else {
            val result = maskedRecorder.stop()
            if (sendIt && result != null && result.second >= 700) vm.sendMaskedVoiceNote(ref, result.first, result.second, recordingStyle)
            else { result?.first?.fill(0); if (sendIt) vm.showToast("Hold a little longer to record") }
        }
    }

    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        // Refused: say what is lost and what still works, not just "allow the microphone". Kept to one short line
        // because showToast clears after 2.8 s — the way to undo it belongs on a surface that stays (see DESIGN.md).
        if (ok && begin()) { recording = true; recordMs = 0 } else if (!ok) vm.showToast("Voice notes need the microphone. You can still type and send photos.")
    }
    LaunchedEffect(recording) {
        while (recording) {
            delay(200)
            recordMs = if (recordingStyle == VoiceStyle.OFF) recorder.elapsedMs() else maskedRecorder.elapsedMs()
            if (recordingStyle != VoiceStyle.OFF && maskedRecorder.full) stopRecording(true)
        }
    }
    DisposableEffect(Unit) { onDispose { recorder.cancel(); maskedRecorder.cancel() } }

    fun startRecording() {
        if (!context.hasMicPermission()) { micPermission.launch(Manifest.permission.RECORD_AUDIO); return }
        if (begin()) { recording = true; recordMs = 0 } else vm.showToast("Couldn't start recording")
    }

    val narrow = LocalConfiguration.current.screenWidthDp < 360
    val status = when {
        self -> "Message yourself"
        typing -> "typing…"
        online -> "online"
        else -> {
            val lastSeen = contact?.lastSeen
            if (lastSeen == null) "tap here for info" else lastSeenText(lastSeen).replaceFirstChar { it.lowercase() }
        }
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Wallpaper)) {
        Column(Modifier.fillMaxSize().imePadding()) {
            // ---- top bar: Ink with the cipher strip behind, white name, muted status line ----
            Box(Modifier.fillMaxWidth().background(HeyColors.Ink)) {
                // Night 2: the cipher only in the gap after the name (BarCipher), not behind the name and the icons.
                Row(
                    Modifier.fillMaxWidth().statusBarsPadding().heightIn(min = 64.dp).padding(horizontal = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, "Back", { vm.back() }, tint = HeyColors.Surface)
                    Row(
                        Modifier
                            .weight(1f)
                            .clip(RoundedCornerShape(12.dp))
                            .clickable(enabled = !self && contact != null, onClickLabel = "View profile", role = Role.Button) { vm.open(Screen.Profile(userId)) }
                            .padding(horizontal = 4.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        AvatarImage(
                            // Night 3 (walk 26 vs 35): "Message yourself" showed "Y" here but your own initials and
                            // photo in the chat list. Same face in both places now.
                            userId, if (self) vm.me?.name ?: name else name,
                            if (self) vm.me?.hasAvatar == true else contact?.hasAvatar == true, { vm.avatar(it) }, HeySpace.BarAvatar,
                            online = online, ring = HeyColors.Ink, version = vm.avatarVersion, // Day 4 (D3): theirs refreshes too
                        )
                        Column {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                T(name, Modifier.weight(1f, fill = false), size = 16.sp, weight = FontWeight.SemiBold, color = HeyColors.Surface, maxLines = 1)
                                if (sealed) SealBadge(15.dp, Modifier.padding(start = 5.dp))
                            }
                            T(status, size = HeyType.Caption, color = if (typing) HeyColors.Blue400 else HeyColors.OnDarkMuted, maxLines = 1)
                        }
                        BarCipher(Modifier.weight(1f))
                    }
                    // Night 3: on a narrow phone (the CI emulator is 320 dp) two call buttons left ~60 dp for the name,
                    // which showed as "Meera…" (walk 36). There the video call moves into More options, first.
                    if (canVideoCall && !narrow) IconBtn(Icons.Outlined.Videocam, "Video call", { vm.startCall(userId, video = true) }, tint = HeyColors.Surface)
                    if (canVoiceCall) IconBtn(Icons.Outlined.Call, "Voice call", { vm.startCall(userId, video = false) }, tint = HeyColors.Surface)
                    Box {
                        IconBtn(Icons.Outlined.MoreVert, "More options", { menuOpen = true }, tint = HeyColors.Surface)
                        DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                            if (canVideoCall && narrow) {
                                // text only, like every other item in this menu (AU1, walk 46)
                                DropdownMenuItem(text = { T("Video call") }, onClick = { menuOpen = false; vm.startCall(userId, video = true) })
                            }
                            if (!self) {
                                DropdownMenuItem(text = { T("View profile") }, onClick = { menuOpen = false; vm.open(Screen.Profile(userId)) })
                                DropdownMenuItem(text = { T("Line & security code") }, onClick = { menuOpen = false; vm.open(Screen.Line(userId)) })
                                if (connected) DropdownMenuItem(text = { T("Permissions") }, onClick = { menuOpen = false; vm.open(Screen.Permissions(userId)) })
                            }
                            if (connected) {
                                DropdownMenuItem(
                                    text = { T("Disappearing messages · ${disappearLabel(vm.disappearingOf(ref))}") },
                                    onClick = { menuOpen = false; sheet = ToolSheet.Disappear },
                                )
                            }
                            DropdownMenuItem(
                                text = { T(if (vm.placeLocks.containsKey(ref.key)) "Location lock" else "Lock to this place") },
                                onClick = { menuOpen = false; sheet = ToolSheet.Locate },
                            )
                            DropdownMenuItem(
                                text = { T(if (userId in vm.pinned) "Unpin chat" else "Pin chat") },
                                onClick = { menuOpen = false; vm.togglePin(userId) },
                            )
                            DropdownMenuItem(
                                text = { T(if (userId in vm.muted) "Unmute" else "Mute") },
                                onClick = { menuOpen = false; vm.toggleMute(userId) },
                            )
                            DropdownMenuItem(text = { T("Clear chat", color = HeyColors.Danger) }, onClick = { menuOpen = false; sheet = ToolSheet.Clear })
                            if (!self) {
                                DropdownMenuItem(text = { T("Report…") }, onClick = { menuOpen = false; report = ReportTarget(userId, contact?.name ?: name) })
                                if (connected) DropdownMenuItem(text = { T("Disconnect", color = HeyColors.Danger) }, onClick = { menuOpen = false; confirm = "disconnect" })
                                DropdownMenuItem(text = { T("Block", color = HeyColors.Danger) }, onClick = { menuOpen = false; confirm = "block" })
                            }
                        }
                    }
                }
            }

            // ---- location lock (5.1 §8): nothing of the chat shows away from the place ----
            if (lockedOut) {
                Box(Modifier.weight(1f).fillMaxWidth()) { PlaceLockedView(vm) }
                Spacer(Modifier.navigationBarsPadding())
            } else {
            // ---- pinned message (5.1 §4) ----
            val pinId = vm.pinnedMessageId(ref)
            if (pinId != null) {
                val pinnedMsg = messages.firstOrNull { it.id == pinId }
                PinBar(
                    text = when {
                        pinnedMsg == null -> "Pinned message"
                        pinnedMsg.deleted -> "Deleted message"
                        else -> vm.previewText(vm.openedOf(pinnedMsg), pinnedMsg.kind)
                    },
                    onOpen = {
                        val i = messages.indexOfFirst { it.id == pinId }
                        if (i >= 0) scope.launch { listState.animateScrollToItem(i + 1) } else vm.showToast("The pinned message isn't loaded here")
                    },
                    onUnpin = { vm.unpin(ref) },
                )
            }

            // ---- Night 3 (SEC3): their key changed and my messages to them are held until I decide ----
            if (vm.lineHeld(userId)) {
                KeyHeldBanner(
                    first = first,
                    onCompare = { vm.open(Screen.Line(userId)) },
                    onAccept = { confirm = "accept-key" },
                )
            }

            // ---- messages ----
            Box(Modifier.weight(1f).fillMaxWidth()) {
            LazyColumn(
                state = listState,
                modifier = Modifier.fillMaxSize(),
                contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
            ) {
                item {
                    Column(Modifier.fillMaxWidth().padding(bottom = 4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                        Row(
                            Modifier
                                .padding(horizontal = 24.dp)
                                .clip(RoundedCornerShape(12.dp))
                                .background(HeyColors.Surface.copy(alpha = 0.85f))
                                .clickable(enabled = !self, onClickLabel = "Open the line page", role = Role.Button) { vm.open(Screen.Line(userId)) }
                                .padding(horizontal = 12.dp, vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            Icon(Icons.Outlined.Lock, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(12.dp))
                            // Night 2 (walk 35-peer-chat.png): the pair alias sat to the right of the sentence in the same
                            // row, and on a 320 dp phone the sentence took the whole width — the alias, the thing to compare
                            // in person, was not shown at all. It goes under the sentence, as on iPhone.
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                T(
                                    if (self) "Notes, links and files only your devices can read" else "End-to-end encrypted with $first",
                                    size = HeyType.Caption, color = HeyColors.Slate, align = TextAlign.Center,
                                )
                                if (alias != null) T(alias, size = HeyType.Caption, family = Mono, color = HeyColors.Ink, maxLines = 1)
                            }
                        }
                        if (reissued) {
                            Row(
                                Modifier
                                    .padding(start = 24.dp, end = 24.dp, top = 8.dp)
                                    .clip(RoundedCornerShape(12.dp))
                                    .background(HeyColors.DangerBg)
                                    .clickable(onClickLabel = "Verify the line again", role = Role.Button) { vm.open(Screen.Line(userId)) }
                                    .padding(horizontal = 12.dp, vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                T("⟳ $first's line was re-issued. Verify again.", size = HeyType.Caption, weight = FontWeight.Medium, color = HeyColors.Danger, align = TextAlign.Center)
                            }
                        }
                        when {
                            thread == null -> T("Loading messages…", Modifier.padding(top = 24.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                            messages.isEmpty() && !self -> T("Say hey to $first", Modifier.padding(top = 24.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                            // Night 3 (walk 26, as on iPhone): the empty "Message yourself" said nothing at all
                            messages.isEmpty() && shownOut.isEmpty() -> T("Notes to yourself appear here", Modifier.padding(top = 24.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                        }
                    }
                }
                itemsIndexed(messages, key = { _, m -> m.id }) { i, m ->
                    val prev = messages.getOrNull(i - 1)
                    val next = messages.getOrNull(i + 1)
                    val day = dayLabel(m.createdAt)
                    val newDay = prev == null || dayLabel(prev.createdAt) != day
                    val mine = self || m.senderId != userId
                    // A run: one sender, one day, scheduled or not (as on iPhone). The unread line starts a new one.
                    val firstOfRun = newDay || m.id == unreadStart || prev?.senderId != m.senderId || prev?.scheduled != m.scheduled
                    val lastOfRun = when {
                        // my last message, with my pending texts right after it (today): they continue the run
                        next == null -> !(mine && shownOut.isNotEmpty() && day == "Today" && !m.scheduled)
                        else -> next.senderId != m.senderId || next.scheduled != m.scheduled || next.id == unreadStart ||
                            dayLabel(next.createdAt) != day
                    }
                    // Night 3: inserted messages fade in and the rest glide up, instead of the list jumping.
                    Column(Modifier.fillMaxWidth().animateItem()) {
                        slots.before[m.id]?.forEach { NoticePill(it.text, danger = it.danger) }
                        if (newDay) DaySeparator(day)
                        if (m.id == unreadStart) UnreadDivider(unreadCount)
                        MessageRow(
                            vm = vm, m = m, userId = userId, mine = mine, ticks = mine && !self, lastOfRun = lastOfRun,
                            firstOfRun = firstOfRun,
                            onDeleteRequest = { deleteId = m.id },
                            onServerSees = { serverSees = m },
                            pinned = vm.pinnedMessageId(ref) == m.id,
                            onPin = { if (vm.pinnedMessageId(ref) == m.id) vm.unpin(ref) else vm.pinMessage(ref, m.id) },
                            onCheckLink = { sheet = ToolSheet.Link(it) },
                            onSendNow = { vm.sendScheduledNow(ref, m.id) },
                            onCancelScheduled = { cancelScheduledId = m.id },
                            // their message, long-pressed: report just this one (as on iPhone)
                            onReport = if (!mine && !self && !m.deleted) ({ report = ReportTarget(userId, contact?.name ?: name, selected = m.id) }) else null,
                            modifier = Modifier.padding(top = if (newDay || m.id == unreadStart) 0.dp else if (firstOfRun) 10.dp else 2.dp),
                        )
                    }
                }
                // Night 3: my texts on their way out (or failed), straight after the thread
                itemsIndexed(shownOut, key = { _, o -> "out-${o.key}" }) { i, o ->
                    val last = messages.lastOrNull()
                    val joined = if (i > 0) true else last != null && (self || last.senderId != userId) && !last.scheduled && dayLabel(last.createdAt) == "Today"
                    OutgoingBubble(
                        o,
                        joinedAbove = joined,
                        tail = i == shownOut.lastIndex,
                        onRetry = { sendOut(o) },
                        onEdit = {
                            if (text.isBlank()) { text = o.text; outgoing.remove(o) }
                            else vm.showToast("Send or clear what you're writing first")
                        },
                        onDiscard = { outgoing.remove(o) },
                        onCopy = { vm.copySensitive(o.text) },
                        modifier = Modifier.animateItem().padding(top = if (joined) 2.dp else 10.dp),
                    )
                }
                if (typing) {
                    item(key = "typing") { TypingBubble(Modifier.animateItem()) }
                }
                item(key = "end") {
                    Column(Modifier.fillMaxWidth()) {
                        slots.after.forEach { NoticePill(it.text, danger = it.danger) }
                        Spacer(Modifier.size(4.dp))
                    }
                }
            }

                // Night 3: "jump to latest" — shown once the newest messages are off screen, with how many arrived
                // meanwhile. Faded, not popped, and never taking a tap while invisible.
                val jump by animateFloatAsState(if (showJump && didInitialScroll) 1f else 0f, tween(180), label = "jump")
                if (jump > 0f) {
                    JumpToLatest(
                        count = newBelow,
                        onClick = {
                            newBelow = 0
                            scope.launch {
                                // far away: jump most of the way first, so the animation is a short glide, not a long scroll
                                if (endIndex - listState.firstVisibleItemIndex > 30) listState.scrollToItem(endIndex - 10)
                                listState.animateScrollToItem(endIndex)
                            }
                        },
                        modifier = Modifier
                            .align(Alignment.BottomEnd)
                            .padding(end = 12.dp, bottom = 12.dp)
                            .graphicsLayer { alpha = jump; scaleX = 0.85f + 0.15f * jump; scaleY = 0.85f + 0.15f * jump },
                    )
                }
            } // messages box

            // ---- composer ----
            when {
                !connected -> Notice("You and $first are no longer connected.")
                theirs?.allowMessages == false -> Notice("$first has turned off messages from you.")
                notOnNewHey -> LockNotice("$first hasn't opened the new Hey yet", enabled = false)
                else -> Column(Modifier.fillMaxWidth().background(HeyColors.Surface).navigationBarsPadding()) {
                    val filter = slashFilter(text)
                    if (filter != null && !recording) {
                        SlashPalette(filter) { c -> pickSlash(vm, host, c, { text = it }, { sheet = it }) }
                    }
                    val sendingWhat = vm.sending
                    if (sendingWhat != null) {
                        T("Sending $sendingWhat…", Modifier.padding(start = 20.dp, top = 8.dp), size = HeyType.Caption, color = HeyColors.Slate)
                    } else {
                        LockLine(if (self) "Encrypted · only your devices can read this" else "Encrypted · only you and $first can read this")
                    }
                    Row(
                        Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.Bottom,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        if (recording) {
                            Row(
                                Modifier.weight(1f).height(48.dp).clip(RoundedCornerShape(24.dp)).background(HeyColors.Ground).padding(end = 16.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                IconBtn(Icons.Outlined.Close, "Cancel recording", { stopRecording(false) }, tint = HeyColors.Danger)
                                Box(Modifier.size(10.dp).clip(CircleShape).background(HeyColors.Danger))
                                Spacer(Modifier.width(8.dp))
                                T(durationText(recordMs), size = HeyType.Body, weight = FontWeight.Medium, color = HeyColors.Ink)
                                Spacer(Modifier.weight(1f))
                                if (recordingStyle != VoiceStyle.OFF) {
                                    Icon(Icons.Outlined.TheaterComedy, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(14.dp))
                                    Spacer(Modifier.width(4.dp))
                                }
                                T(if (recordingStyle == VoiceStyle.OFF) "Recording" else "Recording · ${recordingStyle.label}", size = HeyType.Caption, color = HeyColors.Slate)
                            }
                            IconBtn(Icons.AutoMirrored.Outlined.Send, "Send voice note", { stopRecording(true) }, tint = Color.White, size = 48.dp, background = HeyColors.Ink)
                        } else {
                            Row(
                                Modifier
                                    .weight(1f)
                                    .heightIn(min = 48.dp)
                                    .clip(RoundedCornerShape(24.dp))
                                    .background(HeyColors.Ground)
                                    .padding(start = 16.dp, end = if (canAttach) 0.dp else 16.dp),
                                verticalAlignment = Alignment.Bottom,
                            ) {
                                Box(Modifier.weight(1f).padding(vertical = 13.dp)) {
                                    if (text.isEmpty()) T("Message", size = HeyType.Body, color = HeyColors.Slate, maxLines = 1) // Slate on Ground: 5.41:1 (SlateLight was 4.34:1, A6)
                                    BasicTextField(
                                        value = text,
                                        onValueChange = {
                                            if (!self && it.length > text.length) vm.typingTo(userId)
                                            text = it.take(8000)
                                        },
                                        textStyle = fieldText,
                                        maxLines = 5,
                                        cursorBrush = SolidColor(HeyColors.Cobalt),
                                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                                        modifier = Modifier.fillMaxWidth().semantics { contentDescription = "Message" },
                                    )
                                }
                                if (canAttach) IconBtn(Icons.Outlined.AttachFile, "Attach", { attachOpen = true }, tint = HeyColors.Slate)
                            }
                            // Night 3: Send and the mic swap with a quick fade and scale instead of a hard cut.
                            val composerAction = when {
                                text.isNotBlank() -> ComposerAction.SEND
                                canAudio -> ComposerAction.MIC
                                else -> ComposerAction.NONE
                            }
                            AnimatedContent(
                                targetState = composerAction,
                                transitionSpec = {
                                    (fadeIn(tween(140)) + scaleIn(tween(140), initialScale = 0.7f)) togetherWith
                                        (fadeOut(tween(90)) + scaleOut(tween(90), targetScale = 0.7f))
                                },
                                label = "composer-action",
                            ) { action ->
                                when (action) {
                                    // long-press send → send later (5.1 §7)
                                    ComposerAction.SEND -> HoldButton(
                                        Icons.AutoMirrored.Outlined.Send, "Send", "Send later",
                                        onTap = { send() },
                                        // Night 3: the words stay in the composer until the message is really scheduled (onScheduled below)
                                        onHold = { sheet = ToolSheet.Schedule(if (text.trim().startsWith("/")) "" else text.trim()) },
                                    )
                                    // long-press the mic → voice style (5.1 §2)
                                    ComposerAction.MIC -> Box {
                                        HoldButton(
                                            Icons.Outlined.Mic,
                                            if (vm.voiceStyle == VoiceStyle.OFF) "Record a voice note" else "Record a voice note, voice mask ${vm.voiceStyle.label}",
                                            "Choose a voice style",
                                            onTap = { startRecording() },
                                            onHold = { sheet = ToolSheet.Mask },
                                        )
                                        if (vm.voiceStyle != VoiceStyle.OFF) MaskBadge(Modifier.align(Alignment.BottomEnd))
                                    }
                                    // Nothing to send and voice notes not allowed: a dimmed Send that TalkBack calls disabled, not a live
                                    // button that does nothing (A8).
                                    ComposerAction.NONE -> IconBtn(Icons.AutoMirrored.Outlined.Send, "Send", {}, tint = Color.White, size = 48.dp, background = HeyColors.Ink.copy(alpha = 0.3f), enabled = false)
                                }
                            }
                        }
                    }
                }
            }
            } // not location-locked
        }
        // imePadding (as in group chats): a toast — "couldn't send", "hold a little longer to record" — was drawn
        // behind the keyboard while typing, i.e. exactly when it is said.
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding().padding(bottom = 84.dp))
    }

    ChatToolSheets(
        vm, host, sheet, show = { sheet = it }, close = { sheet = null },
        // the held-Send text is cleared once it is scheduled, not when the sheet opens (closing it lost the words)
        onScheduled = { if ((sheet as? ToolSheet.Schedule)?.text?.isNotEmpty() == true) text = "" },
    )
    report?.let { t -> ReportSheet(vm, t, onDismiss = { report = null }) }
    val cancelId = cancelScheduledId
    if (cancelId != null) ScheduledCancelDialog(vm, ref, cancelId, onDismiss = { cancelScheduledId = null })

    // ---- sheets / dialogs ----
    if (attachOpen) {
        HeySheet(onDismiss = { attachOpen = false }) {
            Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp)) {
                var shown = 0
                if (canPhoto) {
                    shown++
                    SheetAction(Icons.Outlined.Image, "Photo", HeyColors.Cobalt, {
                        attachOpen = false; viewOnce = false
                        photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                    }, Modifier.weight(1f))
                }
                if (canViewOnce) {
                    shown++
                    SheetAction(Icons.Outlined.LooksOne, "View once", HeyColors.Brass, {
                        attachOpen = false; viewOnce = true
                        photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                    }, Modifier.weight(1f))
                }
                if (canVideo) {
                    shown++
                    SheetAction(Icons.Outlined.Videocam, "Video", VideoPurple, {
                        attachOpen = false
                        videoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.VideoOnly))
                    }, Modifier.weight(1f))
                }
                if (canFiles) {
                    shown++
                    SheetAction(Icons.AutoMirrored.Outlined.InsertDriveFile, "Document", DocGreen, {
                        attachOpen = false
                        filePicker.launch(arrayOf("*/*"))
                    }, Modifier.weight(1f))
                }
                // keep the grid's columns the same width however many options are allowed
                repeat(4 - shown) { Spacer(Modifier.weight(1f)) }
            }
        }
    }

    when (confirm) {
        // Night 3 (SEC3): accepting a new key is a security decision, so it is said once more before it happens.
        "accept-key" -> ConfirmDialog(
            title = "Accept $first's new key?",
            body = "Messages you send will be sealed to $first's new phone. If you weren't expecting this, compare codes on the Line page first, in person if you can.",
            confirmLabel = "Accept new key",
            onConfirm = { vm.acceptNewKey(userId) },
            onDismiss = { confirm = null },
            danger = false,
        )
        "block" -> ConfirmDialog(
            title = "Block $first?",
            body = "They can't message, call or find you. Your pair alias is deleted.",
            confirmLabel = "Block",
            onConfirm = { vm.block(userId, name) },
            onDismiss = { confirm = null },
        )
        "disconnect" -> ConfirmDialog(
            title = "Disconnect from $first?",
            body = "Neither of you can message or call the other.",
            confirmLabel = "Disconnect",
            onConfirm = { vm.removeContact(userId) },
            onDismiss = { confirm = null },
        )
    }

    val sees = serverSees
    if (sees != null) {
        ServerSeesSheet(
            readable = if (sees.deleted) "Deleted" else vm.previewText(vm.openedOf(sees), sees.kind),
            raw = vm.serverView(sees),
            onDismiss = { serverSees = null },
            tamperNote = tamperNote(sees.kindTampered, sees.serverKind, sees.kind),
        )
    }

    val pendingDelete = deleteId
    if (pendingDelete != null) {
        ConfirmDialog(
            title = "Delete for everyone?",
            body = if (self) "This message will be deleted." else "This message will be deleted for you and $first.",
            confirmLabel = "Delete",
            onConfirm = { vm.deleteMessage(userId, pendingDelete) },
            onDismiss = { deleteId = null },
        )
    }
}

// ---- small pieces --------------------------------------------------------------------------------

private enum class ComposerAction { SEND, MIC, NONE }

/**
 * Night 3 (SEC3): "Key changed — messages on hold". Their phone presented a new key; what I send is held, not sealed
 * to it, until I accept it here or verify the line again. Two ways on: compare codes (the safe one, first) or accept.
 * Ink on DangerBg (the words carry it; Danger-on-DangerBg is only 4.46:1, ACCESSIBILITY.md A7).
 */
@Composable
private fun KeyHeldBanner(first: String, onCompare: () -> Unit, onAccept: () -> Unit) {
    Column(
        Modifier
            .fillMaxWidth()
            .padding(start = 10.dp, end = 10.dp, top = 8.dp)
            .clip(RoundedCornerShape(14.dp))
            .background(HeyColors.DangerBg)
            .padding(start = 14.dp, end = 6.dp, top = 10.dp, bottom = 2.dp),
    ) {
        Row(
            Modifier.semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
            verticalAlignment = Alignment.Top,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Icon(Icons.Outlined.Key, contentDescription = null, tint = HeyColors.Danger, modifier = Modifier.padding(top = 2.dp).size(18.dp))
            Column(Modifier.weight(1f).padding(end = 8.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                T("Key changed, messages on hold", size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Ink)
                T(
                    "$first's phone has a new key. Compare codes on the Line page to be sure it's them.",
                    size = HeyType.Caption, color = HeyColors.Ink, lineHeight = 17.sp,
                )
            }
        }
        Row(Modifier.align(Alignment.End), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            TextButton(onClick = onCompare) { T("Compare codes", size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Ink) }
            TextButton(onClick = onAccept) { T("Accept new key", size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Ink) }
        }
    }
}

/** The composer's lock line (§6): small lock + who can read what you send. */
@Composable
private fun LockLine(text: String) {
    Row(
        Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Icon(Icons.Outlined.Lock, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(12.dp))
        // Two lines, not one: at 320 dp "…only you and Meera can read this" was cut to "can read t…" (walk 35).
        T(text, size = HeyType.Caption, color = HeyColors.Slate, maxLines = 2)
    }
}

/** In place of the composer when nothing can be sent yet: the lock line on its own, greyed. */
@Composable
private fun LockNotice(text: String, enabled: Boolean) {
    Row(
        Modifier.fillMaxWidth().background(HeyColors.Surface).navigationBarsPadding().padding(horizontal = 24.dp, vertical = 16.dp)
            .semantics { contentDescription = if (enabled) text else "$text. Sending is off." },
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
    ) {
        Icon(Icons.Outlined.Lock, contentDescription = null, tint = HeyColors.SlateLight, modifier = Modifier.size(14.dp))
        T(text, size = HeyType.Secondary, color = HeyColors.Slate, align = TextAlign.Center)
    }
}

/**
 * Long-press → "What the server sees" (§6): what this phone reads, next to the raw record the server keeps and sends
 * for this message (no text; one envelope addressed to this phone).
 */
@Composable
fun ServerSeesSheet(readable: String, raw: String, onDismiss: () -> Unit, tamperNote: String? = null) {
    HeySheet(onDismiss = onDismiss) {
        Column(
            Modifier.fillMaxWidth().heightIn(max = 560.dp).verticalScroll(rememberScrollState()).padding(horizontal = HeySpace.Gutter),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            T("What the server sees", size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink)
            // B1: the server's label for this message disagrees with what the sender sealed inside it. This is the
            // kind of thing Hey exists to show, so it is said in words at the top of the panel. Ink on DangerBg:
            // Danger-on-DangerBg is 4.46:1 (ACCESSIBILITY.md A7), so the words carry it, not the red.
            if (tamperNote != null) {
                Column(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(HeyColors.DangerBg).padding(12.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    T("This message's label was altered by the server", size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Ink)
                    T(tamperNote, size = HeyType.Secondary, color = HeyColors.Ink, lineHeight = 20.sp)
                }
            }
            T("On this phone", Modifier.padding(top = 4.dp), size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Slate)
            T(readable, size = HeyType.Body, color = HeyColors.Ink, lineHeight = 22.sp)
            T("On the server", Modifier.padding(top = 8.dp), size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Slate)
            Box(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(HeyColors.Ground).padding(12.dp)) {
                T(raw, size = 12.sp, family = Mono, color = HeyColors.Ink, lineHeight = 17.sp)
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}

/** A message kind in plain words, for the "label was altered" note. Unknown kinds are shown as they are. */
private fun kindWords(kind: String): String = when (kind) {
    "text" -> "a message"
    "image" -> "a photo"
    "viewonce" -> "a view-once photo"
    "video" -> "a video"
    "audio" -> "a voice note"
    "file" -> "a file"
    else -> "“$kind”"
}

/**
 * The second line of the "label was altered" note in [ServerSeesSheet], or null when the labels agree. Hey goes by
 * the sealed kind (`SealedKind.kindOf` in net/Models.kt), which is what this says.
 */
internal fun tamperNote(tampered: Boolean, serverKind: String, sealedKind: String): String? =
    if (!tampered) null
    else "The server says this is ${kindWords(serverKind)}, but the sender sealed it as ${kindWords(sealedKind)}. " +
        "Hey treats it as what the sender sealed."

@Composable
private fun Notice(text: String) {
    Box(
        Modifier.fillMaxWidth().background(HeyColors.Surface).navigationBarsPadding().padding(horizontal = 24.dp, vertical = 16.dp),
        contentAlignment = Alignment.Center,
    ) {
        T(text, size = HeyType.Secondary, color = HeyColors.Slate, align = TextAlign.Center)
    }
}

@Composable
private fun DaySeparator(day: String) {
    Box(Modifier.fillMaxWidth().padding(vertical = 12.dp), contentAlignment = Alignment.Center) {
        T(
            day,
            Modifier.clip(RoundedCornerShape(12.dp)).background(HeyColors.Surface.copy(alpha = 0.85f)).padding(horizontal = 12.dp, vertical = 6.dp),
            size = HeyType.Caption, color = HeyColors.Slate, maxLines = 1,
        )
    }
}

/**
 * Their "typing…" bubble. Night 3: the three dots pulse in turn (one shared animation, read in the draw phase, so
 * it recomposes nothing) — three still grey dots read as a stuck placeholder rather than someone writing.
 */
@Composable
private fun TypingBubble(modifier: Modifier = Modifier) {
    val still = rememberAnimationsRemoved() // "Remove animations": three steady dots
    val pulse = rememberInfiniteTransition(label = "typing")
    val phase = pulse.animateFloat(0f, 1f, infiniteRepeatable(tween(1200, easing = LinearEasing), RepeatMode.Restart), label = "typing-phase")
    Row(modifier.fillMaxWidth().padding(top = 10.dp)) {
        Row(
            Modifier
                .clip(bubbleShape(mine = false, tail = true))
                .background(HeyColors.Surface)
                .padding(horizontal = 14.dp, vertical = 14.dp)
                .semantics { contentDescription = "Typing" },
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            repeat(3) { i ->
                Box(
                    Modifier
                        .size(7.dp)
                        .graphicsLayer {
                            // each dot brightens for a third of the cycle, one after the other
                            val d = ((phase.value - i / 3f) + 1f) % 1f
                            alpha = if (still) 0.7f else if (d < 1f / 3f) 1f - 0.6f * kotlin.math.abs(d * 6f - 1f) else 0.4f
                        }
                        .clip(CircleShape)
                        .background(HeyColors.Slate),
                )
            }
        }
    }
}

/** Night 3 (as on iPhone): "3 unread messages" above the first message that arrived since the chat was last open. */
@Composable
private fun UnreadDivider(count: Int) {
    if (count <= 0) return
    Box(Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 8.dp), contentAlignment = Alignment.Center) {
        T(
            if (count == 1) "1 unread message" else "$count unread messages",
            Modifier
                .fillMaxWidth()
                .background(HeyColors.Surface.copy(alpha = 0.85f))
                .padding(vertical = 6.dp),
            size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Cobalt, align = TextAlign.Center, maxLines = 1,
        )
    }
}

/** Night 3: the round "jump to latest" button over the bottom of the thread, with the new-message count on it. */
@Composable
private fun JumpToLatest(count: Int, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Box(modifier) {
        Box(
            Modifier
                .padding(top = 6.dp)
                .size(44.dp)
                .shadow(3.dp, CircleShape)
                .clip(CircleShape)
                .background(HeyColors.Surface)
                .clickable(role = Role.Button, onClickLabel = "Go to the newest message", onClick = onClick)
                .semantics {
                    contentDescription = when {
                        count == 1 -> "Newest messages, 1 new message"
                        count > 1 -> "Newest messages, $count new messages"
                        else -> "Newest messages"
                    }
                },
            contentAlignment = Alignment.Center,
        ) { Icon(Icons.Outlined.KeyboardArrowDown, contentDescription = null, tint = HeyColors.Ink, modifier = Modifier.size(26.dp)) }
        // the badge says its own count; the button above already says it, so it is hidden from TalkBack
        if (count > 0) Box(Modifier.align(Alignment.TopCenter).clearAndSetSemantics {}) { UnreadBadge(count) }
    }
}

/**
 * Night 3: one of my texts on its way out (clock) or failed (red, "Not sent · Tap to retry"). A failed one: tap =
 * retry; long-press = Retry, Edit (back into the composer), Copy, Delete (it was never sent, so this only drops it).
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun OutgoingBubble(
    o: Outgoing,
    joinedAbove: Boolean,
    tail: Boolean,
    onRetry: () -> Unit,
    onEdit: () -> Unit,
    onDiscard: () -> Unit,
    onCopy: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var menu by remember { mutableStateOf(false) }
    val failed = o.failed
    Column(modifier.fillMaxWidth().padding(start = 48.dp), horizontalAlignment = Alignment.End) {
        Box {
            Box(
                Modifier
                    .widthIn(max = MaxBubble)
                    .clip(bubbleShape(mine = true, tail = tail, joinedAbove = joinedAbove))
                    .background(HeyColors.Ink)
                    .then(
                        if (failed) Modifier.combinedClickable(
                            onClickLabel = "Retry", role = Role.Button, onClick = onRetry,
                            onLongClickLabel = "More actions", onLongClick = { menu = true },
                        )
                        else Modifier.semantics(mergeDescendants = true) {},
                    ),
            ) {
                Column(Modifier.padding(start = 12.dp, end = 10.dp, top = 7.dp, bottom = 5.dp)) {
                    T(o.text, size = HeyType.Body, lineHeight = 21.sp, color = Color.White)
                    Row(
                        Modifier.align(Alignment.End).padding(start = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(3.dp),
                    ) {
                        T(o.time, size = HeyType.Caption, color = OnInkMuted, maxLines = 1)
                        if (failed) Icon(Icons.Outlined.ErrorOutline, contentDescription = "Not sent", tint = HeyColors.Alert, modifier = Modifier.size(15.dp))
                        else Icon(Icons.Outlined.Schedule, contentDescription = "Waiting to go", tint = OnInkMuted, modifier = Modifier.size(13.dp))
                    }
                }
            }
            DropdownMenu(expanded = menu && failed, onDismissRequest = { menu = false }) {
                DropdownMenuItem(
                    text = { T("Retry") },
                    leadingIcon = { Icon(Icons.Outlined.Refresh, contentDescription = null, tint = HeyColors.Slate) },
                    onClick = { menu = false; onRetry() },
                )
                DropdownMenuItem(
                    text = { T("Edit") },
                    leadingIcon = { Icon(Icons.Outlined.Edit, contentDescription = null, tint = HeyColors.Slate) },
                    onClick = { menu = false; onEdit() },
                )
                DropdownMenuItem(
                    text = { T("Copy") },
                    leadingIcon = { Icon(Icons.Outlined.ContentCopy, contentDescription = null, tint = HeyColors.Slate) },
                    onClick = { menu = false; onCopy() },
                )
                DropdownMenuItem(
                    text = { T("Delete", color = HeyColors.Danger) },
                    leadingIcon = { Icon(Icons.Outlined.DeleteOutline, contentDescription = null, tint = HeyColors.Danger) },
                    onClick = { menu = false; onDiscard() },
                )
            }
        }
        if (failed) {
            Row(
                Modifier.padding(top = 4.dp, end = 2.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Icon(Icons.Outlined.ErrorOutline, contentDescription = null, tint = HeyColors.Danger, modifier = Modifier.size(14.dp))
                // Danger on Wallpaper: 5.7:1
                T("Not sent · Tap to retry", size = HeyType.Caption, weight = FontWeight.Medium, color = HeyColors.Danger, maxLines = 1)
            }
        }
    }
}

/** Time (+ ticks on my messages) shown inside the bubble, bottom-right. */
@Composable
private fun MetaRow(m: Message, ticks: Boolean, onDark: Boolean, modifier: Modifier = Modifier, timeColor: Color? = null) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        val muted = timeColor ?: if (onDark) OnInkMuted else HeyColors.SlateLight
        // disappearing (5.1 §1): a small timer before the time
        if (m.expiresAt != null) Icon(Icons.Outlined.Timer, contentDescription = "Disappears", tint = muted, modifier = Modifier.size(12.dp))
        if (m.scheduled) {
            Icon(Icons.Outlined.Schedule, contentDescription = null, tint = muted, modifier = Modifier.size(12.dp))
            T(scheduleLabel(m.deliverAt), size = HeyType.Caption, color = muted, maxLines = 1)
        } else {
            T(clockTime(m.createdAt), size = HeyType.Caption, color = muted, maxLines = 1)
        }
        if (ticks && !m.scheduled) {
            val read = m.read || m.opened
            Icon(
                if (read) Icons.Outlined.DoneAll else Icons.Outlined.Done,
                contentDescription = if (read) "Read" else "Sent",
                tint = if (read) (if (onDark) ReadOnDark else HeyColors.Cobalt) else muted,
                modifier = Modifier.size(15.dp),
            )
        }
    }
}

// ---- messages ------------------------------------------------------------------------------------

@Composable
private fun MessageRow(
    vm: HeyViewModel,
    m: Message,
    userId: String,
    mine: Boolean,
    ticks: Boolean,
    lastOfRun: Boolean,
    firstOfRun: Boolean = true,
    onDeleteRequest: () -> Unit,
    onServerSees: () -> Unit,
    pinned: Boolean,
    onPin: () -> Unit,
    onCheckLink: (String) -> Unit,
    onSendNow: () -> Unit,
    onCancelScheduled: () -> Unit,
    onReport: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
) {
    var menu by remember { mutableStateOf(false) }
    val body = (vm.openedOf(m) as? Opened.Ok)?.plain?.text
    val canCopy = !m.deleted && m.kind == "text" && !body.isNullOrEmpty()
    val canDelete = mine && !m.deleted && !m.scheduled
    val onLong: (() -> Unit) = { menu = true }
    val shape = bubbleShape(mine, tail = lastOfRun, joinedAbove = !firstOfRun)

    Column(
        // Night 2: keep 48 dp clear on the other side, as group chats do. On a 320 dp phone a long message filled
        // the whole width (MaxBubble 300 dp = the space there is), so mine and theirs lined up edge to edge and the
        // side — the only thing that says who wrote it — was lost.
        modifier.fillMaxWidth().padding(start = if (mine) 48.dp else 0.dp, end = if (mine) 0.dp else 48.dp),
        horizontalAlignment = if (mine) Alignment.End else Alignment.Start,
    ) {
        Box {
            Bubble(vm, m, mine, userId, ticks, shape, onLong, onCheckLink)
            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                if (!m.deleted && !m.scheduled) {
                    DropdownMenuItem(
                        text = { T(if (pinned) "Unpin" else "Pin") },
                        leadingIcon = { Icon(Icons.Outlined.PushPin, contentDescription = null, tint = HeyColors.Slate) },
                        onClick = { menu = false; onPin() },
                    )
                }
                if (canCopy && body != null) {
                    DropdownMenuItem(
                        text = { T("Copy") },
                        leadingIcon = { Icon(Icons.Outlined.ContentCopy, contentDescription = null, tint = HeyColors.Slate) },
                        onClick = { menu = false; vm.copySensitive(body) }, // Night 3 (SEC): kept out of keyboard clipboard suggestions
                    )
                }
                DropdownMenuItem(
                    text = { T("What the server sees") },
                    leadingIcon = { Icon(Icons.Outlined.Lock, contentDescription = null, tint = HeyColors.Slate) },
                    onClick = { menu = false; onServerSees() },
                )
                if (onReport != null) {
                    DropdownMenuItem(
                        text = { T("Report…") },
                        leadingIcon = { Icon(Icons.Outlined.Flag, contentDescription = null, tint = HeyColors.Slate) },
                        onClick = { menu = false; onReport() },
                    )
                }
                if (canDelete) {
                    DropdownMenuItem(
                        text = { T("Delete for everyone", color = HeyColors.Danger) },
                        leadingIcon = { Icon(Icons.Outlined.DeleteOutline, contentDescription = null, tint = HeyColors.Danger) },
                        onClick = { menu = false; onDeleteRequest() },
                    )
                }
            }
        }
        // my scheduled message (5.1 §7): only my devices see it until it goes
        if (m.scheduled && mine && !m.deleted) ScheduledActions(m.deliverAt, onSendNow = onSendNow, onCancel = onCancelScheduled)
    }
}

/** The small mask badge on the mic when a voice style is on (5.1 §2). */
@Composable
private fun MaskBadge(modifier: Modifier = Modifier) {
    Box(
        modifier.size(18.dp).clip(CircleShape).background(HeyColors.Surface).padding(1.5.dp).clip(CircleShape).background(HeyColors.Cobalt),
        contentAlignment = Alignment.Center,
    ) { Icon(Icons.Outlined.TheaterComedy, contentDescription = null, tint = Color.White, modifier = Modifier.size(11.dp)) }
}

/** Message text with its links drawn as links, and a checked chip per link (5.1 §9). */
@Composable
private fun BodyText(text: String, fg: Color, mine: Boolean, onCheckLink: (String) -> Unit) {
    val links = remember(text) { LinkAnalyser.findLinks(text) }
    if (links.isEmpty()) {
        T(text, size = HeyType.Body, lineHeight = 21.sp, color = fg)
        return
    }
    Text(linkified(text, links, if (mine) HeyColors.Blue100 else HeyColors.Cobalt), color = fg, fontSize = HeyType.Body, lineHeight = 21.sp, fontFamily = Body)
    LinkChips(links, onDark = mine, onCheck = onCheckLink, modifier = Modifier.padding(top = 6.dp))
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun Bubble(vm: HeyViewModel, m: Message, mine: Boolean, userId: String, ticks: Boolean, shape: RoundedCornerShape, onLong: (() -> Unit)?, onCheckLink: (String) -> Unit) {
    val bg = if (mine) HeyColors.Ink else HeyColors.Surface
    val fg = if (mine) Color.White else HeyColors.Ink
    if (m.deleted) {
        val muted = if (mine) OnInkMuted else HeyColors.Slate
        Column(Modifier.widthIn(max = MaxBubble).clip(shape).background(bg).padding(start = 12.dp, end = 10.dp, top = 8.dp, bottom = 5.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Outlined.Block, contentDescription = null, tint = muted, modifier = Modifier.size(15.dp))
                Spacer(Modifier.width(6.dp))
                T(if (mine) "You deleted this message" else "This message was deleted", size = 15.sp, color = muted)
            }
            MetaRow(m, ticks = false, onDark = mine, modifier = Modifier.align(Alignment.End).padding(start = 12.dp))
        }
        return
    }
    when (m.kind) {
        "image" -> ImageBubble(vm, m, mine, ticks, shape, onLong, onCheckLink)
        // 7.3 §B: a view-once photo destroyed while it was open — by a camera pointed at the screen, or (from an
        // iPhone viewer, where screenshots can't be blocked) by a screenshot. Either way both sides see a red card
        // saying which; before 8.0 a screenshot showed the ordinary "Opened" card and said nothing.
        "viewonce" -> when {
            // Not destroyed: the ordinary cards.
            m.flag.isNullOrBlank() -> when {
                mine -> VoCard(
                    m, shape, bg = HeyColors.Ink, onDark = true, sealDim = m.opened,
                    title = "Photo · view once", titleColor = Color.White,
                    sub = if (m.opened) "Opened" else "Not opened yet", subColor = OnInkMuted,
                    ticks = ticks, onLong = onLong,
                )
                m.opened -> VoCard(
                    m, shape, bg = HeyColors.Surface, onDark = false, sealDim = true,
                    title = "Photo · opened", titleColor = HeyColors.Slate,
                    sub = "View-once photos can't be opened again", subColor = HeyColors.Slate,
                    ticks = false, onLong = onLong,
                )
                else -> VoCard(
                    m, shape, bg = HeyColors.Surface, onDark = false, sealDim = false,
                    title = "Photo · view once", titleColor = HeyColors.Ink,
                    sub = "Your camera checks the room before it opens.", subColor = HeyColors.Slate,
                    cta = "Open photo", ticks = false, onLong = onLong,
                    onClick = { vm.open(Screen.ViewOnce(m.id, userId)) },
                )
            }
            ViewOnceFlag.of(m.flag) == ViewOnceFlag.SCREENSHOT -> VoCard(
                m, shape, bg = HeyColors.DangerBg, onDark = false, sealDim = true,
                title = if (mine) "Screenshot taken" else "Photo destroyed", titleColor = HeyColors.Danger,
                sub = if (mine) "A screenshot was taken of this photo while it was open. It was destroyed."
                else "A screenshot was taken while it was open. The sender was told.",
                subColor = HeyColors.Slate, ticks = false, onLong = onLong,
            )
            ViewOnceFlag.of(m.flag) == ViewOnceFlag.CAMERA -> VoCard(
                m, shape, bg = HeyColors.DangerBg, onDark = false, sealDim = true,
                title = if (mine) "Camera detected" else "Photo destroyed", titleColor = HeyColors.Danger,
                sub = if (mine) "A phone was pointed at this photo while it was open. It was destroyed."
                else "A camera was detected while it was open. The sender was told.",
                subColor = HeyColors.Slate, ticks = false, onLong = onLong,
            )
            // A reason a newer Hey sent that this one doesn't know: say the photo closed, never invent a camera.
            else -> VoCard(
                m, shape, bg = HeyColors.DangerBg, onDark = false, sealDim = true,
                title = "Photo destroyed", titleColor = HeyColors.Danger,
                sub = if (mine) "This photo was closed while it was open." else "The photo was closed. The sender was told.",
                subColor = HeyColors.Slate, ticks = false, onLong = onLong,
            )
        }
        "audio" -> AudioBubble(vm, m, mine, ticks, shape, onLong)
        "video", "file" -> FileBubble(vm, m, mine, ticks, shape, onLong, onCheckLink)
        else -> Box(
            Modifier
                .widthIn(max = MaxBubble)
                .clip(shape)
                .background(bg)
                // A9: long press only — an empty onClick made TalkBack offer a tap that did nothing on every bubble.
                .longPressOnly("Message actions", onLong),
        ) {
            if (mine) BubbleCipher()
            Column(Modifier.padding(start = 12.dp, end = 10.dp, top = 7.dp, bottom = 5.dp)) {
                when (val o = vm.openedOf(m)) {
                    is Opened.Ok -> BodyText(o.plain.text.orEmpty(), fg, mine, onCheckLink)
                    else -> UnopenedText(o, mine)
                }
                MetaRow(m, ticks = ticks, onDark = mine, modifier = Modifier.align(Alignment.End).padding(start = 12.dp))
            }
        }
    }
}

/** A message this phone couldn't read: said plainly, never a crash (§5.2). Pending = a quiet "…". */
@Composable
private fun UnopenedText(o: Opened?, mine: Boolean) {
    val muted = if (mine) OnInkMuted else HeyColors.Slate
    val text = when (o) {
        null -> "…"
        Opened.NoEnvelope -> "Sent before this phone was set up"
        else -> "Couldn't open this message"
    }
    Row(verticalAlignment = Alignment.CenterVertically) {
        if (o != null) Icon(Icons.Outlined.Lock, contentDescription = null, tint = muted, modifier = Modifier.size(14.dp))
        if (o != null) Spacer(Modifier.width(6.dp))
        T(text, size = 15.sp, color = muted)
    }
}

/**
 * The quiet cipher mark inside one of MY (Ink) bubbles: first child of the clipped bubble Box, so the text draws
 * on top. Mini preset: one faint static 3–4 glyph string, never interactive, zero per-frame cost.
 */
@Composable
private fun BoxScope.BubbleCipher() {
    CipherField(Modifier.matchParentSize(), preset = CipherPreset.Mini)
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun ImageBubble(vm: HeyViewModel, m: Message, mine: Boolean, ticks: Boolean, shape: RoundedCornerShape, onLong: (() -> Unit)?, onCheckLink: (String) -> Unit) {
    val caption = (vm.openedOf(m) as? Opened.Ok)?.plain?.text
    if (caption.isNullOrBlank()) {
        Box(Modifier.clip(RoundedCornerShape(14.dp)).longPressOnly("Message actions", onLong)) {
            RemoteImage(m.attachmentId, load = { vm.image(m) }, modifier = Modifier.size(ImageW, ImageH))
            MetaRow(
                m, ticks = ticks, onDark = true, timeColor = Color.White,
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .padding(6.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(Color.Black.copy(alpha = 0.45f))
                    .padding(horizontal = 7.dp, vertical = 2.dp),
            )
        }
    } else {
        Column(
            Modifier
                .width(ImageW + 6.dp)
                .clip(shape)
                .background(if (mine) HeyColors.Ink else HeyColors.Surface)
                .longPressOnly("Message actions", onLong)
                .padding(3.dp),
        ) {
            RemoteImage(m.attachmentId, load = { vm.image(m) }, modifier = Modifier.size(ImageW, ImageH).clip(RoundedCornerShape(14.dp)))
            T(caption, Modifier.padding(start = 9.dp, end = 9.dp, top = 6.dp), size = 15.sp, lineHeight = 20.sp, color = if (mine) Color.White else HeyColors.Ink)
            val links = remember(caption) { LinkAnalyser.findLinks(caption) }
            LinkChips(links, onDark = mine, onCheck = onCheckLink, modifier = Modifier.padding(start = 9.dp, end = 9.dp, top = 6.dp))
            MetaRow(m, ticks = ticks, onDark = mine, modifier = Modifier.align(Alignment.End).padding(end = 7.dp, bottom = 2.dp))
        }
    }
}

/** A voice note: tap to play / pause. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun AudioBubble(vm: HeyViewModel, m: Message, mine: Boolean, ticks: Boolean, shape: RoundedCornerShape, onLong: (() -> Unit)?) {
    val scope = rememberCoroutineScope()
    var player by remember { mutableStateOf<MediaPlayer?>(null) }
    var playing by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(false) }
    var position by remember { mutableLongStateOf(0L) }
    DisposableEffect(Unit) { onDispose { player?.release() } }
    LaunchedEffect(playing) {
        while (playing) { delay(250); position = player?.currentPosition?.toLong() ?: 0L }
    }

    fun toggle() {
        val p = player
        if (p != null) {
            if (p.isPlaying) { p.pause(); playing = false } else { p.start(); playing = true }
            return
        }
        if (loading) return
        val id = m.attachmentId ?: return
        loading = true
        scope.launch {
            try {
                val file = vm.download(m)
                val mp = MediaPlayer().apply {
                    setDataSource(file.absolutePath)
                    setOnCompletionListener { playing = false; position = 0; it.seekTo(0) }
                    prepare()
                }
                player = mp
                mp.start()
                playing = true
            } catch (e: Exception) {
                vm.showToast("Couldn't play this voice note")
            } finally {
                loading = false
            }
        }
    }

    val accent = if (mine) Color.White else HeyColors.Cobalt
    val sub = if (mine) OnInkMuted else HeyColors.Slate
    val sealedMs = (vm.openedOf(m) as? Opened.Ok)?.plain?.durationMs ?: 0L
    val total = if (sealedMs > 0) sealedMs else (player?.duration?.toLong() ?: 0L)
    Box(
        Modifier
            .width(250.dp)
            .clip(shape)
            .background(if (mine) HeyColors.Ink else HeyColors.Surface)
            .combinedClickable(onClickLabel = if (playing) "Pause" else "Play", role = Role.Button, onClick = { toggle() }, onLongClick = onLong),
    ) {
        if (mine) BubbleCipher()
        Row(
            Modifier.fillMaxWidth().padding(start = 8.dp, end = 10.dp, top = 8.dp, bottom = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(
                Modifier.size(40.dp).clip(CircleShape).background(if (mine) Color.White.copy(alpha = 0.15f) else HeyColors.CobaltSoft),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    if (playing) Icons.Outlined.Pause else Icons.Outlined.PlayArrow,
                    contentDescription = if (playing) "Pause" else "Play voice note",
                    tint = accent,
                )
            }
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Box(Modifier.padding(top = 8.dp).fillMaxWidth().height(3.dp).clip(RoundedCornerShape(2.dp)).background(if (mine) Color.White.copy(alpha = 0.3f) else HeyColors.Line)) {
                    Box(Modifier.fillMaxWidth(if (total > 0) (position.toFloat() / total).coerceIn(0f, 1f) else 0f).height(3.dp).background(accent))
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    T(if (loading) "Loading…" else durationText(if (playing || position > 0) position else total), size = HeyType.Caption, color = sub, maxLines = 1)
                    // recorded with a voice style (5.1 §2)
                    val voice = (vm.openedOf(m) as? Opened.Ok)?.plain?.voice
                    if (voice != null) {
                        Spacer(Modifier.width(8.dp))
                        Icon(Icons.Outlined.TheaterComedy, contentDescription = "Voice mask", tint = sub, modifier = Modifier.size(13.dp))
                        Spacer(Modifier.width(3.dp))
                        T(voiceLabel(voice), size = HeyType.Caption, color = sub, maxLines = 1)
                    }
                    Spacer(Modifier.weight(1f))
                    MetaRow(m, ticks = ticks, onDark = mine)
                }
            }
        }
    }
}

/** A file or video: tap to download and open with the phone's own app. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun FileBubble(vm: HeyViewModel, m: Message, mine: Boolean, ticks: Boolean, shape: RoundedCornerShape, onLong: (() -> Unit)?, onCheckLink: (String) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    val isVideo = m.kind == "video"
    val fg = if (mine) Color.White else HeyColors.Ink
    val sub = if (mine) OnInkMuted else HeyColors.Slate
    val opened = vm.openedOf(m)
    val plain = (opened as? Opened.Ok)?.plain

    fun open() {
        if (busy) return
        val id = m.attachmentId ?: return
        busy = true
        scope.launch {
            try {
                val file = vm.download(m)
                val uri = FileProvider.getUriForFile(context, context.packageName + ".files", file)
                // Night 5 (N5-B3-2): opened as what its NAME says it is. The sender's own "mime" used to win, so a file
                // shown as "Invoice.pdf" could be handed to the phone as an app to install (media/ReceivedFile.kt).
                val type = co.peacehaven.hey.media.ReceivedFile.openType(context.contentResolver.getType(uri), plain?.mime, m.kind)
                val intent = Intent(Intent.ACTION_VIEW).setDataAndType(uri, type).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                context.startActivity(Intent.createChooser(intent, if (isVideo) "Play video" else "Open file"))
            } catch (e: Exception) {
                vm.showToast("Couldn't open this ${if (isVideo) "video" else "file"}")
            } finally {
                busy = false
            }
        }
    }

    Box(
        Modifier
            .width(260.dp)
            .clip(shape)
            .background(if (mine) HeyColors.Ink else HeyColors.Surface)
            .combinedClickable(onClickLabel = if (isVideo) "Play video" else "Open file", role = Role.Button, onClick = { open() }, onLongClick = onLong),
    ) {
        if (mine) BubbleCipher()
        Column(Modifier.fillMaxWidth().padding(start = 4.dp, end = 4.dp, top = 4.dp, bottom = 5.dp)) {
            Row(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(if (mine) Color.White.copy(alpha = 0.08f) else HeyColors.Ground).padding(10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Box(
                    Modifier.size(40.dp).clip(RoundedCornerShape(10.dp)).background(if (mine) Color.White.copy(alpha = 0.15f) else HeyColors.CobaltSoft),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        if (isVideo) Icons.Outlined.PlayArrow else Icons.AutoMirrored.Outlined.InsertDriveFile,
                        contentDescription = null,
                        tint = if (mine) Color.White else HeyColors.Cobalt,
                    )
                }
                Column(Modifier.weight(1f)) {
                    T(
                        when (opened) {
                            is Opened.Ok -> co.peacehaven.hey.media.ReceivedFile.displayName(plain?.name) ?: if (isVideo) "Video" else "File"
                            null -> if (isVideo) "Video" else "File"
                            else -> vm.previewText(opened, m.kind)
                        },
                        size = HeyType.Secondary, weight = FontWeight.SemiBold, color = fg, maxLines = 2,
                    )
                    val ms = plain?.durationMs ?: 0L
                    val bytes = plain?.size ?: 0L
                    T(
                        if (busy) "Opening…" else listOf(
                            if (isVideo) "Video" else "",
                            if (isVideo && ms > 0) durationText(ms) else "",
                            if (bytes > 0) sizeText(bytes) else "",
                        ).filter { it.isNotBlank() }.joinToString(" · "),
                        size = HeyType.Caption, color = sub, maxLines = 1,
                    )
                }
            }
            val caption = plain?.text
            if (!caption.isNullOrBlank()) {
                T(caption, Modifier.padding(start = 8.dp, end = 8.dp, top = 6.dp), size = 15.sp, lineHeight = 20.sp, color = fg)
                val links = remember(caption) { LinkAnalyser.findLinks(caption) }
                LinkChips(links, onDark = mine, onCheck = onCheckLink, modifier = Modifier.padding(start = 8.dp, end = 8.dp, top = 6.dp))
            }
            MetaRow(m, ticks = ticks, onDark = mine, modifier = Modifier.align(Alignment.End).padding(top = 4.dp, end = 6.dp))
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun VoCard(
    m: Message,
    shape: RoundedCornerShape,
    bg: Color,
    onDark: Boolean,
    sealDim: Boolean,
    title: String,
    titleColor: Color,
    sub: String,
    subColor: Color,
    ticks: Boolean,
    onLong: (() -> Unit)?,
    cta: String? = null,
    onClick: (() -> Unit)? = null,
) {
    Column(
        Modifier
            .width(272.dp)
            .clip(shape)
            .background(bg)
            .then(
                // Only the card that opens a photo is a button; the others ("Opened", "Photo destroyed") offer the
                // long press alone instead of an empty tap (A9).
                if (onClick != null) Modifier.combinedClickable(onClickLabel = cta, role = Role.Button, onClick = onClick, onLongClick = onLong)
                else Modifier.longPressOnly("Message actions", onLong)
            )
            .padding(start = 12.dp, end = 10.dp, top = 12.dp, bottom = 6.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            SealMark("1×", size = 44.dp, dim = sealDim, onDark = onDark && !sealDim)
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                T(title, size = 15.sp, weight = FontWeight.SemiBold, color = titleColor, maxLines = 1)
                T(sub, size = 13.sp, lineHeight = 18.sp, color = subColor)
                if (cta != null) T(cta, Modifier.padding(top = 4.dp), size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Cobalt)
            }
        }
        MetaRow(m, ticks = ticks, onDark = onDark, modifier = Modifier.align(Alignment.End).padding(top = 2.dp))
    }
}

/** Records a voice note to an .m4a file in the cache. */
class VoiceRecorder(private val context: android.content.Context) {
    private var recorder: MediaRecorder? = null
    private var file: File? = null
    private var startedAt = 0L

    fun start(): Boolean {
        cancel()
        return try {
            val dir = File(context.cacheDir, "voice").apply { mkdirs() }
            val f = File(dir, "note-${System.currentTimeMillis()}.m4a")
            val r = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) MediaRecorder(context) else @Suppress("DEPRECATION") MediaRecorder()
            r.setAudioSource(MediaRecorder.AudioSource.MIC)
            r.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            r.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            r.setAudioEncodingBitRate(64_000)
            r.setAudioSamplingRate(44_100)
            r.setOutputFile(f.absolutePath)
            r.prepare()
            r.start()
            recorder = r
            file = f
            startedAt = System.currentTimeMillis()
            true
        } catch (e: Exception) {
            cancel()
            false
        }
    }

    fun elapsedMs(): Long = if (recorder == null) 0 else System.currentTimeMillis() - startedAt

    /** Stops and returns the file and its length in ms, or null if nothing was recorded. */
    fun stop(): Pair<File, Long>? {
        val r = recorder ?: return null
        val f = file
        val ms = elapsedMs()
        recorder = null
        file = null
        val ok = runCatching { r.stop() }.isSuccess
        runCatching { r.release() }
        return if (ok && f != null && f.exists()) f to ms else { f?.delete(); null }
    }

    fun cancel() {
        val r = recorder ?: return
        recorder = null
        runCatching { r.stop() }
        runCatching { r.release() }
        file?.delete()
        file = null
    }
}
