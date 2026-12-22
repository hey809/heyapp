package co.peacehaven.hey.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.VolumeOff
import androidx.compose.material.icons.automirrored.outlined.VolumeUp
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Done
import androidx.compose.material.icons.outlined.DoneAll
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.GroupAdd
import androidx.compose.material.icons.outlined.Groups
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.PersonSearch
import androidx.compose.material.icons.outlined.PushPin
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.SearchOff
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.SwipeToDismissBox
import androidx.compose.material3.SwipeToDismissBoxValue
import androidx.compose.material3.rememberSwipeToDismissBoxState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.CustomAccessibilityAction
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.customActions
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.Tab
import co.peacehaven.hey.net.Contact
import co.peacehaven.hey.net.Conversation
import co.peacehaven.hey.net.Message
import co.peacehaven.hey.net.shortTime
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.ChoiceChip
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.Fab
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ListBottomPadding
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.MainMenuButton
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.SearchField
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.SkeletonList
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.TabTopBar
import co.peacehaven.hey.ui.UnreadBadge
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.verify.ViewOnceFlag

/** One-line preview of a chat's last message, from the text this phone decrypted (never from the server). */
fun previewFor(vm: HeyViewModel, m: Message?, myId: String?): String {
    if (m == null) return "Connected. Say hey!"
    val other = if (m.senderId == myId) m.recipientId else m.senderId
    if (vm.clearedBefore("u:$other", m.createdAt)) return "" // cleared on this phone (/clear)
    val who = if (m.senderId == myId) "You: " else ""
    if (m.deleted) return who + "Message deleted"
    if (m.kind == "viewonce") {
        // 7.3 §B: a destroyed photo says WHY, in the same words on both apps. A flag this version doesn't know
        // still says the photo closed (it is never called a camera).
        val closed = ViewOnceFlag.chatPreview(m.flag)
        return who + (closed ?: if (m.opened) "Photo · opened" else "Photo · view once")
    }
    return who + vm.previewText(vm.openedOf(m), m.kind)
}

