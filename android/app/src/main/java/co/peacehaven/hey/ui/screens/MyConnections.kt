package co.peacehaven.hey.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Contacts
import androidx.compose.material.icons.outlined.PersonAdd
import androidx.compose.material.icons.outlined.SearchOff
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.Tab
import co.peacehaven.hey.net.Contact
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ListBottomPadding
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SearchField
import co.peacehaven.hey.ui.SkeletonList
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType

/**
 * Day 4 (D3): My connections, the WhatsApp "contacts" list of Hey. Everyone you are connected with, with their photo
 * (or initials), name, verified seal and @username, A to Z under letter headers, with a count and a search. A tap
 * opens their profile; Message and Call are one tap from the row. With nobody yet, it says how to connect.
 *
 * Opened from the People tab (its header and the row at the top of its list), the ⋮ menu on every tab, and My
 * profile. CI label: "My connections".
 */
@Composable
fun MyConnectionsScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(Unit) { vm.refreshConversations() }
    var query by rememberSaveable { mutableStateOf("") }
    val all = vm.myConnections
    val searching = query.isNotBlank()
    val shown = if (searching) all.filter { ConnectionIndex.matches(query, it.name, it.username, it.roleLine) } else all
    val sections = ConnectionIndex.sections(shown, { it.name })
    val count = when {
        !vm.loaded && all.isEmpty() -> null
        searching -> "${shown.size} of ${ConnectionIndex.countText(all.size)}"
        else -> ConnectionIndex.countText(all.size)
    }
    val openCode: () -> Unit = { vm.refreshAlias(); vm.open(Screen.MyCode) }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("My connections", onBack = { vm.back() }, subtitle = count) {
                IconBtn(Icons.Outlined.PersonAdd, "Add a connection", openCode, tint = HeyColors.Surface) // on the Ink bar
            }
            if (all.isNotEmpty()) {
                SearchField(
                    value = query,
                    onChange = { query = it.take(60) },
                    placeholder = "Search connections",
                    modifier = Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 8.dp, bottom = 4.dp),
                )
            }
            LazyColumn(Modifier.weight(1f).fillMaxWidth().imePadding(), contentPadding = ListBottomPadding) {
                when {
                    // First open after a restart: the list is on its way (not "nobody").
                    !vm.loaded && all.isEmpty() -> item(key = "loading") { SkeletonList(count = 6, label = "Loading your connections…") }
                    all.isEmpty() -> item(key = "empty") {
                        EmptyState(
                            Icons.Outlined.Contacts,
                            "No connections yet",
                            "People you connect with show up here, with their photo. Share your invite code or scan " +
                                "their QR code, and once they accept you can message and call each other.",
                            actionLabel = "Share your invite code",
                            onAction = openCode,
                            secondaryLabel = "Scan a QR code",
                            onSecondary = { vm.open(Screen.Scan("alias")) },
                        )
                    }
                    shown.isEmpty() -> item(key = "no-match") {
                        EmptyState(
                            Icons.Outlined.SearchOff,
                            "No one found",
                            "None of your connections matches \"${query.trim()}\". You can look for them among everyone on Hey.",
                            actionLabel = "Search People",
                            onAction = {
                                vm.searchPeople(query.trim(), debounce = false)
                                vm.popTo { false }
                                vm.tab = Tab.PEOPLE
                            },
                        )
                    }
                    else -> sections.forEach { (letter, people) ->
                        item(key = "h-$letter") { LetterHeader(letter) }
                        items(people, key = { it.id }) { c -> ConnectionRow(vm, c) }
                    }
                }
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding().padding(bottom = 24.dp))
    }
}

/** "A", "B"… over each group; a heading for TalkBack, so a long list can be skimmed letter by letter. */
@Composable
private fun LetterHeader(letter: String) {
    T(
        letter,
        Modifier
            .fillMaxWidth()
            .padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 16.dp, bottom = 4.dp)
            .semantics { heading() },
        size = HeyType.Small, weight = FontWeight.SemiBold, color = HeyColors.Cobalt, maxLines = 1,
    )
}

/** One connection: photo, name and seal, @username and work; Message and (when they take calls) Call at the end. */
@Composable
private fun ConnectionRow(vm: HeyViewModel, c: Contact) {
    val first = c.first
    val theirs = vm.permissions[c.id]?.theirs ?: c.theirs
    val handle = c.username?.takeIf { it.isNotBlank() }?.let { "@$it" }
    ListRow(
        title = { RowTitle(c.name, verified = c.verified) },
        onClick = { vm.open(Screen.Profile(c.id)) },
        leading = {
            AvatarImage(c.id, c.name, c.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, online = vm.isOnline(c), version = vm.avatarVersion)
        },
        subtitle = if (handle != null || c.roleLine.isNotBlank()) ({
            if (handle != null) RowSubtitle(handle)
            if (c.roleLine.isNotBlank()) RowSubtitle(c.roleLine)
        }) else null,
        trailing = {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(0.dp)) {
                IconBtn(Icons.Outlined.ChatBubbleOutline, "Message $first", { vm.open(Screen.Chat(c.id)) }, tint = HeyColors.Cobalt)
                if (theirs.allowVoiceCalls) {
                    IconBtn(Icons.Outlined.Call, "Call $first", { vm.startCall(c.id, false) }, tint = HeyColors.Cobalt)
                }
            }
        },
        divider = true,
    )
}
