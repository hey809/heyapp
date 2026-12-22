package co.peacehaven.hey.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Block
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.Contacts
import androidx.compose.material.icons.outlined.GroupAdd
import androidx.compose.material.icons.outlined.PersonAdd
import androidx.compose.material.icons.outlined.PersonSearch
import androidx.compose.material.icons.outlined.QrCode
import androidx.compose.material.icons.outlined.QrCodeScanner
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.net.ConnRequest
import co.peacehaven.hey.net.Person
import co.peacehaven.hey.net.shortTime
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.Divider
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.HeyHaptic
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
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono

/** A request the user is about to withdraw (shown in a confirm dialog first). */
private data class PendingCancel(val requestId: String, val name: String, val first: String)

/**
 * Find people on Hey, answer and send connection requests.
 *
 * Night 3 (UI pass): every row now says where you stand with that person in words, with an icon, on its own line —
 * "Connected", "Request sent", "Wants to connect", "Blocked" — instead of leaving it to the shape of the button
 * (a "Message" button was the only sign of a connection, and a blocked person had no button and only the word
 * "Blocked" in place of who they are). "Have an invite code?" is on the tab, as on iPhone (PeopleTab.swift), instead
 * of two screens away under Invite code & QR. A search that is still running says so instead of showing nothing.
 */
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
    var codeSheet by remember { mutableStateOf(false) }

    // Outside a search, the people already under Requests or Sent are not listed a second time under "On Hey".
    val shown = (if (searching) people
    else people.filter { p -> outgoing.none { it.person.id == p.id } && incoming.none { it.person.id == p.id } })
        .filter { !vm.isSelf(it.id) }

    Column(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        TabTopBar("People") {
            // Day 4 (D3): My connections (the contacts list) from the header, as WhatsApp keeps contacts one tap away.
            IconBtn(Icons.Outlined.Contacts, "My connections", { vm.open(Screen.Connections) }, tint = HeyColors.Surface)
            IconBtn(Icons.Outlined.QrCodeScanner, "Scan a QR code", { vm.open(Screen.Scan("alias")) }, tint = HeyColors.Surface)
            MainMenuButton(vm)
        }
        SearchField(
            value = query,
            onChange = { v -> vm.searchPeople(v.take(60), debounce = v.isNotEmpty()) },
            // The CI walk finds this field by the start of its placeholder ("Search name").
            placeholder = "Search name, @username, company",
            // top: 8 dp clear of the Ink bar — the field sat flush against it (emulator 21-find-people.png)
            modifier = Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 8.dp, bottom = 8.dp),
        )

        LazyColumn(Modifier.weight(1f).fillMaxWidth(), contentPadding = ListBottomPadding) {
            // Day 4 (D3): the way into My connections, first in the list, with how many there are. Hidden while
            // searching, like the other rows that aren't results.
            if (!searching) {
                item(key = "my-connections") {
                    val n = vm.myConnections.size
                    SettingsRow(
                        Icons.Outlined.Contacts, "My connections",
                        onClick = { vm.open(Screen.Connections) },
                        subtitle = if (n == 0) "Everyone you connect with, A to Z" else "${ConnectionIndex.countText(n)} · A to Z",
                    )
                }
            }
            if (!searching && incoming.isNotEmpty()) {
                item(key = "h-requests") { SectionHeader("Requests · ${incoming.size}") }
                items(incoming, key = { "in-" + it.id }) { r -> IncomingRow(vm, r) }
            }

            if (!searching && outgoing.isNotEmpty()) {
                item(key = "h-sent") { SectionHeader("Sent · ${outgoing.size}") }
                items(outgoing, key = { "out-" + it.id }) { r ->
                    val p = r.person
                    // iPhone parity (IU5): who you're waiting for, and since when.
                    PersonRow(vm, p, subtitle = listOf("Waiting for ${p.first}", shortTime(r.createdAt)).filter { it.isNotBlank() }.joinToString(" · "), state = RelationState.NONE) {
                        HeyButton(
                            "Pending",
                            onClick = { cancelTarget = PendingCancel(r.id, p.name, p.first) },
                            variant = Variant.OUTLINE,
                            small = true,
                        )
                    }
                }
            }

            // After the requests, as on iPhone (PeopleTab.swift): answering someone comes before inviting someone.
            if (!searching) {
                if (incoming.isNotEmpty() || outgoing.isNotEmpty()) item(key = "invite-divider") { Divider(Modifier.fillMaxWidth().padding(top = 8.dp)) }
                item(key = "invite-code") {
                    SettingsRow(
                        Icons.Outlined.QrCode, "Have an invite code?",
                        onClick = { codeSheet = true },
                        subtitle = "Type it or scan their QR to send a request",
                    )
                }
            }

            if (shown.isNotEmpty()) {
                item(key = "h-results") { SectionHeader(if (searching) "Results · ${shown.size}" else "On Hey") }
                items(shown, key = { it.id }) { p ->
                    val online = p.relation == "connected" && vm.isOnline(p)
                    PersonRow(
                        vm, p,
                        subtitle = personLine(p),
                        state = relationState(p.relation, online),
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
                            // One tap back, as on their profile; blocking again is one ⋮ away there.
                            "blocked" -> HeyButton("Unblock", onClick = { vm.unblock(p.id, p.name) }, variant = Variant.OUTLINE, small = true)
                            else -> HeyButton("Connect", onClick = { vm.connect(p) }, small = true)
                        }
                    }
                }
            }

            if (shown.isEmpty()) {
                when {
                    // A search in flight with nothing to show yet: say so, rather than a blank list or "No one found".
                    loading -> item(key = "loading") {
                        T(
                            if (searching) "Searching…" else "Loading…",
                            Modifier.fillMaxWidth().padding(vertical = 32.dp).semantics { liveRegion = LiveRegionMode.Polite },
                            size = HeyType.Secondary, color = HeyColors.Slate, align = TextAlign.Center,
                        )
                    }
                    searching -> item(key = "empty-search") {
                        EmptyState(Icons.Outlined.PersonSearch, "No one found", "Try a name, @username or company. Private accounts don't show up in search.")
                    }
                    incoming.isEmpty() && outgoing.isEmpty() -> item(key = "empty-all") {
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
            dismissLabel = "Keep it",
        )
    }
    if (codeSheet) InviteCodeSheet(vm, onDismiss = { codeSheet = false })
}