@Composable
fun ChatsScreen(vm: HeyViewModel) {
    var searching by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }
    var unreadOnly by remember { mutableStateOf(false) }
    var actionsFor by remember { mutableStateOf<Contact?>(null) }
    var newChatOpen by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()

    val myId = vm.me?.id
    val all = vm.orderedConversations
    val q = query.trim()
    // Night 3: search finds a chat by its last message too (the preview this phone decrypted), not only by name.
    val list = all.filter { conv ->
        (!unreadOnly || conv.unread > 0) &&
            (q.isEmpty() || displayName(vm, conv.contact).contains(q, ignoreCase = true) ||
                previewFor(vm, conv.lastMessage, if (vm.isSelf(conv.contact.id)) null else myId).contains(q, ignoreCase = true))
    }
    val unreadChats = all.count { it.unread > 0 }

    BackHandler(enabled = searching) { searching = false; query = "" }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            TabTopBar("Hey") {
                IconBtn(
                    if (searching) Icons.Outlined.Close else Icons.Outlined.Search,
                    if (searching) "Close search" else "Search chats",
                    {
                        if (searching) query = ""
                        searching = !searching
                    },
                    tint = HeyColors.Surface,
                )
                MainMenuButton(vm)
            }
            if (searching) {
                SearchField(
                    value = query,
                    onChange = { query = it },
                    placeholder = "Search names and messages",
                    // top: 8 dp clear of the Ink bar (it sat flush against it, as People's did — 21-find-people.png)
                    modifier = Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 8.dp, bottom = 4.dp),
                    autoFocus = true,
                )
            }
            if (!vm.live) {
                T(
                    "Connecting…",
                    Modifier
                        .fillMaxWidth()
                        .background(HeyColors.Ground)
                        .padding(horizontal = HeySpace.Gutter, vertical = 6.dp)
                        .semantics { liveRegion = LiveRegionMode.Polite },
                    size = HeyType.Caption,
                    color = HeyColors.Slate,
                    maxLines = 1,
                )
            }
            if (all.isNotEmpty()) {
                Row(
                    // Each pill reserves a 48 dp touch height of its own (ChoiceChip), so the row needs no vertical
                    // padding to stay the 48 dp it was.
                    Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    ChoiceChip("All", selected = !unreadOnly, onClick = { unreadOnly = false })
                    // Night 3: AU1's ChoiceChip; "Unread" shows how many chats it holds, so it says whether it's worth a tap
                    ChoiceChip("Unread", selected = unreadOnly, onClick = { unreadOnly = true }, count = unreadChats)
                }
            }

            LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = listState, contentPadding = ListBottomPadding) {
                when {
                    all.isEmpty() && vm.loaded -> item {
                        EmptyState(
                            Icons.Outlined.ChatBubbleOutline,
                            "No chats yet",
                            // Night 3: says what to do, not only what will happen
                            "Find someone you know and send a request. Your chat with them appears here once they accept.",
                            "Find people",
                            { vm.tab = Tab.PEOPLE },
                        )
                    }
                    // Still loading. This used to draw nothing at all, which on a fresh sign-in is a blank white
                    // screen — the very first thing a new user sees after handing over a face and an ID photo.
                    // `Loading()` is no use here: it is fillMaxSize, and inside a LazyColumn item the height is
                    // unbounded, so it would measure to nothing. Hence a plain row with its own height.
                    // Night 3: AU1's skeleton rows (the same 72 dp rows as the chats), so nothing jumps when they arrive.
                    all.isEmpty() -> item { SkeletonList(label = "Loading your chats…") }
                    list.isEmpty() && q.isNotEmpty() -> item {
                        EmptyState(
                            Icons.Outlined.SearchOff, "No results",
                            if (unreadOnly) "No unread chats match “$q”." else "No names or last messages match “$q”.",
                            if (unreadOnly) "Search all chats" else null,
                            if (unreadOnly) ({ unreadOnly = false }) else null,
                        )
                    }
                    list.isEmpty() -> item {
                        EmptyState(Icons.Outlined.DoneAll, "No unread chats", "You're all caught up.", "Show all chats", { unreadOnly = false })
                    }
                    else -> items(list, key = { it.contact.id }) { conv ->
                        // Night 3 (as on iPhone): swipe right to pin, left to mute; the row glides to its new place.
                        SwipeChatRow(vm, conv, Modifier.animateItem()) {
                            ChatRow(vm, conv, myId, onLongPress = { actionsFor = conv.contact })
                        }
                    }
                }
            }
        }

        // Night 3: an extended FAB with its words ("New chat"), folded to the pencil once the list scrolls.
        Fab(
            Icons.Outlined.Edit, "New chat", { newChatOpen = true }, Modifier.align(Alignment.BottomEnd),
            text = "New chat", expanded = listState.firstVisibleItemIndex == 0,
        )
    }

    val target = actionsFor
    if (target != null) {
        ChatActionsSheet(vm, target, onDismiss = { actionsFor = null })
    }
    if (newChatOpen) {
        NewChatSheet(vm, onDismiss = { newChatOpen = false })
    }
}

private fun displayName(vm: HeyViewModel, c: Contact): String = if (vm.isSelf(c.id)) "You" else c.name

@Composable
private fun ChatAvatar(vm: HeyViewModel, c: Contact, size: Dp, showOnline: Boolean) {
    val self = vm.isSelf(c.id)
    val me = vm.me
    AvatarImage(
        c.id,
        c.name,
        if (self && me != null) me.hasAvatar else c.hasAvatar,
        { vm.avatar(it) },
        size,
        online = showOnline && !self && vm.isOnline(c),
        version = vm.avatarVersion, // Day 4 (D3): a contact's changed photo shows at once, not only yours
    )
}

