package co.peacehaven.hey.ui.screens

import android.Manifest
import android.content.Intent
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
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
import androidx.compose.material.icons.outlined.Flag
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.LooksOne
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Pause
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.PushPin
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.TheaterComedy
import androidx.compose.material.icons.outlined.Timer
import androidx.compose.material.icons.outlined.Videocam
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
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

/** 18 dp corners; the tail side gets a 4 dp corner only on the last bubble of a run. */
private fun bubbleShape(mine: Boolean, tail: Boolean): RoundedCornerShape = when {
    !tail -> RoundedCornerShape(18.dp)
    mine -> RoundedCornerShape(topStart = 18.dp, topEnd = 18.dp, bottomEnd = 4.dp, bottomStart = 18.dp)
    else -> RoundedCornerShape(topStart = 18.dp, topEnd = 18.dp, bottomEnd = 18.dp, bottomStart = 4.dp)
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

    LaunchedEffect(messages.size, typing, notices.size) {
        // header item + messages + typing bubble + bottom spacer -> scroll to the spacer
        if (messages.isNotEmpty() || notices.isNotEmpty()) listState.animateScrollToItem(messages.size + (if (typing) 1 else 0) + 1)
    }

    FollowEndWhileKeyboardOpens(listState) // Night 2: the keyboard no longer hides the newest messages

    fun send() {
        val value = text.trim()
        if (value.isEmpty()) return
        // a slash command runs on this phone and is never sent (5.1 §4)
        if (runSlash(vm, host, value, { text = it }, { sheet = it })) return
        // The composer empties at once (it must: the message is already in the thread), but if the send fails the
        // words come back instead of being lost — Hey has no outbox (8.0).
        vm.sendText(userId, value) { failed -> if (text.isBlank()) text = failed }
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
                            userId, name, contact?.hasAvatar == true, { vm.avatar(it) }, HeySpace.BarAvatar,
                            online = online, ring = HeyColors.Ink, version = if (self) vm.avatarVersion else 0,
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
                    if (canVideoCall) IconBtn(Icons.Outlined.Videocam, "Video call", { vm.startCall(userId, video = true) }, tint = HeyColors.Surface)
                    if (canVoiceCall) IconBtn(Icons.Outlined.Call, "Voice call", { vm.startCall(userId, video = false) }, tint = HeyColors.Surface)
                    Box {
                        IconBtn(Icons.Outlined.MoreVert, "More options", { menuOpen = true }, tint = HeyColors.Surface)
                        DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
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

            // ---- messages ----
            LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f).fillMaxWidth(),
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
                                T("⟳ $first's line was re-issued — verify again", size = HeyType.Caption, weight = FontWeight.Medium, color = HeyColors.Danger, align = TextAlign.Center)
                            }
                        }
                        when {
                            thread == null -> T("Loading messages…", Modifier.padding(top = 24.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                            messages.isEmpty() && !self -> T("Say hey to $first", Modifier.padding(top = 24.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                        }
                    }
                }
                itemsIndexed(messages, key = { _, m -> m.id }) { i, m ->
                    val prev = messages.getOrNull(i - 1)
                    val next = messages.getOrNull(i + 1)
                    val day = dayLabel(m.createdAt)
                    val newDay = prev == null || dayLabel(prev.createdAt) != day
                    val firstOfRun = newDay || prev?.senderId != m.senderId
                    val lastOfRun = next == null || next.senderId != m.senderId || dayLabel(next.createdAt) != day
                    val mine = self || m.senderId != userId
                    Column(Modifier.fillMaxWidth()) {
                        slots.before[m.id]?.forEach { NoticePill(it.text, danger = it.danger) }
                        if (newDay) DaySeparator(day)
                        MessageRow(
                            vm = vm, m = m, userId = userId, mine = mine, ticks = mine && !self, lastOfRun = lastOfRun,
                            onDeleteRequest = { deleteId = m.id },
                            onServerSees = { serverSees = m },
                            pinned = vm.pinnedMessageId(ref) == m.id,
                            onPin = { if (vm.pinnedMessageId(ref) == m.id) vm.unpin(ref) else vm.pinMessage(ref, m.id) },
                            onCheckLink = { sheet = ToolSheet.Link(it) },
                            onSendNow = { vm.sendScheduledNow(ref, m.id) },
                            onCancelScheduled = { cancelScheduledId = m.id },
                            // their message, long-pressed: report just this one (as on iPhone)
                            onReport = if (!mine && !self && !m.deleted) ({ report = ReportTarget(userId, contact?.name ?: name, selected = m.id) }) else null,
                            modifier = Modifier.padding(top = if (newDay) 0.dp else if (firstOfRun) 10.dp else 2.dp),
                        )
                    }
                }
                if (typing) {
                    item { TypingBubble() }
                }
                item {
                    Column(Modifier.fillMaxWidth()) {
                        slots.after.forEach { NoticePill(it.text, danger = it.danger) }
                        Spacer(Modifier.size(4.dp))
                    }
                }
            }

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
                            when {
                                // long-press send → send later (5.1 §7)
                                text.isNotBlank() -> HoldButton(
                                    Icons.AutoMirrored.Outlined.Send, "Send", "Send later",
                                    onTap = { send() },
                                    onHold = { sheet = ToolSheet.Schedule(if (text.trim().startsWith("/")) "" else text.trim()); text = "" },
                                )
                                // long-press the mic → voice style (5.1 §2)
                                canAudio -> Box {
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
                                else -> IconBtn(Icons.AutoMirrored.Outlined.Send, "Send", {}, tint = Color.White, size = 48.dp, background = HeyColors.Ink.copy(alpha = 0.3f), enabled = false)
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

    ChatToolSheets(vm, host, sheet, show = { sheet = it }, close = { sheet = null })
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

@Composable
private fun TypingBubble() {
    Row(Modifier.fillMaxWidth().padding(top = 10.dp)) {
        Row(
            Modifier
                .clip(bubbleShape(mine = false, tail = true))
                .background(HeyColors.Surface)
                .padding(horizontal = 14.dp, vertical = 14.dp)
                .semantics { contentDescription = "Typing" },
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) { repeat(3) { Box(Modifier.size(7.dp).clip(CircleShape).background(HeyColors.SlateLight)) } }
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
    val clipboard = LocalClipboardManager.current
    val body = (vm.openedOf(m) as? Opened.Ok)?.plain?.text
    val canCopy = !m.deleted && m.kind == "text" && !body.isNullOrEmpty()
    val canDelete = mine && !m.deleted && !m.scheduled
    val onLong: (() -> Unit) = { menu = true }
    val shape = bubbleShape(mine, lastOfRun)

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
                        onClick = { menu = false; clipboard.setText(AnnotatedString(body)) },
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
                val type = plain?.mime?.takeIf { it.contains('/') } ?: context.contentResolver.getType(uri) ?: if (isVideo) "video/*" else "*/*"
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
                            is Opened.Ok -> plain?.name ?: if (isVideo) "Video" else "File"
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