/** Role line, else @username, else nothing useful. */
private fun personLine(p: Person): String =
    p.roleLine.ifBlank { p.username?.let { "@$it" } ?: "On Hey" }

/** Where you stand with someone, as words (never colour alone). */
private enum class RelationState { NONE, CONNECTED, ONLINE, SENT, WANTS, INVITED, BLOCKED }

private fun relationState(relation: String, online: Boolean): RelationState = when (relation) {
    "connected" -> if (online) RelationState.ONLINE else RelationState.CONNECTED
    "outgoing" -> RelationState.SENT
    "incoming" -> RelationState.WANTS
    "blocked" -> RelationState.BLOCKED
    else -> RelationState.NONE
}

/** Icon + word under the name: "Connected", "Request sent", "Blocked"… Nothing for someone you haven't met. */
@Composable
private fun RelationLine(state: RelationState, since: String = "") {
    val (icon: ImageVector, text: String, color: Color) = when (state) {
        RelationState.NONE -> return
        RelationState.CONNECTED -> Triple(Icons.Outlined.Check, "Connected", HeyColors.Success)
        RelationState.ONLINE -> Triple(Icons.Outlined.Check, "Connected · online", HeyColors.Success)
        RelationState.SENT -> Triple(Icons.Outlined.Schedule, "Request sent", HeyColors.Slate)
        RelationState.WANTS -> Triple(Icons.Outlined.PersonAdd, "Wants to connect", HeyColors.Cobalt)
        RelationState.INVITED -> Triple(Icons.Outlined.QrCode, "Used your invite code", HeyColors.Cobalt)
        RelationState.BLOCKED -> Triple(Icons.Outlined.Block, "Blocked", HeyColors.Danger)
    }
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        Icon(icon, contentDescription = null, tint = color, modifier = Modifier.size(14.dp))
        T(if (since.isBlank()) text else "$text · $since", size = 13.sp, weight = FontWeight.Medium, color = color, maxLines = 1)
    }
}