@Composable
private fun ChatRow(vm: HeyViewModel, conv: Conversation, myId: String?, onLongPress: () -> Unit) {
    val c = conv.contact
    val self = vm.isSelf(c.id)
    val last = conv.lastMessage
    val unread = conv.unread
    val isTyping = !self && vm.typing[c.id] == true
    // 7.3 §B: the red subtitle for a view-once photo that was destroyed — whichever check destroyed it.
    val destroyedBy = last?.takeIf { !it.deleted && it.kind == "viewonce" }?.let { ViewOnceFlag.of(it.flag) }
    val isPinned = c.id in vm.pinned
    val isMuted = c.id in vm.muted

    ListRow(
        // In chats the seal means the LINE is verified on this phone (codes compared); on profiles it means the identity.
        title = { RowTitle(displayName(vm, c), verified = vm.lineVerified(c.id)) },
        onClick = { vm.open(Screen.Chat(c.id)) },
        onLongClick = onLongPress,
        divider = true, // Night 3 (AU1): hairline under each chat, from the text on, as on iPhone
        leading = { ChatAvatar(vm, c, 50.dp, showOnline = true) },
        subtitle = {
            when {
                isTyping -> RowSubtitle("typing…", color = HeyColors.Cobalt, weight = FontWeight.Medium)
                destroyedBy != null -> RowSubtitle(
                    if (destroyedBy == ViewOnceFlag.SCREENSHOT) "Screenshot taken" else "Camera detected",
                    color = HeyColors.Danger, weight = FontWeight.Medium,
                )
                self && last == null -> RowSubtitle("Message yourself")
                // In your own chat every message is yours, so the "You:" prefix adds nothing.
                vm.lineReissued(c.id) -> RowSubtitle("${c.first}'s line was re-issued", color = HeyColors.Danger, weight = FontWeight.Medium)
                else -> {
                    // Night 3: an unread chat's preview is Ink and medium, so what's new stands out from what's read;
                    // my own last message carries its ticks (as in the chat) in place of "You:".
                    val color = if (unread > 0) HeyColors.Ink else HeyColors.Slate
                    val weight = if (unread > 0) FontWeight.Medium else FontWeight.Normal
                    val tick = last != null && !self && last.senderId == myId && !last.deleted && !last.scheduled && last.kind != "viewonce"
                    if (tick && last != null) {
                        val read = last.read || last.opened
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(3.dp)) {
                            Icon(
                                if (read) Icons.Outlined.DoneAll else Icons.Outlined.Done,
                                contentDescription = if (read) "You, read:" else "You, sent:",
                                tint = if (read) HeyColors.Cobalt else HeyColors.SlateLight,
                                modifier = Modifier.size(16.dp),
                            )
                            RowSubtitle(previewFor(vm, last, myId).removePrefix("You: "), color = color, weight = weight)
                        }
                    } else {
                        RowSubtitle(previewFor(vm, last, if (self) null else myId), color = color, weight = weight)
                    }
                }
            }
        },
        trailing = {
            T(
                shortTime(last?.createdAt ?: c.connectedAt),
                size = HeyType.Caption,
                weight = if (unread > 0) FontWeight.SemiBold else FontWeight.Normal,
                color = if (unread > 0 && !isMuted) HeyColors.Cobalt else HeyColors.SlateLight,
                maxLines = 1,
            )
            Row(
                // At least 20 dp, not exactly: the unread badge grows with the font size, and a fixed 20 dp cut its
                // number in half at the largest text setting.
                Modifier.heightIn(min = 20.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                if (isPinned) Icon(Icons.Outlined.PushPin, contentDescription = "Pinned", tint = HeyColors.Slate, modifier = Modifier.size(16.dp))
                if (isMuted) Icon(Icons.AutoMirrored.Outlined.VolumeOff, contentDescription = "Muted", tint = HeyColors.Slate, modifier = Modifier.size(16.dp))
                // muted: the count stays, in grey — there, but not asking for attention (as WhatsApp does)
                if (isMuted) MutedUnreadBadge(unread) else UnreadBadge(unread)
            }
        },
    )
}

