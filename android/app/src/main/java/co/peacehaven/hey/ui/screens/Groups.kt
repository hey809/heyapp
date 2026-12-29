package co.peacehaven.hey.ui.screens

import android.Manifest
import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.InsertDriveFile
import androidx.compose.material.icons.automirrored.outlined.Logout
import androidx.compose.material.icons.automirrored.outlined.Send
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material.icons.outlined.KeyboardArrowDown
import androidx.compose.material.icons.outlined.ErrorOutline
import androidx.compose.material.icons.outlined.AdminPanelSettings
import androidx.compose.material.icons.outlined.AttachFile
import androidx.compose.material.icons.outlined.CameraAlt
import androidx.compose.material.icons.outlined.Campaign
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.Flag
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.GroupAdd
import androidx.compose.material.icons.outlined.Groups
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.NotificationsOff
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.PersonAdd
import androidx.compose.material.icons.outlined.PersonRemove
import androidx.compose.material.icons.outlined.PlayArrow
import androidx.compose.material.icons.outlined.PushPin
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
import androidx.compose.runtime.snapshotFlow
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.derivedStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.FileProvider
import co.peacehaven.hey.ChatRef
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.crypto.Opened
import co.peacehaven.hey.disappearLabel
import co.peacehaven.hey.links.LinkAnalyser
import co.peacehaven.hey.scheduleLabel
import co.peacehaven.hey.firstOf
import co.peacehaven.hey.initialsOf
import co.peacehaven.hey.net.Group
import co.peacehaven.hey.net.GroupMember
import co.peacehaven.hey.net.GroupMessage
import co.peacehaven.hey.net.clockTime
import co.peacehaven.hey.net.dayLabel
import co.peacehaven.hey.net.durationText
import co.peacehaven.hey.net.shortTime
import co.peacehaven.hey.net.sizeText
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.BarCipher
import co.peacehaven.hey.ui.Chip
import co.peacehaven.hey.ui.CipherField
import co.peacehaven.hey.ui.CipherPreset
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.Divider
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.Fab
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.HeyHaptic
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.LoadingState
import co.peacehaven.hey.ui.FollowEndWhileKeyboardOpens
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ListBottomPadding
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.longPressOnly
import co.peacehaven.hey.ui.rememberHaptics
import co.peacehaven.hey.ui.MainMenuButton
import co.peacehaven.hey.ui.RemoteImage
import co.peacehaven.hey.ui.ReportSheet
import co.peacehaven.hey.ui.ReportTarget
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SearchField
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.SheetAction
import co.peacehaven.hey.ui.SkeletonList
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.TabTopBar
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.UnreadBadge
import co.peacehaven.hey.ui.hasMicPermission
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeyRadius
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.toneFor
import co.peacehaven.hey.voice.MaskedRecorder
import co.peacehaven.hey.voice.VoiceStyle
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

// ---- shared bits ---------------------------------------------------------------------------------

private val InputText = TextStyle(fontFamily = Body, fontSize = 16.sp, lineHeight = 22.sp, color = HeyColors.Ink)

/** Sender name colours in group chats: dark, readable on white (all ≥ 4.5:1), stable per person. */
private val SenderPalette = listOf(
    Color(0xFF1B3FAE), // cobalt deep
    Color(0xFF177A55), // green
    Color(0xFF9A4A10), // umber
    Color(0xFF7A2E8C), // plum
    Color(0xFFB0303F), // crimson
    Color(0xFF0F6A75), // teal
)

private fun senderColor(senderId: String?): Color =
    SenderPalette[((senderId ?: "").hashCode() and 0x7FFFFFFF) % SenderPalette.size]

private fun membersText(n: Int): String = if (n == 1) "1 member" else "$n members"

private fun kindLabel(g: Group): String = if (g.isCommunity) "Community" else "Group"

/** One-line preview of a group's last message, from the text this phone decrypted (system lines are server-made). */
private fun previewOf(vm: HeyViewModel, m: GroupMessage?, myId: String?): String {
    if (m == null) return "No messages yet"
    if (vm.clearedBefore("g:${m.groupId}", m.createdAt)) return "" // cleared on this phone (/clear)
    if (m.kind == "system") return m.text.orEmpty()
    val first = m.senderName.substringBefore(' ')
    val who = when {
        m.senderId != null && m.senderId == myId -> "You: "
        first.isNotBlank() -> "$first: "
        else -> ""
    }
    if (m.deleted) return who + "Message deleted"
    return who + vm.previewText(vm.openedOf(m), m.kind)
}

/** A group's photo, or its initials on a rounded square (groups are squares, people are circles). */
@Composable
private fun GroupAvatar(vm: HeyViewModel, g: Group, size: Dp) {
    val version = vm.avatarVersion
    var bitmap by remember(g.id, g.hasAvatar, version) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(g.id, g.hasAvatar, version) { bitmap = if (g.hasAvatar) vm.groupAvatar(g.id) else null }
    val shape = RoundedCornerShape(size * 0.28f)
    val b = bitmap
    if (b != null) {
        Image(b, contentDescription = null, contentScale = ContentScale.Crop, modifier = Modifier.size(size).clip(shape))
    } else {
        Box(
            Modifier.size(size).clip(shape).background(if (g.isCommunity) HeyColors.CobaltSoft else toneFor(g.id)),
            contentAlignment = Alignment.Center,
        ) {
            T(
                initialsOf(g.name),
                size = (size.value * 0.36f).sp,
                weight = FontWeight.SemiBold,
                color = if (g.isCommunity) HeyColors.CobaltDeep else HeyColors.InkSoft,
            )
        }
    }
}

/** Time + unread badge + mute icon, for the trailing side of a group row. */
@Composable
private fun GroupMeta(g: Group, muted: Boolean) {
    val unread = g.unread
    T(
        shortTime(g.lastMessage?.createdAt ?: g.createdAt),
        size = HeyType.Caption,
        color = if (unread > 0) HeyColors.Cobalt else HeyColors.SlateLight,
        weight = if (unread > 0) FontWeight.SemiBold else FontWeight.Normal,
    )
    Row(Modifier.heightIn(min = 20.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        if (muted) Icon(Icons.Outlined.NotificationsOff, contentDescription = "Muted", tint = HeyColors.SlateLight, modifier = Modifier.size(16.dp))
        UnreadBadge(unread)
    }
}

/**
 * A rounded text field on Ground (same family as SearchField and the chat composer).
 *
 * Night 3: the whole rounded box is the field (BasicTextField's decorationBox) — before, only the 22 dp text line
 * inside it took a tap, so a tap on the box's padding did nothing. Once something is typed the placeholder moves up
 * into a small label ("Group name" over "CI group"), so a filled form still says what each box is.
 * [maxLength] > 0 shows "n/max" under the box once the text is within 20 characters of the limit (it was cut silently).
 */
@Composable
private fun GroupField(
    value: String,
    onChange: (String) -> Unit,
    placeholder: String,
    singleLine: Boolean,
    capitalization: KeyboardCapitalization,
    modifier: Modifier = Modifier,
    maxLength: Int = 0,
) {
    // Night 3 (AU1's field style, as SearchField): an Ink outline while focused, so it's clear which box you're typing in.
    var focused by remember { mutableStateOf(false) }
    val box = RoundedCornerShape(HeyRadius.Md)
    Column(modifier.fillMaxWidth()) {
        BasicTextField(
            value = value,
            onValueChange = { onChange(if (maxLength > 0) it.take(maxLength) else it) },
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = 52.dp)
                .clip(box)
                .background(HeyColors.Ground)
                .then(if (focused) Modifier.border(1.5.dp, HeyColors.Ink, box) else Modifier)
                .onFocusChanged { focused = it.isFocused }
                .semantics { contentDescription = placeholder },
            textStyle = InputText,
            keyboardOptions = KeyboardOptions(capitalization = capitalization),
            singleLine = singleLine,
            maxLines = if (singleLine) 1 else 5,
            cursorBrush = SolidColor(HeyColors.Cobalt),
            decorationBox = { inner ->
                Column(
                    Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = if (value.isEmpty()) 15.dp else 8.dp),
                ) {
                    // The label is decoration: the field already carries [placeholder] as its name (A11y: not twice).
                    if (value.isNotEmpty()) T(placeholder, Modifier.clearAndSetSemantics {}, size = 12.sp, weight = FontWeight.Medium, color = HeyColors.Slate, maxLines = 1)
                    Box(Modifier.fillMaxWidth()) {
                        if (value.isEmpty()) T(placeholder, Modifier.clearAndSetSemantics {}, size = HeyType.Body, color = HeyColors.Slate, maxLines = 1) // Slate on Ground: 5.41:1 (SlateLight was 4.34:1, A6)
                        inner()
                    }
                }
            },
        )
        if (maxLength > 0 && value.length >= maxLength - 20) {
            T(
                "${value.length}/$maxLength",
                Modifier.fillMaxWidth().padding(top = 4.dp, end = 4.dp),
                size = HeyType.Caption, color = if (value.length >= maxLength) HeyColors.Danger else HeyColors.Slate, align = TextAlign.End,
            )
        }
    }
}

/** Round 24 dp selection check: Cobalt with a tick when selected, an outline otherwise. */
@Composable
private fun SelectCheck(selected: Boolean) {
    if (selected) {
        Box(Modifier.size(24.dp).clip(CircleShape).background(HeyColors.Cobalt), contentAlignment = Alignment.Center) {
            Icon(Icons.Outlined.Check, contentDescription = "Selected", tint = Color.White, modifier = Modifier.size(16.dp))
        }
    } else {
        Box(Modifier.size(24.dp).clip(CircleShape).border(1.5.dp, HeyColors.LineStrong, CircleShape))
    }
}

/** The name line at the top of a bottom sheet about one thing (a group, a person). */
@Composable
private fun SheetTitle(text: String, leading: @Composable () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 4.dp, bottom = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        leading()
        T(text, Modifier.weight(1f), size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink, maxLines = 1)
    }
}

