package co.peacehaven.hey.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.GroupAdd
import androidx.compose.material.icons.outlined.PersonSearch
import androidx.compose.material.icons.outlined.QrCodeScanner
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.net.ConnRequest
import co.peacehaven.hey.net.Person
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ListBottomPadding
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.MainMenuButton
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.SearchField
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.TabTopBar
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace

/** A request the user is about to withdraw (shown in a confirm dialog first). */
private data class PendingCancel(val requestId: String, val name: String, val first: String)

/** Find people on Hey, answer and send connection requests. */
@Composable
fun PeopleScreen(vm: HeyViewModel) {
    LaunchedEffect(Unit) {
        vm.refreshRequests()
        vm.searchPeople(vm.peopleQuery, debounce = false)
    }
    val requests = vm.requests
    val incoming = requests.incoming
    val outgoing = requests.outgoing
    val query = vm.peopleQuery
    val loading = vm.peopleLoading
    val people = vm.people
    val searching = query.isNotBlank()

    var cancelTarget by remember { mutableStateOf<PendingCancel?>(null) }

    val shown = if (searching) people
    else people.filter { p -> outgoing.none { it.person.id == p.id } && incoming.none { it.person.id == p.id } }

    Column(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        TabTopBar("People") {
            IconBtn(Icons.Outlined.QrCodeScanner, "Scan a QR code", { vm.open(Screen.Scan("alias")) }, tint = HeyColors.Surface)
            MainMenuButton(vm)
        }
        SearchField(
            value = query,
            onChange = { v -> vm.searchPeople(v.take(60), debounce = v.isNotEmpty()) },
            placeholder = "Search name, @username, company",
            // top: 8 dp clear of the Ink bar — the field sat flush against it (emulator 21-find-people.png)
            modifier = Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 8.dp, bottom = 8.dp),
        )

        LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = ListBottomPadding) {
            if (!searching && incoming.isNotEmpty()) {
                item(key = "h-requests") { SectionHeader("Requests · ${incoming.size}") }
                items(incoming, key = { "in-" + it.id }) { r -> IncomingRow(vm, r) }
            }

            if (!searching && outgoing.isNotEmpty()) {
                item(key = "h-sent") { SectionHeader("Sent") }
                items(outgoing, key = { "out-" + it.id }) { r ->
                    val p = r.person
                    PersonRow(vm, p, subtitle = personLine(p)) {
                        HeyButton(
                            "Pending",
                            onClick = { cancelTarget = PendingCancel(r.id, p.name, p.first) },
                            variant = Variant.OUTLINE,
                            small = true,
                        )
                    }
                }
            }

            if (shown.isNotEmpty()) {
                item(key = "h-results") { SectionHeader(if (searching) "Results" else "On Hey") }
                items(shown, key = { it.id }) { p ->
                    val blocked = p.relation == "blocked"
                    val online = p.relation == "connected" && vm.isOnline(p)
                    PersonRow(
                        vm, p,
                        // The word as well as the green dot, so being online is not told by colour alone.
                        subtitle = if (blocked) "Blocked" else if (online) "online · ${personLine(p)}" else personLine(p),
                        online = online,
                    ) {
                        when (p.relation) {
                            "connected" -> HeyButton("Message", onClick = { vm.open(Screen.Chat(p.id)) }, variant = Variant.OUTLINE, small = true)
                            "outgoing" -> HeyButton(
                                "Pending",
                                onClick = { p.requestId?.let { id -> cancelTarget = PendingCancel(id, p.name, p.first) } },
                                variant = Variant.OUTLINE,
                                small = true,
                            )
                            "incoming" -> HeyButton("Accept", onClick = { p.requestId?.let { id -> vm.accept(id, p.name) } }, small = true)
                            "blocked" -> Unit
                            else -> HeyButton("Connect", onClick = { vm.connect(p) }, small = true)
                        }
                    }
                }
            }

            if (shown.isEmpty() && !loading) {
                if (searching) {
                    item(key = "empty-search") {
                        EmptyState(Icons.Outlined.PersonSearch, "No one found", "Try a name, @username or company.")
                    }
                } else if (incoming.isEmpty() && outgoing.isEmpty()) {
                    item(key = "empty-all") {
                        EmptyState(
                            Icons.Outlined.GroupAdd,
                            "Nobody else is here yet",
                            "Invite someone with your code or QR.",
                            actionLabel = "Share your invite code",
                            onAction = { vm.refreshAlias(); vm.open(Screen.MyCode) },
                        )
                    }
                }
            }
        }
    }

    val target = cancelTarget
    if (target != null) {
        ConfirmDialog(
            title = "Cancel request?",
            body = "${target.first} won't see your request any more. You can send a new one later.",
            confirmLabel = "Cancel request",
            onConfirm = { vm.cancelRequest(target.requestId, target.name) },
            onDismiss = { cancelTarget = null },
            danger = false,
        )
    }
}

/** Role line, else @username, else nothing useful. */
private fun personLine(p: Person): String =
    p.roleLine.ifBlank { p.username?.let { "@$it" } ?: "On Hey" }

@Composable
private fun IncomingRow(vm: HeyViewModel, r: ConnRequest) {
    val p = r.person
    ListRow(
        title = { RowTitle(p.name, p.verified) },
        onClick = { vm.open(Screen.Profile(p.id)) },
        leading = { AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar) },
        // Night 2: Decline and Accept go under the name, as on iPhone (PeopleTab.swift incomingRow). Side by side at
        // the end of the row they took ~164 dp, which on a 320 dp phone left the name ~46 dp — "As…" — so you could
        // not see whom you were accepting.
        subtitle = {
            RowSubtitle(p.roleLine.ifBlank { if (r.via == "alias") "Used your invite code" else "Wants to connect" })
            Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                HeyButton("Decline", onClick = { vm.decline(r.id) }, variant = Variant.OUTLINE, small = true)
                HeyButton("Accept", onClick = { vm.accept(r.id, p.name) }, small = true)
            }
        },
    )
}

@Composable
private fun PersonRow(
    vm: HeyViewModel,
    p: Person,
    subtitle: String,
    online: Boolean = false,
    action: @Composable () -> Unit,
) {
    ListRow(
        title = { RowTitle(p.name, p.verified) },
        onClick = { vm.open(Screen.Profile(p.id)) },
        leading = { AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, online = online) },
        subtitle = { RowSubtitle(subtitle) },
        trailing = { action() },
    )
}