/** Night 3: the unread counter of a MUTED chat — the same shape as [UnreadBadge], in grey. */
@Composable
private fun MutedUnreadBadge(count: Int) {
    if (count <= 0) return
    Box(
        Modifier
            .heightIn(min = 20.dp)
            .widthIn(min = 20.dp)
            .clip(CircleShape)
            .background(HeyColors.SlateLight) // white on SlateLight: 4.9:1
            .padding(horizontal = 6.dp)
            .semantics { contentDescription = if (count == 1) "1 unread message, muted" else "$count unread messages, muted" },
        contentAlignment = Alignment.Center,
    ) { T(if (count > 99) "99+" else "$count", size = 12.sp, weight = FontWeight.SemiBold, color = Color.White) }
}

/**
 * Night 3 (as on iPhone): swipe a chat right to pin or unpin it, left to mute or unmute. The row springs back — the
 * swipe is an action, not a dismissal — and the colour behind it says what letting go will do. TalkBack gets the same
 * two as custom actions; long-press still opens the full sheet.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun SwipeChatRow(vm: HeyViewModel, conv: Conversation, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    val id = conv.contact.id
    val isPinned = id in vm.pinned
    val isMuted = id in vm.muted
    // One action per swipe, even if the state asks twice while it settles.
    val lastAt = remember { longArrayOf(0L) }
    val state = rememberSwipeToDismissBoxState(
        confirmValueChange = { value ->
            val now = System.nanoTime() / 1_000_000
            if (value != SwipeToDismissBoxValue.Settled && now - lastAt[0] > 600) {
                lastAt[0] = now
                if (value == SwipeToDismissBoxValue.StartToEnd) vm.togglePin(id) else vm.toggleMute(id)
            }
            false // never stay swiped away
        },
        positionalThreshold = { it * 0.3f },
    )
    SwipeToDismissBox(
        state = state,
        modifier = modifier.semantics {
            customActions = listOf(
                CustomAccessibilityAction(if (isPinned) "Unpin chat" else "Pin chat") { vm.togglePin(id); true },
                CustomAccessibilityAction(if (isMuted) "Unmute" else "Mute") { vm.toggleMute(id); true },
            )
        },
        backgroundContent = {
            val dir = state.dismissDirection
            if (dir != SwipeToDismissBoxValue.Settled) {
                val pinSide = dir == SwipeToDismissBoxValue.StartToEnd
                Row(
                    Modifier
                        .fillMaxSize()
                        .background(if (pinSide) HeyColors.Slate else HeyColors.InkSoft)
                        .padding(horizontal = 24.dp),
                    horizontalArrangement = if (pinSide) Arrangement.Start else Arrangement.End,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Icon(
                            when {
                                pinSide -> Icons.Outlined.PushPin
                                isMuted -> Icons.AutoMirrored.Outlined.VolumeUp
                                else -> Icons.AutoMirrored.Outlined.VolumeOff
                            },
                            contentDescription = null, tint = Color.White, modifier = Modifier.size(22.dp),
                        )
                        T(
                            when {
                                pinSide -> if (isPinned) "Unpin" else "Pin"
                                else -> if (isMuted) "Unmute" else "Mute"
                            },
                            size = HeyType.Caption, weight = FontWeight.SemiBold, color = Color.White, maxLines = 1,
                        )
                    }
                }
            }
        },
    ) {
        // opaque, so the action colour shows only where the row has moved away
        Box(Modifier.fillMaxWidth().background(HeyColors.Surface)) { content() }
    }
}

/** Long-press on a chat: pin, mute, profile, open. */
@Composable
private fun ChatActionsSheet(vm: HeyViewModel, c: Contact, onDismiss: () -> Unit) {
    val self = vm.isSelf(c.id)
    val isPinned = c.id in vm.pinned
    val isMuted = c.id in vm.muted
    HeySheet(onDismiss = onDismiss) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            ChatAvatar(vm, c, 40.dp, showOnline = false)
            RowTitle(displayName(vm, c), verified = vm.lineVerified(c.id))
        }
        SettingsRow(Icons.Outlined.PushPin, if (isPinned) "Unpin chat" else "Pin chat", { onDismiss(); vm.togglePin(c.id) })
        SettingsRow(
            if (isMuted) Icons.AutoMirrored.Outlined.VolumeUp else Icons.AutoMirrored.Outlined.VolumeOff,
            if (isMuted) "Unmute" else "Mute",
            { onDismiss(); vm.toggleMute(c.id) },
        )
        if (!self) {
            SettingsRow(Icons.Outlined.Person, "View profile", { onDismiss(); vm.open(Screen.Profile(c.id)) })
        }
        SettingsRow(Icons.Outlined.ChatBubbleOutline, "Open chat", { onDismiss(); vm.open(Screen.Chat(c.id)) })
    }
}

