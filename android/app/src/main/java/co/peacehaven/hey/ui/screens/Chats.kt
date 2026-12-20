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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.VolumeOff
import androidx.compose.material.icons.automirrored.outlined.VolumeUp
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.DoneAll
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.GroupAdd
import androidx.compose.material.icons.outlined.Groups
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.PersonSearch
import androidx.compose.material.icons.outlined.PushPin
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material.icons.outlined.SearchOff
import androidx.compose.material3.Icon
import androidx.compose.material3.minimumInteractiveComponentSize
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
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.Tab
import co.peacehaven.hey.net.Contact
import co.peacehaven.hey.net.Conversation
import co.peacehaven.hey.net.Message
import co.peacehaven.hey.net.shortTime
import co.peacehaven.hey.ui.AvatarImage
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

    val myId = vm.me?.id
    val all = vm.orderedConversations
    val q = query.trim()
    val list = all.filter { conv ->
        (!unreadOnly || conv.unread > 0) &&
            (q.isEmpty() || displayName(vm, conv.contact).contains(q, ignoreCase = true))
    }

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
                    placeholder = "Search chats",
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
                    // Each pill reserves a 48 dp touch height of its own (FilterPill), so the row needs no vertical
                    // padding to stay the 48 dp it was.
                    Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    FilterPill("All", selected = !unreadOnly) { unreadOnly = false }
                    FilterPill("Unread", selected = unreadOnly) { unreadOnly = true }
                }
            }

            LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = ListBottomPadding) {
                when {
                    all.isEmpty() && vm.loaded -> item {
                        EmptyState(
                            Icons.Outlined.ChatBubbleOutline,
                            "No chats yet",
                            "Chats appear here once someone accepts your request.",
                            "Find people",
                            { vm.tab = Tab.PEOPLE },
                        )
                    }
                    // Still loading. This used to draw nothing at all, which on a fresh sign-in is a blank white
                    // screen — the very first thing a new user sees after handing over a face and an ID photo.
                    // `Loading()` is no use here: it is fillMaxSize, and inside a LazyColumn item the height is
                    // unbounded, so it would measure to nothing. Hence a plain row with its own height.
                    all.isEmpty() -> item {
                        Box(
                            Modifier
                                .fillMaxWidth()
                                .height(160.dp)
                                .semantics { liveRegion = LiveRegionMode.Polite },
                            contentAlignment = Alignment.Center,
                        ) {
                            T("Loading your chats…", size = HeyType.Secondary, color = HeyColors.Slate)
                        }
                    }
                    list.isEmpty() && q.isNotEmpty() -> item {
                        EmptyState(Icons.Outlined.SearchOff, "No results", "No chats match “$q”.")
                    }
                    list.isEmpty() -> item {
                        EmptyState(Icons.Outlined.DoneAll, "No unread chats", "You're all caught up.")
                    }
                    else -> items(list, key = { it.contact.id }) { conv ->
                        ChatRow(vm, conv, myId, onLongPress = { actionsFor = conv.contact })
                    }
                }
            }
        }

        Fab(Icons.Outlined.Edit, "New chat", { newChatOpen = true }, Modifier.align(Alignment.BottomEnd))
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
        version = if (self) vm.avatarVersion else 0,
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
                else -> RowSubtitle(previewFor(vm, last, if (self) null else myId))
            }
        },
        trailing = {
            T(
                shortTime(last?.createdAt ?: c.connectedAt),
                size = HeyType.Caption,
                weight = if (unread > 0) FontWeight.SemiBold else FontWeight.Normal,
                color = if (unread > 0) HeyColors.Cobalt else HeyColors.SlateLight,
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
                UnreadBadge(unread)
            }
        },
    )
}

/**
 * "All" / "Unread" filter: 32 dp pill, Ground when idle, Ink with white text when selected.
 *
 * Night 2: the pill was exactly 32 dp, which is both under the 48 dp touch minimum and a box that clipped "Unread"
 * at large text. It is now drawn at least 32 dp tall (growing with the text) inside a 48 dp touch area.
 */
@Composable
private fun FilterPill(label: String, selected: Boolean, onClick: () -> Unit) {
    Box(
        Modifier
            .minimumInteractiveComponentSize() // 48 dp of layout and touch; the pill is drawn centred inside it
            .heightIn(min = 32.dp)
            .clip(CircleShape)
            .background(if (selected) HeyColors.Ink else HeyColors.Ground)
            .selectable(selected = selected, role = Role.Tab, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 6.dp),
        contentAlignment = Alignment.Center,
    ) {
        T(label, size = HeyType.Secondary, weight = FontWeight.Medium, color = if (selected) Color.White else HeyColors.Ink, maxLines = 1)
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
                        leading = { AvatarImage(c.id, c.name, c.hasAvatar, { vm.avatar(it) }, 50.dp, online = vm.isOnline(c)) },
                        subtitle = if (c.roleLine.isNotBlank()) ({ RowSubtitle(c.roleLine) }) else null,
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
