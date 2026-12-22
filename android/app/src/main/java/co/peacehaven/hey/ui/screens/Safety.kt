package co.peacehaven.hey.ui.screens

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.Send
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.DeleteForever
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.ScreenRotation
import androidx.compose.material.icons.outlined.TheaterComedy
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.ChatRef
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.ScheduledItem
import co.peacehaven.hey.Screen
import co.peacehaven.hey.net.longDate
import co.peacehaven.hey.net.parseTime
import co.peacehaven.hey.scheduleLabel
import co.peacehaven.hey.security.DecoyApp
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.SkeletonList
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.SwitchRow
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono
import java.time.Instant

/*
 * Hey 5.1 settings pages (hey-server/FEATURES-5.1.md): emergency wipe (§5), flip to hide (§6), scheduled messages (§7),
 * and the app-wide dialogs for the emergency wipe.
 */

private val SOS_PERIODS: List<Pair<Long, String>> = listOf(
    0L to "Off",
    86_400L to "1 day",
    3L * 86_400 to "3 days",
    7L * 86_400 to "7 days",
    14L * 86_400 to "14 days",
    30L * 86_400 to "30 days",
)

private fun periodLabel(seconds: Long): String = SOS_PERIODS.firstOrNull { it.first == seconds }?.second ?: "${seconds / 86_400} days"

/** "in 23 h", "in 40 min", "very soon" until [iso]. */
fun untilText(iso: String?): String {
    val t = parseTime(iso) ?: return "soon"
    val mins = (t.toEpochMilli() - Instant.now().toEpochMilli()) / 60_000
    return when {
        mins <= 1 -> "very soon"
        mins < 60 -> "in $mins min"
        mins < 48 * 60 -> "in ${mins / 60} h"
        else -> "in ${mins / (24 * 60)} days"
    }
}

// ---- §5 emergency wipe ------------------------------------------------------------------------------------------------

@Composable
fun SosScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(Unit) { vm.refreshSos() }
    val sos = vm.sos
    var confirmOn by remember { mutableStateOf<Long?>(null) }
    var wipeDialog by remember { mutableStateOf(false) }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Emergency wipe", onBack = { vm.back() })
            if (sos == null) {
                Loading("Checking with your Hey server…")
            } else {
                Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                    val on = sos.afterSeconds > 0
                    // Night 3: the state in a card at the top (red-tinted while a wipe is armed), so "is it on?" is
                    // answered before anything else on the page.
                    Column(
                        Modifier
                            .padding(horizontal = HeySpace.Gutter, vertical = 16.dp)
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(16.dp))
                            .background(if (on) HeyColors.DangerBg else HeyColors.Ground)
                            .padding(16.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        T(if (on) "On · after ${periodLabel(sos.afterSeconds)} without sending a message" else "Off", size = HeyType.Body, weight = FontWeight.SemiBold, color = if (on) HeyColors.Danger else HeyColors.Ink)
                        T(
                            if (on) "If you don't send a message for ${periodLabel(sos.afterSeconds)}, Hey deletes your chats everywhere and signs out every device. " +
                                (sos.wipeAt?.let { "Next wipe: ${longDate(it)}, ${untilText(it)}." } ?: "")
                            else "Pick a period to delete your chats everywhere if you stop using Hey, for example if your phone is taken.",
                            size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 20.sp,
                        )
                    }
                    if (on) {
                        HeyButton("I'm here", onClick = { vm.sosCheckin() }, modifier = Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter))
                        T(
                            "Resets the clock without sending a message.",
                            Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 6.dp),
                            size = HeyType.Caption, color = HeyColors.Slate, align = TextAlign.Center,
                        )
                    }
                    SectionHeader("Wipe after")
                    Column(Modifier.selectableGroup()) {
                        SOS_PERIODS.forEach { (secs, label) ->
                            ChoiceRow(
                                if (secs == 0L) label else "$label without sending a message", null,
                                selected = sos.afterSeconds == secs,
                            ) {
                                when {
                                    secs == sos.afterSeconds -> Unit
                                    secs == 0L -> vm.setSosPeriod(0L)
                                    else -> confirmOn = secs
                                }
                            }
                        }
                    }
                    SectionHeader("What a wipe deletes")
                    T(
                        "Every one-to-one message you sent or received, every group message you sent, all photos, files and voice notes in them, " +
                            "your scheduled messages and pins: on the server, on this phone and in your linked browsers. " +
                            "Your account, profile and connections stay. It can't be undone.",
                        Modifier.padding(horizontal = HeySpace.Gutter), size = HeyType.Secondary, color = HeyColors.Ink, lineHeight = 21.sp,
                    )
                    // Set apart at the bottom (a band, not a hairline), like Sign out / Delete account in Settings.
                    Spacer(Modifier.height(24.dp))
                    Box(Modifier.fillMaxWidth().height(8.dp).background(HeyColors.Ground))
                    Spacer(Modifier.height(8.dp))
                    SettingsRow(
                        Icons.Outlined.DeleteForever, "Wipe everything now", onClick = { wipeDialog = true }, danger = true,
                        subtitle = "Asks for WIPE and your PIN first",
                    )
                    Spacer(Modifier.navigationBarsPadding().height(24.dp))
                }
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }

    val secs = confirmOn
    if (secs != null) {
        ConfirmDialog(
            title = "Turn on emergency wipe?",
            body = "If you don't send a message for ${periodLabel(secs)}, Hey deletes your chats everywhere (on the server, on this phone " +
                "and in your linked browsers) and signs you out. It can't be undone. You'll get a warning a day before.",
            confirmLabel = "Turn on",
            onConfirm = { vm.setSosPeriod(secs) },
            onDismiss = { confirmOn = null },
        )
    }
    if (wipeDialog) WipeNowDialog(vm, onDismiss = { wipeDialog = false })
}