/** FAB sheet: start something new, or pick a connection. */
@Composable
private fun NewChatSheet(vm: HeyViewModel, onDismiss: () -> Unit) {
    val me = vm.me
    val contacts = vm.conversations
        .map { it.contact }
        .filter { !vm.isSelf(it.id) }
        .sortedBy { it.name.lowercase() }

    HeySheet(onDismiss = onDismiss) {
        LazyColumn(Modifier.fillMaxWidth()) {
            item {
                T(
                    "New chat",
                    Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 4.dp, bottom = 8.dp),
                    size = HeyType.Headline,
                    weight = FontWeight.SemiBold,
                    color = HeyColors.Ink,
                )
            }
            item {
                NewChatAction(Icons.Outlined.GroupAdd, "New group") { onDismiss(); vm.open(Screen.CreateGroup(null, false)) }
            }
            item {
                NewChatAction(Icons.Outlined.Groups, "New community") { onDismiss(); vm.open(Screen.CreateGroup(null, true)) }
            }
            if (me != null) {
                item {
                    NewChatAction(Icons.Outlined.Person, "Message yourself") { onDismiss(); vm.open(Screen.Chat(me.id)) }
                }
            }
            item {
                NewChatAction(Icons.Outlined.PersonSearch, "Find people") { onDismiss(); vm.tab = Tab.PEOPLE }
            }
            if (contacts.isNotEmpty()) {
                item { SectionHeader("Your connections") }
                items(contacts, key = { it.id }) { c ->
                    ListRow(
                        title = { RowTitle(c.name, verified = c.verified) },
                        onClick = { onDismiss(); vm.open(Screen.Chat(c.id)) },
                        leading = { AvatarImage(c.id, c.name, c.hasAvatar, { vm.avatar(it) }, 50.dp, online = vm.isOnline(c), version = vm.avatarVersion) },
                        subtitle = if (c.roleLine.isNotBlank()) ({ RowSubtitle(c.roleLine) }) else null,
                        modifier = Modifier.animateItem(),
                        divider = true,
                    )
                }
            }
        }
    }
}

/** A row in the new-chat sheet: tinted round icon + label, 64 dp. */
@Composable
private fun NewChatAction(icon: ImageVector, label: String, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClick = onClick)
            .heightIn(min = 64.dp)
            .padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Box(Modifier.size(50.dp).clip(CircleShape).background(HeyColors.CobaltSoft), contentAlignment = Alignment.Center) {
            Icon(icon, contentDescription = null, tint = HeyColors.Cobalt, modifier = Modifier.size(HeySpace.Icon))
        }
        T(label, size = HeyType.Body, weight = FontWeight.SemiBold, color = HeyColors.Ink, maxLines = 1)
    }
}