/** A slim cobalt "add" row (Add group, Add members). [iconBox] is the leading column width so the text lines up with the rows below. */
@Composable
private fun AddRow(label: String, icon: ImageVector, iconBox: Dp, startPadding: Dp, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClick = onClick)
            .heightIn(min = 56.dp)
            .padding(start = startPadding, end = HeySpace.Gutter),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Box(Modifier.size(iconBox), contentAlignment = Alignment.Center) {
            Icon(icon, contentDescription = null, tint = HeyColors.Cobalt, modifier = Modifier.size(22.dp))
        }
        T(label, size = 15.sp, weight = FontWeight.Medium, color = HeyColors.Cobalt, maxLines = 1)
    }
}

// ---- Groups tab ------------------------------------------------------------------------------------

@Composable
fun GroupsScreen(vm: HeyViewModel) {
    // Night 3 (IU4 parity): the VM has no "groups loaded" flag, so the tab waits on its own refresh — an empty list
    // shows skeleton rows until the server has answered, instead of flashing "No groups yet" on every first open.
    // The refresh never throws (launchSafe), so a failed load still ends in the empty state, not a stuck skeleton.
    var loaded by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) { vm.refreshGroups().join(); loaded = true }
    // location-locked groups (5.1 §8) are hidden on this phone away from their place
    val groups = vm.groups.filter { !vm.lockedOut("g:${it.id}") }.map { c -> c.copy(groups = c.groups.filter { !vm.lockedOut("g:${it.id}") }) }
    val myId = vm.me?.id
    val communities = groups.filter { it.isCommunity }
    val childIds = communities.flatMap { c -> c.groups.map { it.id } }.toSet()
    val plain = groups.filter { !it.isCommunity && it.id !in childIds }
    var contextFor by remember { mutableStateOf<Group?>(null) }
    var newSheet by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()

    fun openGroup(g: Group) {
        if (g.isMember) vm.open(Screen.GroupChat(g.id)) else vm.open(Screen.GroupInfo(g.id))
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            TabTopBar("Groups") { MainMenuButton(vm) }
            if (groups.isEmpty() && !loaded) {
                SkeletonList(count = 4, label = "Loading your groups…")
            } else if (groups.isEmpty()) {
                EmptyState(
                    Icons.Outlined.Groups, "No groups yet", "Start a group with your connections.",
                    actionLabel = "New group", onAction = { vm.open(Screen.CreateGroup(null, false)) },
                )
            } else {
                LazyColumn(Modifier.fillMaxSize(), state = listState, contentPadding = ListBottomPadding) {
                    communities.forEachIndexed { index, c ->
                        if (index > 0) item(key = "band:${c.id}") { Spacer(Modifier.fillMaxWidth().height(8.dp).background(HeyColors.Ground)) }
                        item(key = "c:${c.id}") {
                            ListRow(
                                modifier = Modifier.animateItem(),
                                title = { RowTitle(c.name) },
                                subtitle = { RowSubtitle("Community · ${membersText(c.memberCount)}") },
                                leading = { GroupAvatar(vm, c, HeySpace.ListAvatar) },
                                trailing = if (c.unread > 0 || c.id in vm.muted) ({ GroupMeta(c, c.id in vm.muted) }) else null,
                                onClick = { openGroup(c) },
                                onLongClick = { contextFor = c },
                            )
                        }
                        items(c.groups, key = { "g:${it.id}" }) { child ->
                            // 64 + the row's own 16 dp gutter = 80 dp: the 40 dp avatar lines up under the community's name.
                            ListRow(
                                modifier = Modifier.animateItem().padding(start = 64.dp),
                                title = { RowTitle(child.name) },
                                subtitle = {
                                    if (child.isMember) RowSubtitle(previewOf(vm, child.lastMessage, myId))
                                    else RowSubtitle("Not joined · ${membersText(child.memberCount)}")
                                },
                                leading = { GroupAvatar(vm, child, 40.dp) },
                                trailing = if (child.isMember) ({ GroupMeta(child, child.id in vm.muted) }) else null,
                                onClick = { openGroup(child) },
                                onLongClick = { contextFor = child },
                            )
                        }
                        if (c.isAdmin) {
                            item(key = "add:${c.id}") {
                                AddRow("Add group", Icons.Outlined.Add, iconBox = 40.dp, startPadding = 80.dp) { vm.open(Screen.CreateGroup(c.id, false)) }
                            }
                        }
                    }
                    if (communities.isNotEmpty() && plain.isNotEmpty()) {
                        item(key = "band:groups") { Spacer(Modifier.fillMaxWidth().height(8.dp).background(HeyColors.Ground)) }
                    }
                    items(plain, key = { "p:${it.id}" }) { g ->
                        ListRow(
                            modifier = Modifier.animateItem(),
                            title = { RowTitle(g.name) },
                            subtitle = {
                                if (g.isMember) RowSubtitle(previewOf(vm, g.lastMessage, myId))
                                else RowSubtitle("Not joined · ${membersText(g.memberCount)}")
                            },
                            leading = { GroupAvatar(vm, g, HeySpace.ListAvatar) },
                            trailing = if (g.isMember) ({ GroupMeta(g, g.id in vm.muted) }) else null,
                            onClick = { openGroup(g) },
                            onLongClick = { contextFor = g },
                        )
                    }
                }
            }
        }
        // Night 3 (AU1's extended FAB): the words as well as the icon, folded to the icon once the list scrolls.
        Fab(Icons.Outlined.GroupAdd, "New group", { newSheet = true }, Modifier.align(Alignment.BottomEnd), text = "New group", expanded = listState.firstVisibleItemIndex == 0)
    }

    val ctx = contextFor
    if (ctx != null) {
        val isMuted = ctx.id in vm.muted
        HeySheet(onDismiss = { contextFor = null }) {
            SheetTitle(ctx.name) { GroupAvatar(vm, ctx, 40.dp) }
            if (ctx.isMember) {
                SettingsRow(
                    if (isMuted) Icons.Outlined.Notifications else Icons.Outlined.NotificationsOff,
                    if (isMuted) "Unmute" else "Mute",
                    onClick = { contextFor = null; vm.toggleMute(ctx.id) },
                )
            }
            SettingsRow(Icons.Outlined.Info, "${kindLabel(ctx)} info", onClick = { contextFor = null; vm.open(Screen.GroupInfo(ctx.id)) })
        }
    }

    if (newSheet) {
        // AU1's sheet heading: says what the choice is about before the two rows.
        HeySheet(onDismiss = { newSheet = false }, title = "Create") {
            // Night 3: what each one is, in the iPhone's words (GroupsTab.swift) — "community" means nothing to a first-timer.
            SettingsRow(Icons.Outlined.GroupAdd, "New group", subtitle = "Chat with a few people", onClick = { newSheet = false; vm.open(Screen.CreateGroup(null, false)) })
            SettingsRow(Icons.Outlined.Campaign, "New community", subtitle = "Groups and announcements under one name", onClick = { newSheet = false; vm.open(Screen.CreateGroup(null, true)) })
        }
    }
}

// ---- create a group / community --------------------------------------------------------------------

private data class Pick(val id: String, val name: String, val hasAvatar: Boolean, val verified: Boolean, val detail: String)