/** "Wipe everything now": type WIPE and the app-lock PIN. */
@Composable
private fun WipeNowDialog(vm: HeyViewModel, onDismiss: () -> Unit) {
    var word by remember { mutableStateOf("") }
    var pin by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    // Night 2: the PIN cool-down (Lock.kt pinWaitMs), shown as soon as the dialog opens; Wipe waits for it. During a
    // wait AppLock refuses every PIN, and this said "That isn't your PIN." to the right one.
    var misses by remember { mutableIntStateOf(0) }
    var lastWasMiss by remember { mutableStateOf(false) }
    val waitMs = pinWaitMs(vm, misses)
    val ready = word.trim() == "WIPE" && pin.length >= 4 && waitMs <= 0L
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(20.dp),
        title = { Text("Wipe everything now?", fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = HeyColors.Ink) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(
                    "Your chats are deleted everywhere and every device is signed out. This can't be undone.",
                    fontFamily = Body, fontSize = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp,
                )
                OutlinedTextField(
                    value = word,
                    onValueChange = { word = it.take(10); error = null },
                    label = { T("Type WIPE", size = 14.sp, color = HeyColors.Slate) },
                    singleLine = true,
                    textStyle = fieldText.copy(fontFamily = Mono),
                    shape = RoundedCornerShape(14.dp),
                    colors = heyFieldColors(),
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = pin,
                    onValueChange = { v -> pin = v.filter { it.isDigit() }.take(6); error = null },
                    label = { T("App lock PIN", size = 14.sp, color = HeyColors.Slate) },
                    singleLine = true,
                    textStyle = fieldText.copy(fontFamily = Mono, letterSpacing = 4.sp),
                    shape = RoundedCornerShape(14.dp),
                    colors = heyFieldColors(),
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                    modifier = Modifier.fillMaxWidth(),
                )
                PinWaitLine(vm, misses, waitMs, wrong = lastWasMiss)
                val e = error
                if (e != null) T(e, size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Danger)
            }
        },
        confirmButton = {
            // Night 3 (SEC3): tapjacking guard, as in ConfirmDialog(danger = true) — on Android 8–11 a see-through
            // overlay from another app could steer a tap onto this button. Touches through another window are dropped.
            val dialogView = LocalView.current
            DisposableEffect(dialogView) {
                val before = dialogView.filterTouchesWhenObscured
                dialogView.filterTouchesWhenObscured = true
                onDispose { dialogView.filterTouchesWhenObscured = before }
            }
            TextButton(
                onClick = {
                    if (vm.sosWipeNow(pin)) onDismiss() else {
                        pin = ""; misses++; lastWasMiss = true
                        error = if (vm.lock.cooldownRemainingMs() > 0L) null else "That isn't your PIN."
                    }
                },
                enabled = ready,
            ) { Text("Wipe everything", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = if (ready) HeyColors.Danger else HeyColors.SlateLight) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Slate) } },
    )
}