@Composable
private fun IncomingRow(vm: HeyViewModel, r: ConnRequest) {
    val p = r.person
    // Night 3: one answer per request — a second tap while the first is on its way did the action twice (as iPhone).
    var working by remember(r.id) { mutableStateOf(false) }
    fun act(run: () -> kotlinx.coroutines.Job) {
        if (working) return
        working = true
        run().invokeOnCompletion { working = false }
    }
    ListRow(
        title = { RowTitle(p.name, p.verified) },
        onClick = { vm.open(Screen.Profile(p.id)) },
        leading = { AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, version = vm.avatarVersion) },
        // Night 2: Decline and Accept go under the name, as on iPhone (PeopleTab.swift incomingRow). Side by side at
        // the end of the row they took ~164 dp, which on a 320 dp phone left the name ~46 dp — "As…" — so you could
        // not see whom you were accepting.
        subtitle = {
            if (p.roleLine.isNotBlank()) RowSubtitle(p.roleLine)
            RelationLine(if (r.via == "alias") RelationState.INVITED else RelationState.WANTS, since = shortTime(r.createdAt))
            Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                HeyButton("Decline", onClick = { act { vm.decline(r.id) } }, variant = Variant.OUTLINE, small = true, enabled = !working)
                HeyButton("Accept", onClick = { act { vm.accept(r.id, p.name) } }, small = true, loading = working, haptic = HeyHaptic.Confirm)
            }
        },
    )
}

@Composable
private fun PersonRow(
    vm: HeyViewModel,
    p: Person,
    subtitle: String,
    state: RelationState,
    online: Boolean = false,
    action: @Composable () -> Unit,
) {
    ListRow(
        title = { RowTitle(p.name, p.verified) },
        onClick = { vm.open(Screen.Profile(p.id)) },
        leading = { AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, online = online, version = vm.avatarVersion) },
        subtitle = {
            RowSubtitle(subtitle)
            RelationLine(state)
        },
        trailing = { action() },
    )
}

/**
 * "Have an invite code?": type HEY-XXXX-… and send a request (as on iPhone, InviteCodeEntry). A typed code never
 * seals the line — only the camera can (SECURITY-AUDIT N2-H3) — so the sheet offers the scanner as well.
 */
@Composable
private fun InviteCodeSheet(vm: HeyViewModel, onDismiss: () -> Unit) {
    var code by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    val ready = code.trim().length >= 8 && !sending
    fun send() {
        if (!ready) return
        sending = true
        // done() runs only on success; a failure ends in a toast, and the button works again either way.
        vm.joinWithAlias(code.trim()) { code = ""; onDismiss() }.invokeOnCompletion { sending = false }
    }

    HeySheet(onDismiss = onDismiss) {
        T(
            "Have an invite code?",
            Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 4.dp, bottom = 4.dp).semantics { heading() },
            size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
        )
        T(
            "Type the code someone gave you to send them a request.",
            Modifier.padding(horizontal = HeySpace.Gutter),
            size = HeyType.Secondary, color = HeyColors.Slate,
        )
        Column(
            Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 12.dp, bottom = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            OutlinedTextField(
                value = code,
                onValueChange = { code = it.uppercase().filter { c -> c.isLetterOrDigit() || c == '-' }.take(24) },
                label = { T("Invite code", size = 14.sp) },
                placeholder = { T("HEY-XXXX-XXXX-XXXX", size = 16.sp, family = Mono, color = HeyColors.SlateLight) },
                singleLine = true,
                textStyle = fieldText.copy(fontFamily = Mono, letterSpacing = 1.sp),
                shape = RoundedCornerShape(14.dp),
                colors = heyFieldColors(),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters, imeAction = ImeAction.Send),
                keyboardActions = KeyboardActions(onSend = { send() }),
                modifier = Modifier.fillMaxWidth(),
            )
            HeyButton("Send request", onClick = { send() }, enabled = ready || sending, loading = sending, modifier = Modifier.fillMaxWidth())
            HeyButton(
                "Scan a QR code instead",
                onClick = { onDismiss(); vm.open(Screen.Scan("alias")) },
                variant = Variant.GHOST,
                icon = Icons.Outlined.QrCodeScanner,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}