@Composable
fun CreateGroupScreen(vm: HeyViewModel, parentId: String?, community: Boolean) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    var name by remember { mutableStateOf("") }
    var description by remember { mutableStateOf("") }
    var query by remember { mutableStateOf("") }
    val chosen = remember { mutableStateListOf<String>() }
    var saving by remember { mutableStateOf(false) }
    LaunchedEffect(parentId) { if (parentId != null) vm.loadGroup(parentId) }
    LaunchedEffect(vm.toast) { if (saving && vm.toast != null) saving = false }

    val myId = vm.me?.id
    val parent = parentId?.let { vm.group(it) }
    val parentMembers = parentId?.let { vm.groupMembers[it] }.orEmpty()
    val connections = vm.conversations.map { it.contact }
    val people: List<Pick> = (
        parentMembers.map { Pick(it.id, it.name, it.hasAvatar, it.verified, it.username?.let { u -> "@$u" } ?: "") } +
            connections.map { Pick(it.id, it.name, it.hasAvatar, it.verified, it.headline.ifBlank { it.username?.let { u -> "@$u" } ?: "" }) }
        ).filter { it.id != myId }.distinctBy { it.id }
    val q = query.trim()
    val shown = if (q.isEmpty()) people else people.filter { it.name.contains(q, ignoreCase = true) || it.detail.contains(q, ignoreCase = true) }
    val selected = chosen.mapNotNull { id -> people.firstOrNull { it.id == id } }

    val title = when {
        community -> "New community"
        parent != null -> "New group in ${parent.name}"
        else -> "New group"
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar(title, onBack = { vm.back() })
            LazyColumn(Modifier.weight(1f).fillMaxWidth()) {
                item(key = "fields") {
                    Column(
                        Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        GroupField(name, { name = it }, if (community) "Community name" else "Group name", singleLine = true, capitalization = KeyboardCapitalization.Words, maxLength = 100)
                        GroupField(description, { description = it }, "Description (optional)", singleLine = false, capitalization = KeyboardCapitalization.Sentences, maxLength = 1000)
                    }
                }
                item(key = "header") { SectionHeader("Add members · ${chosen.size} selected") }
                if (selected.isNotEmpty()) {
                    item(key = "selected") {
                        Row(
                            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = HeySpace.Gutter, vertical = 6.dp),
                            horizontalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            selected.forEach { p ->
                                Column(
                                    Modifier
                                        .width(56.dp)
                                        .clip(RoundedCornerShape(10.dp))
                                        .clickable(role = Role.Button) { chosen.remove(p.id) }
                                        .semantics { contentDescription = "Remove ${p.name}" }
                                        .padding(vertical = 4.dp),
                                    horizontalAlignment = Alignment.CenterHorizontally,
                                    verticalArrangement = Arrangement.spacedBy(4.dp),
                                ) {
                                    Box(Modifier.size(48.dp)) {
                                        AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, 48.dp, version = vm.avatarVersion)
                                        Box(
                                            Modifier
                                                .align(Alignment.BottomEnd)
                                                .size(20.dp)
                                                .clip(CircleShape)
                                                .background(HeyColors.Surface)
                                                .padding(2.dp)
                                                .clip(CircleShape)
                                                .background(HeyColors.Slate),
                                            contentAlignment = Alignment.Center,
                                        ) { Icon(Icons.Outlined.Close, contentDescription = null, tint = Color.White, modifier = Modifier.size(11.dp)) }
                                    }
                                    T(firstOf(p.name), size = 12.sp, color = HeyColors.Ink, maxLines = 1)
                                }
                            }
                        }
                    }
                }
                if (people.isNotEmpty()) {
                    item(key = "search") {
                        SearchField(query, { query = it }, "Search people", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 6.dp))
                    }
                }
                items(shown, key = { it.id }) { p ->
                    val on = p.id in chosen
                    ListRow(
                        title = { RowTitle(p.name, verified = p.verified) },
                        subtitle = if (p.detail.isNotBlank()) ({ RowSubtitle(p.detail) }) else null,
                        leading = { AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, version = vm.avatarVersion) },
                        trailing = { SelectCheck(on) },
                        onClick = { if (on) chosen.remove(p.id) else chosen.add(p.id) },
                    )
                }
                if (people.isEmpty()) {
                    item(key = "none") {
                        // Same words as iPhone (GroupScreens.swift).
                        T("Connect with people first, then add them here.", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 12.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                    }
                } else if (shown.isEmpty()) {
                    item(key = "nomatch") {
                        T("No one matches “$q”.", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 12.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                    }
                }
                item(key = "end") { Spacer(Modifier.height(16.dp)) }
            }
            Divider(Modifier.fillMaxWidth())
            Column(
                Modifier
                    .fillMaxWidth()
                    .background(HeyColors.Surface)
                    .navigationBarsPadding()
                    .imePadding()
                    .padding(horizontal = HeySpace.Gutter, vertical = 12.dp),
            ) {
                // Night 3: a greyed-out button with no reason given left a first-timer stuck — say what is missing,
                // and that members are not (members can be added later from the group's info).
                val hint = when {
                    saving -> null
                    name.isBlank() -> if (community) "Give the community a name to create it." else "Give the group a name to create it."
                    chosen.isEmpty() && parentId == null -> "You can add members later."
                    else -> null
                }
                if (hint != null) {
                    T(hint, Modifier.fillMaxWidth().padding(bottom = 8.dp), size = HeyType.Caption, color = HeyColors.Slate, align = TextAlign.Center)
                }
                // Night 3: AU1's busy state — the spinner shows it's working and the label stays "Create group"
                // (CI finds it; it used to turn into "Creating…").
                HeyButton(
                    if (community) "Create community" else "Create group",
                    onClick = {
                        saving = true
                        vm.createGroup(name, description, community, parentId, chosen.toList()) { g ->
                            saving = false
                            vm.back()
                            vm.open(Screen.GroupChat(g.id))
                        }
                    },
                    enabled = name.isNotBlank(),
                    loading = saving,
                    haptic = HeyHaptic.Confirm,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding().padding(bottom = 112.dp)) // clear of the hint line + button
    }
}

// ---- group info -------------------------------------------------------------------------------------