/** The blocking warning a day before the wipe (`sos_warning`): only "I'm here" (or the settings) closes it. */
@Composable
fun SosWarningDialog(vm: HeyViewModel, wipeAt: String) {
    AlertDialog(
        onDismissRequest = {},
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(20.dp),
        title = { Text("Your emergency wipe runs ${untilText(wipeAt.ifBlank { null })}", fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = HeyColors.Danger) },
        text = {
            Text(
                "You haven't sent a message for a while. If you're fine, tap I'm here and nothing is deleted.",
                fontFamily = Body, fontSize = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp,
            )
        },
        confirmButton = { TextButton(onClick = { vm.sosCheckin() }) { Text("I'm here", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Cobalt) } },
        dismissButton = {
            TextButton(onClick = { if (vm.top != Screen.Sos) vm.open(Screen.Sos) }) {
                Text("Settings", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Slate)
            }
        },
    )
}

/** After the next sign-in: "Your emergency wipe ran on {date}." */
@Composable
fun SosNoticeDialog(vm: HeyViewModel, at: String) {
    AlertDialog(
        onDismissRequest = { vm.dismissSosNotice() },
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(20.dp),
        title = { Text(vm.sosNoticeText(at), fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = HeyColors.Ink) },
        text = {
            Text(
                "Your old chats were deleted everywhere. Your account and connections are as they were; this phone has new keys, so contacts see your line was re-issued.",
                fontFamily = Body, fontSize = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp,
            )
        },
        confirmButton = { TextButton(onClick = { vm.dismissSosNotice() }) { Text("OK", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Cobalt) } },
    )
}

// ---- §6 flip to hide --------------------------------------------------------------------------------------------------

@Composable
fun FlipHideScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    var apps by remember { mutableStateOf<List<DecoyApp>?>(null) }
    LaunchedEffect(Unit) { apps = vm.decoyApps() }
    val available = vm.flipAvailable

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Flip to hide", onBack = { vm.back() })
            LazyColumn(Modifier.weight(1f).fillMaxWidth()) {
                item(key = "switch") {
                    SwitchRow(
                        Icons.Outlined.ScreenRotation, "Flip to hide", // the same icon as its row in Settings
                        if (!available) "This phone has no motion sensor"
                        else if (vm.flipEnabled) "On. Turn the phone face down to hide Hey."
                        else "Off. Turn it on, then turn the phone face down to hide Hey.",
                        checked = vm.flipEnabled && available, enabled = available,
                    ) {
                        vm.setFlipHide(it)
                        // Day 4: the same words as iOS, so the person knows to try it straight away.
                        if (it) vm.showToast("Flip to hide is on. Put the phone face down to try it.")
                    }
                }
                // Day 4: the owner could not tell how it works or when it is armed. Every rule, in order.
                if (available) {
                    item(key = "how") { SectionHeader("How it works") }
                    item(key = "steps") {
                        val hasPin = vm.lock.hasPin
                        Column(
                            Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 4.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            FlipStep("1", "With Hey open on the screen (any screen), turn the phone over so the screen faces the table, your lap or the floor.")
                            FlipStep("2", "Keep it face down for about half a second. It doesn't have to be flat: a little crooked is fine.")
                            FlipStep(
                                "3",
                                if (hasPin) "Hey locks at once and opens the decoy app you pick below (or the home screen). Nothing from your chats is left in the app switcher."
                                else "Hey opens the decoy app you pick below (or the home screen). You have no PIN yet, so Hey won't lock: set one in Settings, then App lock.",
                            )
                            FlipStep("4", if (hasPin) "To come back, open Hey and enter your PIN." else "To come back, open Hey.")
                            T(
                                "It only listens while Hey is open on the screen, so it uses no battery when Hey is closed. " +
                                    "It doesn't hide Hey during a call, so you can lay the phone down on speaker. " +
                                    "Typing /hide in any chat does the same without turning the phone.",
                                size = HeyType.Secondary, color = HeyColors.Slate,
                            )
                        }
                    }
                }
                item(key = "header") { SectionHeader("Decoy app") }
                item(key = "home") {
                    DecoyRow(null, "Home screen", vm.decoyPackage == null) { vm.setDecoy(null, null) }
                }
                val list = apps
                if (list == null) {
                    item(key = "loading") { SkeletonList(count = 6, avatar = false, lines = 1, label = "Loading apps…") }
                } else {
                    items(list, key = { it.packageName }) { a ->
                        DecoyRow(a, a.label, vm.decoyPackage == a.packageName) { vm.setDecoy(a.packageName, a.label) }
                    }
                }
                item(key = "end") { Spacer(Modifier.navigationBarsPadding().height(24.dp)) }
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }
}

@Composable
private fun FlipStep(number: String, text: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
        Box(Modifier.size(24.dp).clip(CircleShape).background(HeyColors.CobaltSoft), contentAlignment = Alignment.Center) {
            T(number, size = HeyType.Secondary, color = HeyColors.Cobalt, weight = FontWeight.SemiBold)
        }
        T(text, Modifier.weight(1f), size = HeyType.Body, color = HeyColors.Ink)
    }
}

@Composable
private fun DecoyRow(app: DecoyApp?, label: String, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .selectable(selected = selected, role = Role.RadioButton, onClick = onClick)
            .heightIn(min = 60.dp)
            .padding(horizontal = HeySpace.Gutter, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        val icon = app?.icon
        if (icon != null) {
            Image(icon, contentDescription = null, modifier = Modifier.size(40.dp))
        } else {
            Box(Modifier.size(40.dp).clip(CircleShape).background(HeyColors.Ground), contentAlignment = Alignment.Center) {
                Icon(Icons.Outlined.Home, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(22.dp))
            }
        }
        T(label, Modifier.weight(1f), size = HeyType.Body, color = HeyColors.Ink, maxLines = 1)
        RadioButton(selected = selected, onClick = null, colors = RadioButtonDefaults.colors(selectedColor = HeyColors.Cobalt, unselectedColor = HeyColors.Slate))
    }
}

// ---- §7 scheduled messages ---------------------------------------------------------------------------------------------

@Composable
fun ScheduledScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(Unit) { vm.refreshScheduled() }
    var actions by remember { mutableStateOf<ScheduledItem?>(null) }
    var confirmCancel by remember { mutableStateOf<ScheduledItem?>(null) }
    val items = vm.scheduledItems

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Scheduled messages", onBack = { vm.back() })
            when {
                !vm.scheduledLoaded && items.isEmpty() -> Loading()
                items.isEmpty() -> EmptyState(Icons.Outlined.Schedule, "Nothing scheduled", "Long-press send in a chat, or type /schedule, to send a message later.")
                else -> LazyColumn(Modifier.weight(1f).fillMaxWidth()) {
                    items(items, key = { it.id }) { s ->
                        ListRow(
                            title = { RowTitle(s.chatName) },
                            subtitle = { RowSubtitle(s.preview) },
                            leading = {
                                Box(Modifier.size(HeySpace.ListAvatar).clip(CircleShape).background(HeyColors.CobaltSoft), contentAlignment = Alignment.Center) {
                                    Icon(Icons.Outlined.Schedule, contentDescription = null, tint = HeyColors.Cobalt, modifier = Modifier.size(HeySpace.Icon))
                                }
                            },
                            trailing = { T(scheduleLabel(s.deliverAt), size = HeyType.Caption, color = HeyColors.Slate, maxLines = 1) },
                            onClick = { actions = s },
                            onLongClick = { actions = s },
                        )
                    }
                    item(key = "end") { Spacer(Modifier.navigationBarsPadding().height(24.dp)) }
                }
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }

    val a = actions
    if (a != null) {
        HeySheet(onDismiss = { actions = null }) {
            T(
                "${a.chatName} · ${scheduleLabel(a.deliverAt)}",
                Modifier.padding(horizontal = HeySpace.Gutter, vertical = 4.dp), size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink, maxLines = 1,
            )
            SettingsRow(Icons.AutoMirrored.Outlined.Send, "Send now", onClick = { actions = null; vm.sendScheduledNow(a.ref, a.id) })
            SettingsRow(Icons.Outlined.ChatBubbleOutline, "Open chat", onClick = {
                actions = null
                val gid = a.ref.groupId
                val uid = a.ref.userId
                if (gid != null) vm.open(Screen.GroupChat(gid)) else if (uid != null) vm.open(Screen.Chat(uid))
            })
            SettingsRow(Icons.Outlined.DeleteForever, "Cancel message", onClick = { actions = null; confirmCancel = a }, danger = true)
        }
    }
    val c = confirmCancel
    if (c != null) ScheduledCancelDialog(vm, c.ref, c.id, onDismiss = { confirmCancel = null })
}