@Composable
fun GroupInfoScreen(vm: HeyViewModel, groupId: String) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(groupId) { vm.loadGroup(groupId) }
    val g = vm.group(groupId)
    val myId = vm.me?.id
    val members = vm.groupMembers[groupId].orEmpty()
    val isMuted = groupId in vm.muted

    var editOpen by remember { mutableStateOf(false) }
    var editName by remember { mutableStateOf("") }
    var editDescription by remember { mutableStateOf("") }
    var addOpen by remember { mutableStateOf(false) }
    val toAdd = remember { mutableStateListOf<String>() }
    var memberSheet by remember { mutableStateOf<GroupMember?>(null) }
    var confirmRemove by remember { mutableStateOf<GroupMember?>(null) }
    var confirmLeave by remember { mutableStateOf(false) }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> if (uri != null) vm.setGroupPhoto(groupId, uri) }

    fun openChat() {
        // Came here from the chat? Go back to it instead of stacking a second copy.
        val below = vm.stack.getOrNull(vm.stack.size - 2)
        if (below == Screen.GroupChat(groupId)) vm.back() else vm.open(Screen.GroupChat(groupId))
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar(
                title = if (g?.isCommunity == true) "Community info" else "Group info",
                onBack = { vm.back() },
                actions = {
                    if (g != null && g.isAdmin) {
                        IconBtn(Icons.Outlined.Edit, "Edit name and description", {
                            editName = g.name
                            editDescription = g.description
                            editOpen = true
                        }, tint = HeyColors.Surface)
                    }
                },
            )
            if (g == null) {
                LoadingState(modifier = Modifier.padding(top = HeySpace.Xxxl))
            } else {
                val sorted = members.sortedWith(compareBy<GroupMember>({ it.id != myId }, { it.role != "admin" }, { it.name.lowercase() }))
                val count = if (members.isEmpty()) g.memberCount else members.size
                LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = PaddingValues(bottom = 24.dp)) {
                    // ---- header ----
                    item(key = "header") {
                        Column(
                            Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 12.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            val changePhoto = { picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)) }
                            Box(Modifier.size(102.dp)) {
                                Box(
                                    Modifier
                                        .align(Alignment.TopStart)
                                        .clip(RoundedCornerShape(27.dp))
                                        .clickable(enabled = g.isAdmin, role = Role.Button, onClick = changePhoto)
                                        // TalkBack stops on the worded button under the name instead (one stop, A10).
                                        .clearAndSetSemantics {},
                                ) { GroupAvatar(vm, g, 96.dp) }
                                if (g.isAdmin) {
                                    // Decoration only (ACCESSIBILITY.md A10). It was a second, unnamed 26 dp button doing
                                    // what the named avatar above already does. With no click of its own, a tap on it
                                    // falls through to the avatar, and TalkBack does not stop on it.
                                    Box(
                                        Modifier
                                            .align(Alignment.BottomEnd)
                                            .size(26.dp)
                                            .clearAndSetSemantics {}
                                            .clip(CircleShape)
                                            .background(HeyColors.Surface)
                                            .padding(2.dp)
                                            .clip(CircleShape)
                                            .background(HeyColors.Ink),
                                        contentAlignment = Alignment.Center,
                                    ) { Icon(Icons.Outlined.CameraAlt, contentDescription = null, tint = Color.White, modifier = Modifier.size(13.dp)) }
                                }
                            }
                            Spacer(Modifier.height(6.dp))
                            T(g.name, size = HeyType.Hero, weight = FontWeight.Bold, family = Display, color = HeyColors.Ink, align = TextAlign.Center, maxLines = 2, lineHeight = 32.sp, letterSpacing = (-0.3).sp) // 32 sp: a two-line name overlapped at the inherited 24 sp
                            T("${kindLabel(g)} · ${membersText(count)}", size = HeyType.Secondary, color = HeyColors.Slate)
                            if (g.isAdmin) {
                                // Night 3: the photo could only be changed by guessing that the avatar is a button (a
                                // 26 dp camera badge was the only hint). Now it says so, in words, with a 48 dp target.
                                Row(
                                    Modifier
                                        .heightIn(min = 48.dp)
                                        .clip(RoundedCornerShape(24.dp))
                                        .clickable(role = Role.Button, onClick = changePhoto)
                                        .padding(horizontal = 12.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    Icon(Icons.Outlined.CameraAlt, contentDescription = null, tint = HeyColors.Cobalt, modifier = Modifier.size(18.dp))
                                    T(
                                        when {
                                            g.hasAvatar && g.isCommunity -> "Change community photo"
                                            g.hasAvatar -> "Change group photo"
                                            g.isCommunity -> "Add community photo"
                                            else -> "Add group photo"
                                        },
                                        size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Cobalt, maxLines = 1,
                                    )
                                }
                            }
                            if (g.description.isNotBlank()) {
                                T(g.description, Modifier.padding(top = 4.dp), size = HeyType.Body, color = HeyColors.Ink, align = TextAlign.Center, lineHeight = 22.sp)
                            }
                        }
                    }
                    // ---- actions ----
                    item(key = "actions") {
                        if (!g.isMember) {
                            HeyButton(
                                if (g.isCommunity) "Join community" else "Join group",
                                onClick = { vm.joinGroup(groupId) },
                                modifier = Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
                            )
                        } else {
                            // Night 3: two actions, Message (Announcements) and Mute, as on iPhone. "Add members" was here
                            // AND the first row of the member list below (walk 54: twice on one screen); it stays in the
                            // list, next to the people it adds to. Two shares of the width also fit "Announcements",
                            // which three 96 dp slots cut to "Announcem…" on a 320 dp phone.
                            Row(
                                Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 4.dp),
                                horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
                            ) {
                                val share = Modifier.weight(1f).widthIn(max = 128.dp)
                                SheetAction(
                                    Icons.Outlined.ChatBubbleOutline, if (g.isCommunity) "Announcements" else "Message", HeyColors.Cobalt, { openChat() }, share,
                                )
                                SheetAction(
                                    if (isMuted) Icons.Outlined.Notifications else Icons.Outlined.NotificationsOff,
                                    if (isMuted) "Unmute" else "Mute",
                                    HeyColors.Cobalt, { vm.toggleMute(groupId) }, share,
                                )
                            }
                        }
                    }
                    // ---- groups in a community ----
                    if (g.isCommunity && (g.groups.isNotEmpty() || g.isAdmin)) {
                        item(key = "groups-band") { Spacer(Modifier.fillMaxWidth().padding(top = 12.dp).height(8.dp).background(HeyColors.Ground)) }
                        item(key = "groups-header") { SectionHeader("Groups in this community") }
                        if (g.isAdmin) {
                            item(key = "groups-add") {
                                AddRow("Add group", Icons.Outlined.Add, iconBox = HeySpace.ListAvatar, startPadding = HeySpace.Gutter) { vm.open(Screen.CreateGroup(groupId, false)) }
                            }
                        }
                        items(g.groups, key = { "cg:${it.id}" }) { child ->
                            ListRow(
                                title = { RowTitle(child.name) },
                                subtitle = { RowSubtitle(membersText(child.memberCount)) },
                                leading = { GroupAvatar(vm, child, HeySpace.ListAvatar) },
                                trailing = if (!child.isMember) ({ Chip("Join", HeyColors.CobaltSoft, HeyColors.CobaltDeep) }) else null,
                                onClick = { if (child.isMember) vm.open(Screen.GroupChat(child.id)) else vm.open(Screen.GroupInfo(child.id)) },
                            )
                        }
                    }
                    // ---- members ----
                    item(key = "members-band") { Spacer(Modifier.fillMaxWidth().padding(top = 12.dp).height(8.dp).background(HeyColors.Ground)) }
                    item(key = "members-header") { SectionHeader(membersText(count)) }
                    if (g.isAdmin) {
                        item(key = "members-add") {
                            AddRow("Add members", Icons.Outlined.PersonAdd, iconBox = HeySpace.ListAvatar, startPadding = HeySpace.Gutter) { toAdd.clear(); addOpen = true }
                        }
                    }
                    items(sorted, key = { "m:${it.id}" }) { m ->
                        val isMe = m.id == myId
                        val uname = m.username
                        val memberOnline = vm.online[m.id] ?: m.online
                        // The word as well as the green dot, so being online is not told by colour alone.
                        val memberLine = listOfNotNull(
                            "online".takeIf { memberOnline && !isMe },
                            uname?.takeIf { it.isNotBlank() }?.let { "@$it" },
                        ).joinToString(" · ")
                        ListRow(
                            title = { RowTitle(if (isMe) "You" else m.name, verified = m.verified) },
                            subtitle = if (memberLine.isNotEmpty()) ({ RowSubtitle(memberLine) }) else null,
                            // Day 4 (D3): your own row follows your profile at once (the member list is cached); every photo refreshes on a change.
                            leading = { AvatarImage(m.id, m.name, if (isMe) vm.me?.hasAvatar ?: m.hasAvatar else m.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, online = memberOnline, version = vm.avatarVersion) },
                            trailing = if (m.role == "admin") ({ Chip("Admin", HeyColors.CobaltSoft, HeyColors.CobaltDeep) }) else null,
                            onClick = if (isMe) null else ({ memberSheet = m }),
                        )
                    }
                    // ---- leave ----
                    if (g.isMember) {
                        item(key = "leave-band") { Spacer(Modifier.fillMaxWidth().padding(top = 12.dp).height(8.dp).background(HeyColors.Ground)) }
                        item(key = "leave") {
                            SettingsRow(Icons.AutoMirrored.Outlined.Logout, if (g.isCommunity) "Leave community" else "Leave group", onClick = { confirmLeave = true }, danger = true)
                        }
                    }
                    item(key = "end") { Spacer(Modifier.navigationBarsPadding()) }
                }

                // ---- sheets & dialogs (need the group) ----
                if (editOpen) {
                    HeySheet(onDismiss = { editOpen = false }, title = if (g.isCommunity) "Edit community" else "Edit group") {
                        Column(
                            Modifier.fillMaxWidth().imePadding().padding(horizontal = HeySpace.Gutter),
                            verticalArrangement = Arrangement.spacedBy(12.dp),
                        ) {
                            GroupField(editName, { editName = it }, "Name", singleLine = true, capitalization = KeyboardCapitalization.Words, maxLength = 100)
                            GroupField(editDescription, { editDescription = it }, "Description (optional)", singleLine = false, capitalization = KeyboardCapitalization.Sentences, maxLength = 1000)
                            HeyButton(
                                "Save",
                                onClick = { vm.editGroup(groupId, editName, editDescription); editOpen = false },
                                enabled = editName.isNotBlank(),
                                modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
                            )
                        }
                    }
                }

                if (addOpen) {
                    val candidates = vm.conversations.map { it.contact }.filter { c -> c.id != myId && members.none { it.id == c.id } }
                    HeySheet(onDismiss = { addOpen = false }, title = "Add members") {
                        if (candidates.isEmpty()) {
                            T("All your connections are already here.", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 16.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                        } else {
                            LazyColumn(Modifier.fillMaxWidth().heightIn(max = 420.dp)) {
                                items(candidates, key = { it.id }) { c ->
                                    val on = c.id in toAdd
                                    ListRow(
                                        title = { RowTitle(c.name, verified = c.verified) },
                                        subtitle = if (c.headline.isNotBlank()) ({ RowSubtitle(c.headline) }) else null,
                                        leading = { AvatarImage(c.id, c.name, c.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, version = vm.avatarVersion) },
                                        trailing = { SelectCheck(on) },
                                        onClick = { if (on) toAdd.remove(c.id) else toAdd.add(c.id) },
                                    )
                                }
                            }
                            HeyButton(
                                if (toAdd.isEmpty()) "Add" else "Add ${toAdd.size}",
                                onClick = { vm.addGroupMembers(groupId, toAdd.toList()); addOpen = false },
                                enabled = toAdd.isNotEmpty(),
                                modifier = Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
                            )
                        }
                    }
                }

                val ms = memberSheet
                if (ms != null) {
                    HeySheet(onDismiss = { memberSheet = null }) {
                        SheetTitle(ms.name) { AvatarImage(ms.id, ms.name, ms.hasAvatar, { vm.avatar(it) }, 40.dp, version = vm.avatarVersion) }
                        // Night 3: a one-to-one message straight from the member list, when you're connected — before,
                        // it was View profile ▸ Message (two screens) to reply to someone privately.
                        if (vm.isConnected(ms.id) && !vm.isSelf(ms.id)) {
                            SettingsRow(Icons.Outlined.ChatBubbleOutline, "Message ${firstOf(ms.name)}", onClick = { memberSheet = null; vm.open(Screen.Chat(ms.id)) })
                        }
                        SettingsRow(Icons.Outlined.Person, "View profile", onClick = { memberSheet = null; vm.open(Screen.Profile(ms.id)) })
                        if (g.isAdmin && ms.role != "admin") {
                            SettingsRow(Icons.Outlined.AdminPanelSettings, "Make admin", onClick = { memberSheet = null; vm.makeGroupAdmin(groupId, ms.id) })
                        }
                        if (g.isAdmin) {
                            SettingsRow(
                                Icons.Outlined.PersonRemove,
                                if (g.isCommunity) "Remove from community" else "Remove from group",
                                onClick = { memberSheet = null; confirmRemove = ms },
                                danger = true,
                            )
                        }
                    }
                }

                val cr = confirmRemove
                if (cr != null) {
                    ConfirmDialog(
                        title = "Remove ${firstOf(cr.name)}?",
                        body = "They'll stop getting messages from ${g.name}.",
                        confirmLabel = "Remove",
                        onConfirm = { vm.removeGroupMember(groupId, cr.id) },
                        onDismiss = { confirmRemove = null },
                    )
                }

                if (confirmLeave) {
                    ConfirmDialog(
                        title = "Leave ${g.name}?",
                        body = "You'll stop getting its messages. An admin can add you back.",
                        confirmLabel = "Leave",
                        onConfirm = { vm.leaveGroup(groupId) },
                        onDismiss = { confirmLeave = false },
                    )
                }
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }
}

// ---- group chat ---------------------------------------------------------------------------------------