/** Cancelling a scheduled message deletes it: confirm first. */
@Composable
fun ScheduledCancelDialog(vm: HeyViewModel, ref: ChatRef, messageId: Long, onDismiss: () -> Unit) {
    ConfirmDialog(
        title = "Cancel this message?",
        body = "It won't be sent and is deleted from the server.",
        confirmLabel = "Cancel message",
        onConfirm = { vm.cancelScheduled(ref, messageId) },
        onDismiss = onDismiss,
    )
}

/** Under one of my scheduled bubbles: when it goes, and Send now / Cancel. */
@Composable
fun ScheduledActions(deliverAt: String?, onSendNow: () -> Unit, onCancel: () -> Unit, modifier: Modifier = Modifier) {
    Row(
        modifier.padding(top = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Icon(Icons.Outlined.Schedule, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(14.dp))
        T("Scheduled · ${scheduleLabel(deliverAt)}", size = HeyType.Caption, color = HeyColors.Slate, maxLines = 1)
        TextButton(onClick = onSendNow) { Text("Send now", fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, color = HeyColors.Cobalt) }
        TextButton(onClick = onCancel) { Text("Cancel", fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 13.sp, color = HeyColors.Danger) }
    }
}

// ---- Settings rows shared by Settings and Privacy & encryption --------------------------------------------------------

/** "Notifications · Hidden" + its picker sheet (§3). */
@Composable
fun NotificationSettingRow(vm: HeyViewModel) {
    var open by remember { mutableStateOf(false) }
    SettingsRow(
        Icons.Outlined.VisibilityOff, "Notification previews",
        onClick = { open = true },
        // Night 3: say what each choice shows, not just its name ("Hidden" — what is?).
        subtitle = if (vm.notifyMode == HeyViewModel.NOTIFY_SENDER) "Sender only · never the message text" else "Hidden · pop-ups say only “New message”",
    )
    if (open) {
        HeySheet(onDismiss = { open = false }) {
            T("Notification previews", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 4.dp), size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink)
            Column(Modifier.selectableGroup()) {
                ChoiceRow("Hidden", "“New message”, nothing else", selected = vm.notifyMode != HeyViewModel.NOTIFY_SENDER) {
                    vm.chooseNotifyMode(HeyViewModel.NOTIFY_HIDDEN); open = false
                }
                ChoiceRow("Sender only", "Who it's from, never what it says", selected = vm.notifyMode == HeyViewModel.NOTIFY_SENDER) {
                    vm.chooseNotifyMode(HeyViewModel.NOTIFY_SENDER); open = false
                }
            }
            T(
                "Message text never appears in a pop-up. Messages sent with /silent don't pop up at all.",
                Modifier.padding(horizontal = HeySpace.Gutter, vertical = 8.dp), size = HeyType.Secondary, color = HeyColors.Slate,
            )
        }
    }
}

/** "Voice mask · Off" + its picker sheet (§2). */
@Composable
fun VoiceMaskSettingRow(vm: HeyViewModel) {
    var open by remember { mutableStateOf(false) }
    SettingsRow(
        Icons.Outlined.TheaterComedy, "Voice mask",
        onClick = { open = true },
        subtitle = "${vm.voiceStyle.label} · for voice notes and calls",
    )
    if (open) {
        MaskSheet(
            vm.voiceStyle,
            footnote = "For voice notes and calls. Your voice is changed on this phone before it's encrypted; the original isn't kept.",
            onPick = { vm.setVoiceMask(it); open = false },
            onDismiss = { open = false },
        )
    }
}