@Composable
fun GroupChatScreen(vm: HeyViewModel, groupId: String) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    val context = LocalContext.current
    LaunchedEffect(groupId) { vm.loadGroup(groupId) } // members: names in the header, sender photos

    val g = vm.group(groupId)
    val myId = vm.me?.id
    val messages = vm.groupThreads[groupId]
    val list = vm.visibleGroup(messages.orEmpty())
    val members = vm.groupMembers[groupId].orEmpty()
    val isMuted = groupId in vm.muted
    var text by remember { mutableStateOf("") }
    var attach by remember { mutableStateOf(false) }
    var menu by remember { mutableStateOf(false) }
    var actionsFor by remember { mutableStateOf<GroupMessage?>(null) }
    var confirmDelete by remember { mutableStateOf<GroupMessage?>(null) }
    var report by remember { mutableStateOf<ReportTarget?>(null) }
    var serverSees by remember { mutableStateOf<GroupMessage?>(null) }
    var sheet by remember { mutableStateOf<ToolSheet?>(null) }
    var cancelScheduledId by remember { mutableStateOf<Long?>(null) }
    val listState = rememberLazyListState()
    val scope = rememberCoroutineScope()
    val ref = remember(groupId) { ChatRef(groupId = groupId) }
    val lockedOut = vm.lockedOut(ref.key)
    LaunchedEffect(groupId) { if (vm.placeLocks.containsKey(ref.key)) vm.checkPlaces() }
    val host = ChatToolHost(ref = ref, onViewOnce = null, sendText = { t, silent -> vm.sendGroupText(groupId, t, silent) })
    val notices = vm.chatNotices[ref.key].orEmpty()
    val slots = remember(list, notices) { slotGroupNotices(list, notices) }

    val photoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> if (uri != null) vm.sendGroupFromUri(groupId, uri, "image") }
    val videoPicker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri -> if (uri != null) vm.sendGroupFromUri(groupId, uri, "video") }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri -> if (uri != null) vm.sendGroupFromUri(groupId, uri, "file") }

    // header item + messages + bottom spacer -> scroll to the spacer
    // ---- Night 3 (mirrors AU3's Chat.kt): texts on their way out, the unread divider, following the end, "jump to latest" ----
    val outgoing = remember(groupId) { mutableStateListOf<GroupOutgoing>() }
    val shownOut = unsettledGroup(outgoing, list, myId, vm)
    LaunchedEffect(shownOut.size, outgoing.size) {
        // a pending text whose real message has arrived is done
        if (shownOut.size < outgoing.size) outgoing.retainAll(shownOut.toSet())
    }
    // Read before the thread loads (loading it marks the group read), as in the 1:1 chat.
    val initialUnread = remember(groupId) { g?.unread ?: 0 }
    var unreadStart by remember(groupId) { mutableStateOf<Long?>(null) }
    var unreadCount by remember(groupId) { mutableIntStateOf(0) }
    var didInitialScroll by remember(groupId) { mutableStateOf(false) }
    var newBelow by remember(groupId) { mutableIntStateOf(0) }
    val tracker = remember(groupId) { GroupEndTracker() }
    // item 0 = the encryption header; then the messages, the pending texts, the footer
    val endIndex = 1 + list.size + shownOut.size

    LaunchedEffect(listState) {
        snapshotFlow { listState.layoutInfo.let { (it.visibleItemsInfo.lastOrNull()?.index ?: -1) to it.totalItemsCount } }
            .collect { (last, total) ->
                // A change in length is the list growing under a still screen, not the person scrolling: ignore it.
                if (total == tracker.count) tracker.atEnd = last >= total - 2
                tracker.count = total
                if (tracker.atEnd && newBelow != 0) newBelow = 0
            }
    }
    LaunchedEffect(messages != null, list.lastOrNull()?.id, shownOut.size, notices.size) {
        if (messages == null) return@LaunchedEffect
        if (!didInitialScroll) {
            // First look: straight to the first unread message under its "N unread messages" line, or to the end.
            val start = groupUnreadStartOf(list, myId, initialUnread)
            unreadStart = start
            unreadCount = if (start != null) initialUnread else 0
            val at = if (start != null) list.indexOfFirst { it.id == start } else -1
            listState.scrollToItem(if (at >= 0) at else endIndex)
            tracker.seen = list.size
            tracker.outSeen = shownOut.size
            didInitialScroll = true
            return@LaunchedEffect
        }
        val added = if (list.size > tracker.seen) list.subList(tracker.seen, list.size) else emptyList()
        val sentNow = shownOut.size > tracker.outSeen || added.any { it.senderId != null && it.senderId == myId }
        tracker.seen = list.size
        tracker.outSeen = shownOut.size
        // Follow the end when I sent something or was already there; someone reading back stays put and the new
        // messages are counted on the "jump to latest" button instead.
        if (sentNow || tracker.atEnd) listState.animateScrollToItem(endIndex)
        else newBelow += added.count { it.kind != "system" && it.senderId != myId && !it.scheduled }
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
    fun sendOut(o: GroupOutgoing) {
        o.failed = false
        vm.sendGroupText(groupId, o.text) { o.failed = true; heyHaptics.perform(HeyHaptic.Reject) }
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
            if (sendIt && result != null && result.second >= 700) vm.sendGroupVoiceNote(groupId, result.first, result.second)
            else { result?.first?.delete(); if (sendIt) vm.showToast("Hold a little longer to record") }
        } else {
            val result = maskedRecorder.stop()
            if (sendIt && result != null && result.second >= 700) vm.sendMaskedVoiceNote(ref, result.first, result.second, recordingStyle)
            else { result?.first?.fill(0); if (sendIt) vm.showToast("Hold a little longer to record") }
        }
    }

    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        // Same words as the one-to-one chat: what is lost, and what still works.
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

    fun send() {
        val value = text.trim()
        if (value.isEmpty()) return
        // a slash command runs on this phone and is never sent (5.1 §4)
        if (runSlash(vm, host, value, { text = it }, { sheet = it })) return
        // Night 3 (as in the 1:1 chat): the text shows in the thread at once with a clock; if the send fails it stays
        // there, red, "Not sent · Tap to retry", with Edit/Copy/Delete on a long press. Still no outbox: nothing is
        // retried on its own, and nothing here is written to disk.
        val o = GroupOutgoing(System.nanoTime(), value, list.mapTo(HashSet()) { it.id }, clockTime(java.time.Instant.now().toString()))
        outgoing.add(o)
        sendOut(o)
        text = ""
    }

    val subtitle = when {
        g == null -> ""
        members.isEmpty() -> membersText(g.memberCount)
        else -> buildList {
            if (members.any { it.id == myId }) add("You")
            members.filter { it.id != myId }.sortedBy { it.name.lowercase() }.forEach { add(firstOf(it.name)) }
        }.joinToString(", ")
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Wallpaper)) {
        Column(Modifier.fillMaxSize().imePadding()) {
            // ---- top bar: Ink with the cipher strip behind, white name, muted member line ----
            Box(Modifier.fillMaxWidth().background(HeyColors.Ink)) {
                // Night 2: the cipher only in the gap after the name (BarCipher) — a "0 1" sat beside the ⋮ (walk 45).
                Row(
                    Modifier.fillMaxWidth().statusBarsPadding().heightIn(min = 64.dp).padding(horizontal = 4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, "Back", { vm.back() }, tint = HeyColors.Surface)
                    Row(
                        Modifier
                            .weight(1f)
                            .clip(RoundedCornerShape(12.dp))
                            .clickable(role = Role.Button, onClickLabel = if (g?.isCommunity == true) "Community info" else "Group info") { vm.open(Screen.GroupInfo(groupId)) }
                            .padding(horizontal = 4.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        if (g != null) GroupAvatar(vm, g, HeySpace.BarAvatar)
                        else Box(Modifier.size(HeySpace.BarAvatar).clip(RoundedCornerShape(11.dp)).background(HeyColors.InkSoft))
                        Column {
                            T(g?.name ?: "Group", size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Surface, maxLines = 1)
                            if (subtitle.isNotEmpty()) T(subtitle, size = 13.sp, color = HeyColors.OnDarkMuted, maxLines = 1)
                        }
                        BarCipher(Modifier.weight(1f))
                    }
                    Box {
                        IconBtn(Icons.Outlined.MoreVert, "More options", { menu = true }, tint = HeyColors.Surface)
                        DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                            DropdownMenuItem(
                                text = { T(if (g?.isCommunity == true) "Community info" else "Group info", size = 15.sp, color = HeyColors.Ink) },
                                onClick = { menu = false; vm.open(Screen.GroupInfo(groupId)) },
                            )
                            if (g != null && g.isMember) {
                                DropdownMenuItem(
                                    text = { T(if (isMuted) "Unmute" else "Mute", size = 15.sp, color = HeyColors.Ink) },
                                    onClick = { menu = false; vm.toggleMute(groupId) },
                                )
                                DropdownMenuItem(
                                    text = { T("Disappearing messages · ${disappearLabel(g.disappearingSeconds)}", size = 15.sp, color = HeyColors.Ink) },
                                    onClick = { menu = false; sheet = ToolSheet.Disappear },
                                )
                            }
                            DropdownMenuItem(
                                text = { T(if (vm.placeLocks.containsKey(ref.key)) "Location lock" else "Lock to this place", size = 15.sp, color = HeyColors.Ink) },
                                onClick = { menu = false; sheet = ToolSheet.Locate },
                            )
                            DropdownMenuItem(
                                text = { T("Clear chat", size = 15.sp, color = HeyColors.Danger) },
                                onClick = { menu = false; sheet = ToolSheet.Clear },
                            )
                        }
                    }
                }
            }

            // ---- location lock (5.1 §8) ----
            if (lockedOut) {
                Box(Modifier.weight(1f).fillMaxWidth()) { PlaceLockedView(vm) }
                Spacer(Modifier.navigationBarsPadding())
            } else {
            // ---- pinned message (5.1 §4) ----
            val pinId = g?.pinnedMessageId
            if (pinId != null) {
                val pinnedMsg = list.firstOrNull { it.id == pinId }
                PinBar(
                    text = when {
                        pinnedMsg == null -> "Pinned message"
                        pinnedMsg.deleted -> "Deleted message"
                        else -> vm.previewText(vm.openedOf(pinnedMsg), pinnedMsg.kind)
                    },
                    onOpen = {
                        val i = list.indexOfFirst { it.id == pinId }
                        if (i >= 0) scope.launch { listState.animateScrollToItem(i + 1) } else vm.showToast("The pinned message isn't loaded here")
                    },
                    onUnpin = { vm.unpin(ref) },
                )
            }

            // ---- messages ----
            Box(Modifier.weight(1f).fillMaxWidth()) {
            LazyColumn(state = listState, modifier = Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp)) {
                item(key = "top") {
                    // Night 2, as on iPhone: who the messages are encrypted for (N = the other members). Not "only you
                    // and…": group membership isn't signed yet (security N2-M5).
                    if (g != null) {
                        val n = if (members.isEmpty()) (g.memberCount - 1).coerceAtLeast(0) else members.count { it.id != myId }
                        Pill(if (n == 1) "End-to-end encrypted for the 1 member" else "End-to-end encrypted for the $n members", Modifier.padding(top = 4.dp, bottom = 4.dp))
                    }
                    when {
                        messages == null -> Pill("Loading…")
                        list.isEmpty() -> Pill("No messages yet")
                    }
                }
                itemsIndexed(list, key = { _, m -> m.id }) { i, m ->
                    val prev = list.getOrNull(i - 1)
                    val next = list.getOrNull(i + 1)
                    val day = dayLabel(m.createdAt)
                    val newDay = prev == null || dayLabel(prev.createdAt) != day
                    val mineHere = m.senderId != null && m.senderId == myId
                    // A run: one sender, one day; a system line or the unread line starts a new one.
                    val firstOfRun = newDay || prev == null || prev.kind == "system" || prev.senderId != m.senderId || m.id == unreadStart
                    val lastOfRun = when {
                        // my last message, with my pending texts right after it (today): they continue the run
                        next == null -> !(mineHere && shownOut.isNotEmpty() && day == "Today" && !m.scheduled)
                        else -> next.kind == "system" || next.senderId != m.senderId || dayLabel(next.createdAt) != day || next.id == unreadStart
                    }
                    Column(Modifier.fillMaxWidth().animateItem()) {
                        slots.before[m.id]?.forEach { NoticePill(it.text, danger = it.danger) }
                        if (newDay) Pill(day, Modifier.padding(top = 10.dp, bottom = 6.dp))
                        if (m.id == unreadStart) GroupUnreadDivider(unreadCount)
                        if (m.kind == "system") {
                            Pill(m.text.orEmpty(), Modifier.padding(vertical = 6.dp))
                        } else {
                            val mine = m.senderId != null && m.senderId == myId
                            val sender = members.firstOrNull { it.id == m.senderId }
                            GroupMessageRow(
                                vm = vm, m = m, groupId = groupId, mine = mine,
                                senderHasPhoto = sender?.hasAvatar == true,
                                firstOfRun = firstOfRun, lastOfRun = lastOfRun,
                                onLongPress = { actionsFor = m },
                                onCheckLink = { sheet = ToolSheet.Link(it) },
                                onSendNow = { vm.sendScheduledNow(ref, m.id) },
                                onCancelScheduled = { cancelScheduledId = m.id },
                            )
                        }
                    }
                }
                // Night 3: my texts on their way out (or failed), straight after the thread
                itemsIndexed(shownOut, key = { _, o -> "out-${o.key}" }) { i, o ->
                    val last = list.lastOrNull()
                    val joined = if (i > 0) true else last != null && last.kind != "system" && last.senderId != null && last.senderId == myId &&
                        !last.scheduled && dayLabel(last.createdAt) == "Today"
                    GroupOutgoingBubble(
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
                        modifier = Modifier.animateItem().padding(top = if (joined) 2.dp else 6.dp),
                    )
                }
                item(key = "bottom") {
                    Column(Modifier.fillMaxWidth()) {
                        slots.after.forEach { NoticePill(it.text, danger = it.danger) }
                        Spacer(Modifier.height(6.dp))
                    }
                }
            }
            // Night 3: "jump to latest", once the newest messages are off screen, with how many arrived meanwhile.
            val jump by animateFloatAsState(if (showJump && didInitialScroll) 1f else 0f, tween(180), label = "jump")
            if (jump > 0f) {
                GroupJumpToLatest(
                    count = newBelow,
                    onClick = {
                        newBelow = 0
                        scope.launch {
                            // far away: jump most of the way first, so the animation is a short glide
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

            // ---- composer / notices ----
            when {
                g == null -> Spacer(Modifier.navigationBarsPadding())
                !g.isMember -> Row(
                    Modifier.fillMaxWidth().background(HeyColors.Surface).navigationBarsPadding().padding(start = HeySpace.Gutter, end = 12.dp, top = 10.dp, bottom = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    T("Join this group to send messages", Modifier.weight(1f), size = HeyType.Secondary, color = HeyColors.Slate)
                    // joinGroup opens the chat itself, so step off this copy first.
                    HeyButton("Join", onClick = { vm.back(); vm.joinGroup(groupId) }, small = true)
                }
                g.isCommunity && !g.isAdmin -> Box(
                    Modifier.fillMaxWidth().background(HeyColors.Surface).navigationBarsPadding().padding(horizontal = HeySpace.Gutter, vertical = 16.dp),
                    contentAlignment = Alignment.Center,
                ) { T("Only admins can post announcements", size = HeyType.Secondary, color = HeyColors.Slate, align = TextAlign.Center) }
                else -> Column(Modifier.fillMaxWidth().background(HeyColors.Surface).navigationBarsPadding()) {
                    val filter = slashFilter(text)
                    if (filter != null && !recording) {
                        SlashPalette(filter) { c -> pickSlash(vm, host, c, { text = it }, { sheet = it }) }
                    }
                    val sendingWhat = vm.sending
                    if (sendingWhat != null) {
                        T("Sending $sendingWhat…", Modifier.fillMaxWidth().padding(top = 8.dp), size = 13.sp, color = HeyColors.Cobalt, align = TextAlign.Center)
                    } else {
                        val others = if (members.isEmpty()) (g.memberCount - 1).coerceAtLeast(0) else members.count { it.id != myId }
                        Row(
                            Modifier.fillMaxWidth().padding(start = 20.dp, end = 20.dp, top = 8.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            Icon(Icons.Outlined.Lock, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(12.dp))
                            T(
                                // Security N2-M5: membership isn't signed yet, so don't promise "only you and…" — say who it is encrypted for.
                                if (others == 1) "Encrypted for the 1 member" else "Encrypted for the $others members",
                                size = HeyType.Caption, color = HeyColors.Slate, maxLines = 1,
                            )
                        }
                    }
                    Row(
                        Modifier.fillMaxWidth().padding(start = 10.dp, end = 8.dp, top = 8.dp, bottom = 8.dp),
                        verticalAlignment = Alignment.Bottom,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        if (recording) {
                            IconBtn(Icons.Outlined.Close, "Cancel recording", { stopRecording(false) }, tint = HeyColors.Danger)
                            Row(
                                Modifier.weight(1f).height(48.dp).clip(RoundedCornerShape(24.dp)).background(HeyColors.Ground).padding(horizontal = 16.dp),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(10.dp),
                            ) {
                                Box(Modifier.size(10.dp).clip(CircleShape).background(HeyColors.Danger))
                                T("Recording ${durationText(recordMs)}", size = 15.sp, weight = FontWeight.Medium, color = HeyColors.Ink)
                                if (recordingStyle != VoiceStyle.OFF) {
                                    Spacer(Modifier.weight(1f))
                                    Icon(Icons.Outlined.TheaterComedy, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(14.dp))
                                    T(recordingStyle.label, size = HeyType.Caption, color = HeyColors.Slate)
                                }
                            }
                            RoundButton(Icons.AutoMirrored.Outlined.Send, "Send voice note") { stopRecording(true) }
                        } else {
                            Row(
                                Modifier.weight(1f).heightIn(min = 48.dp).clip(RoundedCornerShape(24.dp)).background(HeyColors.Ground).padding(start = 16.dp, end = 4.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Box(Modifier.weight(1f).padding(vertical = 13.dp)) {
                                    if (text.isEmpty()) T("Message", size = HeyType.Body, color = HeyColors.Slate, maxLines = 1) // Slate on Ground: 5.41:1 (SlateLight was 4.34:1, A6)
                                    BasicTextField(
                                        value = text,
                                        onValueChange = { text = it.take(8000) },
                                        textStyle = InputText,
                                        maxLines = 5,
                                        cursorBrush = SolidColor(HeyColors.Cobalt),
                                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                                        modifier = Modifier.fillMaxWidth().semantics { contentDescription = "Message" },
                                    )
                                }
                                IconBtn(Icons.Outlined.AttachFile, "Attach", { attach = true }, tint = HeyColors.Slate, size = 40.dp)
                            }
                            if (text.isBlank()) {
                                // long-press the mic → voice style (5.1 §2)
                                HoldButton(
                                    Icons.Outlined.Mic,
                                    if (vm.voiceStyle == VoiceStyle.OFF) "Record a voice note" else "Record a voice note, voice mask ${vm.voiceStyle.label}",
                                    "Choose a voice style",
                                    onTap = { startRecording() },
                                    onHold = { sheet = ToolSheet.Mask },
                                )
                            } else {
                                // long-press send → send later (5.1 §7)
                                HoldButton(
                                    Icons.AutoMirrored.Outlined.Send, "Send", "Send later",
                                    onTap = { send() },
                                    // Night 3 (AU3): the words stay in the composer until the message is really scheduled (onScheduled below);
                                    // cancelling the sheet used to lose them.
                                    onHold = { sheet = ToolSheet.Schedule(if (text.trim().startsWith("/")) "" else text.trim()) },
                                )
                            }
                        }
                    }
                }
            }
            } // not location-locked
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding().padding(bottom = 84.dp))
    }

    ChatToolSheets(
        vm, host, sheet, show = { sheet = it }, close = { sheet = null },
        onScheduled = { if ((sheet as? ToolSheet.Schedule)?.text?.isNotEmpty() == true) text = "" },
    )
    val cancelId = cancelScheduledId
    if (cancelId != null) ScheduledCancelDialog(vm, ref, cancelId, onDismiss = { cancelScheduledId = null })

    // ---- sheets & dialogs ----
    if (attach) {
        HeySheet(onDismiss = { attach = false }) {
            Row(Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp), horizontalArrangement = Arrangement.SpaceEvenly) {
                SheetAction(Icons.Outlined.Image, "Photo", HeyColors.Cobalt, {
                    attach = false
                    photoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                }, Modifier.width(88.dp))
                SheetAction(Icons.Outlined.Videocam, "Video", Color(0xFF7A2E8C), {
                    attach = false
                    videoPicker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.VideoOnly))
                }, Modifier.width(88.dp))
                SheetAction(Icons.Outlined.Description, "Document", HeyColors.Success, {
                    attach = false
                    filePicker.launch(arrayOf("*/*"))
                }, Modifier.width(88.dp))
            }
        }
    }

    val act = actionsFor
    if (act != null) {
        val mine = act.senderId != null && act.senderId == myId
        val actText = (vm.openedOf(act) as? Opened.Ok)?.plain?.text
        HeySheet(onDismiss = { actionsFor = null }) {
            if (!act.deleted && act.kind == "text" && !actText.isNullOrEmpty()) {
                SettingsRow(Icons.Outlined.ContentCopy, "Copy", onClick = {
                    actionsFor = null
                    vm.copySensitive(actText) // Night 3 (SEC): kept out of keyboard clipboard suggestions, as in the 1:1 chat
                    vm.showToast("Copied")
                })
            }
            if (!act.deleted && !act.scheduled && act.kind != "system") {
                val isPinned = g?.pinnedMessageId == act.id
                SettingsRow(Icons.Outlined.PushPin, if (isPinned) "Unpin" else "Pin", onClick = {
                    actionsFor = null
                    if (isPinned) vm.unpin(ref) else vm.pinMessage(ref, act.id)
                })
            }
            if (act.kind != "system") {
                SettingsRow(Icons.Outlined.Lock, "What the server sees", onClick = { actionsFor = null; serverSees = act })
            }
            // Night 2: Report (Play UGC policy) — someone else's message, as on iPhone. Sent with this group's id.
            val sid = act.senderId
            if (!mine && sid != null && !act.deleted && act.kind != "system") {
                SettingsRow(Icons.Outlined.Flag, "Report…", onClick = {
                    actionsFor = null
                    report = ReportTarget(sid, act.senderName, groupId = groupId, selected = act.id)
                })
            }
            if (!act.deleted && !act.scheduled && act.kind != "system" && (mine || g?.isAdmin == true)) {
                SettingsRow(Icons.Outlined.Delete, "Delete for everyone", onClick = { actionsFor = null; confirmDelete = act }, danger = true)
            }
        }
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
    report?.let { t -> ReportSheet(vm, t, onDismiss = { report = null }) }

    val del = confirmDelete
    if (del != null) {
        ConfirmDialog(
            title = "Delete for everyone?",
            body = "This message will be removed for everyone in the group.",
            confirmLabel = "Delete",
            onConfirm = { vm.deleteGroupMessage(groupId, del.id) },
            onDismiss = { confirmDelete = null },
        )
    }
}

// ---- Night 3: pending texts, unread line, jump to latest (mirrors AU3's Chat.kt; names differ so the JVM classes don't clash) ----

/**
 * One of my texts on its way out to the group, shown at once in the thread. It leaves when the real message arrives;
 * if the send fails it stays, red, with Retry. Lives only on this screen (Hey has no outbox; nothing is written to disk).
 */
private class GroupOutgoing(val key: Long, val text: String, val before: Set<Long>, val time: String) {
    var failed by mutableStateOf(false)
}

/** The [outgoing] texts not yet matched, one to one, by a message of mine in [messages] that wasn't there before. */
private fun unsettledGroup(outgoing: List<GroupOutgoing>, messages: List<GroupMessage>, myId: String?, vm: HeyViewModel): List<GroupOutgoing> {
    if (outgoing.isEmpty()) return emptyList()
    val used = HashSet<Long>()
    return outgoing.filter { o ->
        if (o.failed) return@filter true
        val hit = messages.lastOrNull { m ->
            m.id !in used && m.id !in o.before && m.senderId != null && m.senderId == myId &&
                (vm.openedOf(m) as? Opened.Ok)?.plain?.text == o.text
        }
        if (hit != null) used += hit.id
        hit == null
    }
}

/** The first of the [n] newest messages from other members — where "N unread messages" goes. */
private fun groupUnreadStartOf(list: List<GroupMessage>, myId: String?, n: Int): Long? {
    if (n <= 0) return null
    val incoming = list.filter { it.kind != "system" && it.senderId != myId && !it.scheduled }
    if (incoming.isEmpty()) return null
    return incoming[maxOf(0, incoming.size - n)].id
}

/** Scroll bookkeeping kept out of Compose state on purpose: writing it redraws nothing. */
private class GroupEndTracker {
    var atEnd = true
    var count = -1
    var seen = 0
    var outSeen = 0
}

/** "3 unread messages" above the first message that arrived since the group was last open (same look as Chat.kt). */
@Composable
private fun GroupUnreadDivider(count: Int) {
    if (count <= 0) return
    Box(Modifier.fillMaxWidth().padding(top = 10.dp, bottom = 8.dp), contentAlignment = Alignment.Center) {
        T(
            if (count == 1) "1 unread message" else "$count unread messages",
            Modifier.fillMaxWidth().background(HeyColors.Surface.copy(alpha = 0.85f)).padding(vertical = 6.dp),
            size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Cobalt, align = TextAlign.Center, maxLines = 1,
        )
    }
}

/** The round "jump to latest" button over the bottom of the thread, with the new-message count on it. */
@Composable
private fun GroupJumpToLatest(count: Int, onClick: () -> Unit, modifier: Modifier = Modifier) {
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

/** My pending (clock) or failed (red, "Not sent · Tap to retry") text. Failed: tap = retry; long press = Retry, Edit, Copy, Delete. */
@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun GroupOutgoingBubble(
    o: GroupOutgoing,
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
    val shape = RoundedCornerShape(topStart = 18.dp, topEnd = if (joinedAbove) 6.dp else 18.dp, bottomEnd = if (tail) 4.dp else 6.dp, bottomStart = 18.dp)
    Column(modifier.fillMaxWidth().padding(start = 48.dp), horizontalAlignment = Alignment.End) {
        Box {
            Box(
                Modifier
                    .widthIn(max = 300.dp)
                    .clip(shape)
                    .background(HeyColors.Ink)
                    .then(
                        if (failed) Modifier.combinedClickable(
                            onClickLabel = "Retry", role = Role.Button, onClick = onRetry,
                            onLongClickLabel = "More actions", onLongClick = { menu = true },
                        )
                        else Modifier.semantics(mergeDescendants = true) {},
                    ),
            ) {
                Column(Modifier.padding(start = 12.dp, end = 10.dp, top = 7.dp, bottom = 6.dp)) {
                    T(o.text, size = 16.sp, lineHeight = 22.sp, color = Color.White)
                    Row(
                        Modifier.align(Alignment.End).padding(start = 12.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(3.dp),
                    ) {
                        T(o.time, size = 12.sp, color = Color.White.copy(alpha = 0.7f), maxLines = 1)
                        if (failed) Icon(Icons.Outlined.ErrorOutline, contentDescription = "Not sent", tint = HeyColors.Alert, modifier = Modifier.size(15.dp))
                        else Icon(Icons.Outlined.Schedule, contentDescription = "Waiting to go", tint = Color.White.copy(alpha = 0.7f), modifier = Modifier.size(13.dp))
                    }
                }
            }
            DropdownMenu(expanded = menu && failed, onDismissRequest = { menu = false }) {
                DropdownMenuItem(text = { T("Retry") }, leadingIcon = { Icon(Icons.Outlined.Refresh, contentDescription = null, tint = HeyColors.Slate) }, onClick = { menu = false; onRetry() })
                DropdownMenuItem(text = { T("Edit") }, leadingIcon = { Icon(Icons.Outlined.Edit, contentDescription = null, tint = HeyColors.Slate) }, onClick = { menu = false; onEdit() })
                DropdownMenuItem(text = { T("Copy") }, leadingIcon = { Icon(Icons.Outlined.ContentCopy, contentDescription = null, tint = HeyColors.Slate) }, onClick = { menu = false; onCopy() })
                DropdownMenuItem(text = { T("Delete", color = HeyColors.Danger) }, leadingIcon = { Icon(Icons.Outlined.Delete, contentDescription = null, tint = HeyColors.Danger) }, onClick = { menu = false; onDiscard() })
            }
        }
        if (failed) {
            Row(Modifier.padding(top = 4.dp, end = 2.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                Icon(Icons.Outlined.ErrorOutline, contentDescription = null, tint = HeyColors.Danger, modifier = Modifier.size(14.dp))
                // Danger on Wallpaper: 5.7:1
                T("Not sent · Tap to retry", size = HeyType.Caption, weight = FontWeight.Medium, color = HeyColors.Danger, maxLines = 1)
            }
        }
    }
}

/** 48 dp Ink circle used for mic / send in the composer. */
@Composable
private fun RoundButton(icon: ImageVector, label: String, onClick: () -> Unit) {
    Box(
        Modifier
            .size(48.dp)
            .clip(CircleShape)
            .background(HeyColors.Ink)
            .clickable(role = Role.Button, onClick = onClick)
            .semantics { contentDescription = label },
        contentAlignment = Alignment.Center,
    ) { Icon(icon, contentDescription = null, tint = Color.White, modifier = Modifier.size(22.dp)) }
}

/** Small centered pill on the wallpaper: day separators and system messages. */
@Composable
private fun Pill(text: String, modifier: Modifier = Modifier) {
    Box(modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
        Box(Modifier.widthIn(max = 300.dp).clip(RoundedCornerShape(8.dp)).background(HeyColors.Surface).padding(horizontal = 10.dp, vertical = 5.dp)) {
            T(text, size = HeyType.Caption, weight = FontWeight.Medium, color = HeyColors.Slate, align = TextAlign.Center)
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun GroupMessageRow(
    vm: HeyViewModel,
    m: GroupMessage,
    groupId: String,
    mine: Boolean,
    senderHasPhoto: Boolean,
    firstOfRun: Boolean,
    lastOfRun: Boolean,
    onLongPress: () -> Unit,
    onCheckLink: (String) -> Unit,
    onSendNow: () -> Unit,
    onCancelScheduled: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    val isFile = !m.deleted && m.kind in listOf("file", "video", "audio")
    val opened = vm.openedOf(m)
    val plain = (opened as? Opened.Ok)?.plain

    fun openFile() {
        val id = m.attachmentId ?: return
        if (busy) return
        busy = true
        scope.launch {
            try {
                val file = vm.downloadGroupFile(groupId, m)
                val uri = FileProvider.getUriForFile(context, context.packageName + ".files", file)
                // Night 5 (N5-B3-2): opened as what its NAME says it is, not as the sender's own "mime" (media/ReceivedFile.kt).
                val type = co.peacehaven.hey.media.ReceivedFile.openType(context.contentResolver.getType(uri), plain?.mime, m.kind)
                val intent = Intent(Intent.ACTION_VIEW).setDataAndType(uri, type).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                context.startActivity(Intent.createChooser(intent, "Open with"))
            } catch (e: Exception) {
                vm.showToast("Couldn't open this file")
            } finally {
                busy = false
            }
        }
    }

    // Night 3: the same shape as the 1:1 chat (Chat.kt bubbleShape, AU3) — inside a run from one person the sender's
    // side is 6 dp where bubbles meet, 4 dp on the last (the tail), so a run reads as one block from one person.
    val corner = 18.dp
    val top = if (firstOfRun) corner else 6.dp
    val tail = if (lastOfRun) 4.dp else 6.dp
    val shape = if (mine) RoundedCornerShape(topStart = corner, topEnd = top, bottomEnd = tail, bottomStart = corner)
    else RoundedCornerShape(topStart = top, topEnd = corner, bottomEnd = corner, bottomStart = tail)
    val bg = if (mine) HeyColors.Ink else HeyColors.Surface
    val fg = if (mine) Color.White else HeyColors.Ink
    val subtle = if (mine) Color.White.copy(alpha = 0.7f) else HeyColors.Slate
    val timeColor = if (mine) Color.White.copy(alpha = 0.7f) else HeyColors.SlateLight
    // scheduled (5.1 §7): when it goes instead of when it was made
    val time = if (m.scheduled) "Scheduled · ${scheduleLabel(m.deliverAt)}" else clockTime(m.createdAt)
    val timer = m.expiresAt != null
    val showName = !mine && firstOfRun

    Row(
        Modifier.fillMaxWidth().padding(top = if (firstOfRun) 6.dp else 2.dp),
        horizontalArrangement = if (mine) Arrangement.End else Arrangement.Start,
        verticalAlignment = Alignment.Bottom,
    ) {
        if (!mine) {
            Box(Modifier.width(28.dp)) {
                val sid = m.senderId
                if (lastOfRun && sid != null) AvatarImage(sid, m.senderName, senderHasPhoto, { vm.avatar(it) }, 28.dp, version = vm.avatarVersion)
            }
            Spacer(Modifier.width(6.dp))
        } else {
            Spacer(Modifier.width(48.dp))
        }
        Box(
            Modifier
                .widthIn(max = 300.dp) // Chat.kt MaxBubble
                .clip(shape)
                .background(bg)
                .then(
                    // Night 2 (A9): only a file, video or voice note opens on a tap. Every other bubble was announced
                    // as a button whose tap did nothing; it now offers the long press alone.
                    if (isFile) Modifier.combinedClickable(
                        role = Role.Button,
                        onClickLabel = when (m.kind) { "video" -> "Play video"; "audio" -> "Play voice note"; else -> "Open file" },
                        onClick = { openFile() },
                        onLongClick = onLongPress,
                    )
                    else Modifier.longPressOnly("Message actions", onLongPress)
                ),
        ) {
            // My Ink bubbles (text, voice, file, video cards — not photos) carry the quiet cipher environment.
            if (mine && !m.deleted && m.kind != "image") CipherField(Modifier.matchParentSize(), preset = CipherPreset.Mini)
            Column(Modifier.padding(if (m.kind == "image" && !m.deleted) 3.dp else 0.dp)) {
                if (showName) {
                    T(
                        m.senderName.ifBlank { "Someone" },
                        Modifier.padding(start = if (m.kind == "image" && !m.deleted) 9.dp else 12.dp, end = 12.dp, top = if (m.kind == "image" && !m.deleted) 4.dp else 7.dp, bottom = if (m.kind == "image" && !m.deleted) 4.dp else 0.dp),
                        size = 13.sp, weight = FontWeight.SemiBold, color = senderColor(m.senderId), maxLines = 1,
                    )
                }
                when {
                    m.deleted -> TextWithTime(
                        if (mine) "You deleted this message" else "This message was deleted",
                        time, subtle, timeColor, topPad = if (showName) 2.dp else 7.dp,
                    )
                    m.kind == "image" -> Column {
                        Box {
                            RemoteImage(m.attachmentId, load = { vm.groupImage(groupId, m) }, modifier = Modifier.size(240.dp, 280.dp).clip(RoundedCornerShape(15.dp)))
                            Box(
                                Modifier.align(Alignment.BottomEnd).padding(6.dp).clip(RoundedCornerShape(8.dp)).background(Color.Black.copy(alpha = 0.45f)).padding(horizontal = 6.dp, vertical = 2.dp),
                            ) { TimeLabel(time, Color.White, timer) }
                        }
                        val caption = plain?.text
                        if (!caption.isNullOrBlank()) {
                            T(caption, Modifier.padding(start = 9.dp, end = 9.dp, top = 6.dp), size = 15.sp, lineHeight = 20.sp, color = fg)
                            val links = remember(caption) { LinkAnalyser.findLinks(caption) }
                            LinkChips(links, onDark = mine, onCheck = onCheckLink, modifier = Modifier.padding(start = 9.dp, end = 9.dp, top = 6.dp, bottom = 4.dp))
                        }
                    }
                    isFile -> Column(Modifier.width(250.dp).padding(start = 10.dp, end = 10.dp, top = if (showName) 6.dp else 10.dp, bottom = 6.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                            Box(
                                Modifier.size(40.dp).clip(RoundedCornerShape(10.dp)).background(if (mine) Color.White.copy(alpha = 0.15f) else HeyColors.CobaltSoft),
                                contentAlignment = Alignment.Center,
                            ) {
                                Icon(
                                    when (m.kind) { "video" -> Icons.Outlined.Videocam; "audio" -> Icons.Outlined.PlayArrow; else -> Icons.AutoMirrored.Outlined.InsertDriveFile },
                                    contentDescription = null,
                                    tint = if (mine) Color.White else HeyColors.Cobalt,
                                    modifier = Modifier.size(22.dp),
                                )
                            }
                            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                T(
                                    when {
                                        opened != null && opened !is Opened.Ok -> vm.previewText(opened, m.kind)
                                        m.kind == "audio" -> "Voice note"
                                        m.kind == "video" -> co.peacehaven.hey.media.ReceivedFile.displayName(plain?.name) ?: "Video"
                                        else -> co.peacehaven.hey.media.ReceivedFile.displayName(plain?.name) ?: "File"
                                    },
                                    size = 14.sp, weight = FontWeight.SemiBold, color = fg, maxLines = 2,
                                )
                                val ms = plain?.durationMs ?: 0L
                                val bytes = plain?.size ?: 0L
                                val meta = if (busy) "Opening…" else listOf(
                                    if (ms > 0) durationText(ms) else "",
                                    if (bytes > 0) sizeText(bytes) else "",
                                ).filter { it.isNotBlank() }.joinToString(" · ")
                                if (meta.isNotEmpty()) T(meta, size = 12.sp, color = subtle, maxLines = 1)
                                // recorded with a voice style (5.1 §2)
                                val voice = plain?.voice
                                if (m.kind == "audio" && voice != null) {
                                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                                        Icon(Icons.Outlined.TheaterComedy, contentDescription = "Voice mask", tint = subtle, modifier = Modifier.size(13.dp))
                                        T(voiceLabel(voice), size = 12.sp, color = subtle, maxLines = 1)
                                    }
                                }
                            }
                        }
                        val caption = plain?.text
                        if (!caption.isNullOrBlank()) {
                            val links = remember(caption) { LinkAnalyser.findLinks(caption) }
                            LinkChips(links, onDark = mine, onCheck = onCheckLink, modifier = Modifier.padding(top = 6.dp))
                        }
                        Box(Modifier.align(Alignment.End).padding(top = 2.dp)) { TimeLabel(time, timeColor, timer) }
                    }
                    else -> {
                        val body = when (opened) {
                            is Opened.Ok -> opened.plain.text.orEmpty()
                            null -> "…"
                            else -> vm.previewText(opened, m.kind)
                        }
                        val links = remember(body, opened is Opened.Ok) { if (opened is Opened.Ok) LinkAnalyser.findLinks(body) else emptyList() }
                        TextWithTime(
                            body, time, if (opened == null || opened is Opened.Ok) fg else subtle, timeColor, topPad = if (showName) 2.dp else 7.dp,
                            timer = timer, links = links, linkColor = if (mine) HeyColors.Blue100 else HeyColors.Cobalt,
                        )
                        if (links.isNotEmpty()) {
                            LinkChips(links, onDark = mine, onCheck = onCheckLink, modifier = Modifier.padding(start = 12.dp, end = 10.dp, bottom = 8.dp))
                        }
                    }
                }
            }
        }
        if (!mine) Spacer(Modifier.width(48.dp))
    }
    if (m.scheduled && mine && !m.deleted) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            ScheduledActions(m.deliverAt, onSendNow = onSendNow, onCancel = onCancelScheduled)
        }
    }
}

/** A bubble's time, with the disappearing timer before it when the message has one (5.1 §1). */
@Composable
private fun TimeLabel(time: String, color: Color, timer: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        if (timer) Icon(Icons.Outlined.Timer, contentDescription = "Disappears", tint = color, modifier = Modifier.size(11.dp))
        T(time, size = 12.sp, color = color)
    }
}

/**
 * Bubble text with the time tucked into the bottom-right corner, WhatsApp style:
 * an invisible copy of the time reserves room at the end of the last line, the visible one sits on top of it.
 */
@Composable
private fun TextWithTime(
    body: String,
    time: String,
    color: Color,
    timeColor: Color,
    topPad: Dp,
    timer: Boolean = false,
    links: List<co.peacehaven.hey.links.LinkSpan> = emptyList(),
    linkColor: Color = HeyColors.Cobalt,
) {
    Box(Modifier.padding(start = 12.dp, end = 10.dp, top = topPad, bottom = 6.dp)) {
        Text(
            text = buildAnnotatedString {
                append(linkified(body, links, linkColor))
                // invisible copy of the time (plus room for the timer icon) so the last line never runs under it
                withStyle(SpanStyle(color = Color.Transparent, fontSize = 12.sp)) { append(if (timer) "   $time" else "  $time") }
            },
            color = color,
            fontSize = 16.sp,
            lineHeight = 22.sp,
            fontFamily = Body,
        )
        Box(Modifier.align(Alignment.BottomEnd)) { TimeLabel(time, timeColor, timer) }
    }
}
