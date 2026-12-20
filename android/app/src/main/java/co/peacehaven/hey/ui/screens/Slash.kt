package co.peacehaven.hey.ui.screens

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Block
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Link
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.PushPin
import androidx.compose.material.icons.outlined.Remove
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material.icons.outlined.Timer
import androidx.compose.material.icons.outlined.Warning
import androidx.compose.material3.Icon
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.ChatNotice
import co.peacehaven.hey.ChatRef
import co.peacehaven.hey.DisappearOptions
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.links.LinkAnalyser
import co.peacehaven.hey.links.LinkReport
import co.peacehaven.hey.links.LinkSpan
import co.peacehaven.hey.links.Verdict
import co.peacehaven.hey.net.ApiError
import co.peacehaven.hey.net.GroupMessage
import co.peacehaven.hey.net.Message
import co.peacehaven.hey.net.parseTime
import co.peacehaven.hey.radiusLabel
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono
import co.peacehaven.hey.voice.VoiceStyle
import kotlinx.coroutines.launch
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/*
 * Hey 5.1 chat tools (hey-server/FEATURES-5.1.md), shared by one-to-one chats and groups: the slash command palette
 * (§4), and the sheets the commands and the ⋮ menu open — disappearing timer (§1), voice mask (§2), scheduler (§7),
 * location lock (§8), link check (§9) — plus the pin bar, link chips and small pills.
 */

// ---- slash commands -------------------------------------------------------------------------------------------------

class SlashCommand(val name: String, val description: String)

val SlashCommands: List<SlashCommand> = listOf(
    SlashCommand("/pin", "Pin the last message at the top of the chat for everyone"),
    SlashCommand("/unpin", "Remove the pinned message"),
    SlashCommand("/disappear", "Disappearing messages: off · 5m · 1h · 24h · 7d"),
    SlashCommand("/schedule", "Send later (/schedule 18:30 text)"),
    SlashCommand("/silent", "Send without a notification (/silent text)"),
    SlashCommand("/mask", "Pick a voice style for voice notes and calls"),
    SlashCommand("/viewonce", "Send a view-once photo"),
    SlashCommand("/locate", "Lock this chat to where you are now"),
    SlashCommand("/check", "Check a link before opening it (/check https://…)"),
    SlashCommand("/clear", "Clear this chat on this phone only"),
    SlashCommand("/sos", "Emergency wipe settings"),
    SlashCommand("/hide", "Go to your decoy app right now"),
    SlashCommand("/help", "List the commands"),
)

/** The palette's filter while the composer holds a command being typed ("/" … no space yet), else null. */
fun slashFilter(text: String): String? =
    if (text.startsWith("/") && text.none { it == ' ' || it == '\n' }) text.lowercase() else null

/** The sheets a chat can show over itself. */
sealed interface ToolSheet {
    data object Disappear : ToolSheet
    data object Mask : ToolSheet
    data object Locate : ToolSheet
    data object Help : ToolSheet
    data object Clear : ToolSheet
    data class Schedule(val text: String, val time: LocalTime? = null) : ToolSheet
    data class Link(val url: String) : ToolSheet
}

/** What a chat screen gives the commands it can't do itself. */
class ChatToolHost(
    val ref: ChatRef,
    /** Opens the view-once photo picker; null where view-once isn't possible (groups, "Message yourself"). */
    val onViewOnce: (() -> Unit)?,
    /** Sends text the normal way (used by /silent). */
    val sendText: (text: String, silent: Boolean) -> Unit,
)

private fun disappearArg(arg: String): Int? = when (arg.lowercase().replace(" ", "")) {
    "off", "0", "no" -> 0
    "5m", "5min", "5mins", "5minutes" -> 300
    "1h", "1hr", "1hour", "60m" -> 3600
    "24h", "1d", "1day", "24hours" -> 86_400
    "7d", "1w", "7days", "1week" -> 604_800
    else -> null
}

/**
 * Runs [text] as a slash command if it is one. True = handled (the composer is cleared and nothing is sent as text).
 * A command that needs text to go with it (/silent, /check) and has none puts itself back in the composer.
 */
fun runSlash(vm: HeyViewModel, host: ChatToolHost, text: String, setText: (String) -> Unit, show: (ToolSheet) -> Unit): Boolean {
    val t = text.trim()
    if (!t.startsWith("/")) return false
    val name = t.takeWhile { it != ' ' && it != '\n' }.lowercase()
    if (SlashCommands.none { it.name == name }) return false
    val arg = t.drop(name.length).trim()
    setText("")
    when (name) {
        "/pin" -> vm.pinLast(host.ref)
        "/unpin" -> vm.unpin(host.ref)
        "/disappear" -> {
            val s = disappearArg(arg)
            when {
                arg.isEmpty() -> show(ToolSheet.Disappear)
                s == null -> { vm.showToast("Use off, 5m, 1h, 24h or 7d"); show(ToolSheet.Disappear) }
                else -> vm.setDisappearing(host.ref, s)
            }
        }
        "/schedule" -> {
            val m = Regex("""^(\d{1,2})[:.](\d{2})(?:\s+(.*))?$""", RegexOption.DOT_MATCHES_ALL).find(arg)
            val h = m?.groupValues?.get(1)?.toIntOrNull()
            val min = m?.groupValues?.get(2)?.toIntOrNull()
            if (m != null && h != null && min != null && h in 0..23 && min in 0..59) {
                show(ToolSheet.Schedule(m.groupValues[3].trim(), LocalTime.of(h, min)))
            } else {
                show(ToolSheet.Schedule(arg))
            }
        }
        "/silent" -> if (arg.isEmpty()) setText("/silent ") else host.sendText(arg, true)
        "/mask" -> show(ToolSheet.Mask)
        "/viewonce" -> host.onViewOnce?.invoke() ?: vm.showToast("View-once photos are for one-to-one chats")
        "/locate" -> show(ToolSheet.Locate)
        "/check" -> if (arg.isEmpty()) setText("/check ") else show(ToolSheet.Link(arg))
        "/clear" -> show(ToolSheet.Clear)
        "/sos" -> vm.open(Screen.Sos)
        "/hide" -> vm.hideNow()
        "/help" -> show(ToolSheet.Help)
    }
    return true
}

/** The command list above the composer, filtered by what has been typed. Tap a row to run it. */
@Composable
fun SlashPalette(filter: String, onPick: (SlashCommand) -> Unit) {
    val shown = SlashCommands.filter { it.name.startsWith(filter) }
    if (shown.isEmpty()) return
    Column(
        Modifier
            .fillMaxWidth()
            .heightIn(max = 280.dp)
            .background(HeyColors.Surface)
            .verticalScroll(rememberScrollState())
            .padding(vertical = 4.dp),
    ) {
        shown.forEach { c -> CommandRow(c) { onPick(c) } }
    }
}

@Composable
private fun CommandRow(c: SlashCommand, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clickable(role = Role.Button, onClickLabel = "Run ${c.name}", onClick = onClick)
            .heightIn(min = 48.dp)
            .padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        T(c.name, Modifier.width(96.dp), size = 15.sp, weight = FontWeight.SemiBold, family = Mono, color = HeyColors.Ink, maxLines = 1)
        T(c.description, Modifier.weight(1f), size = HeyType.Secondary, color = HeyColors.Slate, maxLines = 2)
    }
}

/** A palette pick: commands that act at once run; the ones that take text put themselves in the composer. */
fun pickSlash(vm: HeyViewModel, host: ChatToolHost, c: SlashCommand, setText: (String) -> Unit, show: (ToolSheet) -> Unit) {
    when (c.name) {
        "/silent", "/check" -> setText(c.name + " ")
        else -> runSlash(vm, host, c.name, setText, show)
    }
}

// ---- the 48 dp round composer button with a long-press (mic → voice mask, send → schedule) ------------------------

@Composable
fun HoldButton(icon: ImageVector, label: String, longLabel: String, onTap: () -> Unit, onHold: () -> Unit, enabled: Boolean = true) {
    val haptics = LocalHapticFeedback.current
    val click by rememberUpdatedState(onTap)
    val long by rememberUpdatedState(onHold)
    val on by rememberUpdatedState(enabled)
    Box(
        Modifier
            .size(48.dp)
            .clip(CircleShape)
            .background(if (enabled) HeyColors.Ink else HeyColors.Ink.copy(alpha = 0.3f))
            .pointerInput(Unit) {
                detectTapGestures(
                    onTap = { if (on) click() },
                    onLongPress = {
                        if (on) {
                            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                            long()
                        }
                    },
                )
            }
            .semantics {
                role = Role.Button
                contentDescription = label
                onClick(label) { if (on) click(); on }
                onLongClick(longLabel) { if (on) long(); on }
            },
        contentAlignment = Alignment.Center,
    ) { Icon(icon, contentDescription = null, tint = Color.White, modifier = Modifier.size(22.dp)) }
}

// ---- pills, pin bar, lock view ------------------------------------------------------------------------------------

/** A centred system pill on the wallpaper ("Aarav turned on disappearing messages · 24 hours"). */
@Composable
fun NoticePill(text: String, modifier: Modifier = Modifier, danger: Boolean = false) {
    // 7.3 §B: a camera on a view-once photo is Hey's danger red, not a quiet grey pill — it has to be seen.
    val tint = if (danger) HeyColors.Danger else HeyColors.Slate
    Box(modifier.fillMaxWidth().padding(vertical = 6.dp), contentAlignment = Alignment.Center) {
        Row(
            Modifier.widthIn(max = 320.dp).clip(RoundedCornerShape(10.dp))
                .background(if (danger) HeyColors.DangerBg else HeyColors.Surface.copy(alpha = 0.9f))
                .padding(horizontal = 10.dp, vertical = if (danger) 7.dp else 5.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Icon(
                if (danger) Icons.Outlined.Warning else Icons.Outlined.Timer,
                contentDescription = null, tint = tint, modifier = Modifier.size(if (danger) 15.dp else 13.dp),
            )
            T(
                text,
                size = if (danger) HeyType.Secondary else HeyType.Caption,
                weight = if (danger) FontWeight.SemiBold else FontWeight.Medium,
                color = tint, align = TextAlign.Center,
            )
        }
    }
}

/** The pinned message under the chat header (§4): tap to jump to it, × to unpin. */
@Composable
fun PinBar(text: String, onOpen: () -> Unit, onUnpin: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .background(HeyColors.Surface)
            .clickable(role = Role.Button, onClickLabel = "Go to the pinned message", onClick = onOpen)
            .padding(start = HeySpace.Gutter, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Icon(Icons.Outlined.PushPin, contentDescription = null, tint = HeyColors.Cobalt, modifier = Modifier.size(18.dp))
        Column(Modifier.weight(1f).padding(vertical = 8.dp)) {
            T("Pinned message", size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Cobalt, maxLines = 1)
            T(text, size = HeyType.Secondary, color = HeyColors.Ink, maxLines = 1)
        }
        IconBtn(Icons.Outlined.Close, "Unpin", onUnpin, tint = HeyColors.Slate, size = 44.dp)
    }
}

/** In place of a location-locked chat when the phone isn't at the place (§8). */
@Composable
fun PlaceLockedView(vm: HeyViewModel, modifier: Modifier = Modifier) {
    Column(
        modifier.fillMaxWidth().padding(horizontal = 32.dp, vertical = 48.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Box(Modifier.size(64.dp).clip(CircleShape).background(HeyColors.Surface), contentAlignment = Alignment.Center) {
            Icon(Icons.Outlined.LocationOn, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(28.dp))
        }
        T("This chat opens only at the place you chose.", size = HeyType.Body, weight = FontWeight.SemiBold, color = HeyColors.Ink, align = TextAlign.Center)
        HeyButton(if (vm.placeChecking) "Checking…" else "Check again", onClick = { vm.checkPlaces() }, enabled = !vm.placeChecking, small = true, variant = Variant.OUTLINE)
    }
}

// ---- links inside messages ----------------------------------------------------------------------------------------

private val SafeOnDark = Color(0xFF8FE0B4)
private val CautionOnDark = Color(0xFFFFD27A)
private val DangerOnDark = Color(0xFFFF9C92)

fun verdictColor(v: Verdict, onDark: Boolean): Color = when (v) {
    Verdict.SAFE -> if (onDark) SafeOnDark else HeyColors.Success
    Verdict.CAUTION -> if (onDark) CautionOnDark else HeyColors.Warn
    Verdict.DANGER -> if (onDark) DangerOnDark else HeyColors.Danger
}

fun verdictIcon(v: Verdict): ImageVector = when (v) {
    Verdict.SAFE -> Icons.Outlined.Shield
    Verdict.CAUTION -> Icons.Outlined.Warning
    Verdict.DANGER -> Icons.Outlined.Block
}

/** [text] with every link drawn as a link (the tap target is the chip under the text, which checks it first). */
fun linkified(text: String, links: List<LinkSpan>, linkColor: Color): AnnotatedString = buildAnnotatedString {
    var at = 0
    for (l in links) {
        if (l.start < at) continue
        append(text.substring(at, l.start))
        withStyle(SpanStyle(color = linkColor, textDecoration = TextDecoration.Underline)) { append(text.substring(l.start, l.end)) }
        at = l.end
    }
    append(text.substring(at))
}

/** One chip per link found in a message: shield (green / amber / red) + the website. Tap → the check sheet. */
@Composable
fun LinkChips(links: List<LinkSpan>, onDark: Boolean, onCheck: (String) -> Unit, modifier: Modifier = Modifier) {
    if (links.isEmpty()) return
    Column(modifier, verticalArrangement = Arrangement.spacedBy(4.dp)) {
        links.take(5).forEach { l ->
            val r = remember(l.url) { LinkAnalyser.analyse(l.url) }
            val tint = verdictColor(r.verdict, onDark)
            val where = r.unicodeHost.ifBlank { r.scheme + ":" }
            Row(
                Modifier
                    .clip(RoundedCornerShape(10.dp))
                    .background(if (onDark) Color.White.copy(alpha = 0.10f) else HeyColors.Ground)
                    .clickable(role = Role.Button, onClickLabel = "Check this link") { onCheck(l.url) }
                    .semantics { contentDescription = "${r.verdict.label}: $where. Tap to check it before opening." }
                    .padding(horizontal = 8.dp, vertical = 5.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Icon(verdictIcon(r.verdict), contentDescription = null, tint = tint, modifier = Modifier.size(15.dp))
                T(where, size = 13.sp, weight = FontWeight.Medium, color = if (onDark) Color.White else HeyColors.Ink, maxLines = 1)
            }
        }
    }
}

// ---- the sheets ---------------------------------------------------------------------------------------------------

/** Renders whichever [sheet] is open for [ref]. [onMask] receives the picked voice style. */
@Composable
fun ChatToolSheets(vm: HeyViewModel, host: ChatToolHost, sheet: ToolSheet?, show: (ToolSheet) -> Unit, close: () -> Unit) {
    when (sheet) {
        null -> Unit
        ToolSheet.Disappear -> DisappearSheet(vm, host.ref, close)
        ToolSheet.Mask -> MaskSheet(vm.voiceStyle, footnote = "Applies to voice notes and calls. Recordings are changed on this phone before they're encrypted.", onPick = { vm.setVoiceMask(it); close() }, onDismiss = close)
        ToolSheet.Locate -> LocateSheet(vm, host.ref, close)
        ToolSheet.Help -> HelpSheet(onPick = { c -> close(); pickSlash(vm, host, c, { t -> if (t.isNotEmpty()) vm.showToast("Type ${t.trim()} followed by the text") }, show) }, onDismiss = close)
        ToolSheet.Clear -> ConfirmDialog(
            title = "Clear this chat?",
            body = "Messages disappear from this phone only. Everyone else keeps theirs.",
            confirmLabel = "Clear",
            onConfirm = { vm.clearChat(host.ref) },
            onDismiss = close,
        )
        is ToolSheet.Schedule -> ScheduleSheet(sheet.text, sheet.time, onSchedule = { text, at -> vm.scheduleText(host.ref, text, at); close() }, onDismiss = close)
        is ToolSheet.Link -> LinkCheckSheet(vm, sheet.url, close)
    }
}

@Composable
private fun SheetHeading(text: String) {
    T(text, Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 4.dp, bottom = 8.dp).semantics { heading() }, size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink)
}

@Composable
private fun SheetNote(text: String) {
    T(text, Modifier.padding(horizontal = HeySpace.Gutter, vertical = 6.dp), size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 19.sp)
}

/** A radio row aligned with settings rows. */
@Composable
fun ChoiceRow(label: String, detail: String?, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .selectable(selected = selected, role = Role.RadioButton, onClick = onClick)
            .heightIn(min = 56.dp)
            .padding(horizontal = HeySpace.Gutter),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(20.dp),
    ) {
        RadioButton(selected = selected, onClick = null, colors = RadioButtonDefaults.colors(selectedColor = HeyColors.Cobalt, unselectedColor = HeyColors.Slate))
        Column(Modifier.weight(1f)) {
            T(label, size = HeyType.Body, color = HeyColors.Ink)
            if (detail != null) T(detail, size = HeyType.Secondary, color = HeyColors.Slate, maxLines = 2)
        }
    }
}

@Composable
private fun DisappearSheet(vm: HeyViewModel, ref: ChatRef, close: () -> Unit) {
    val current = vm.disappearingOf(ref)
    val g = ref.groupId?.let { vm.group(it) }
    val canChange = g == null || g.isAdmin
    HeySheet(onDismiss = close) {
        SheetHeading("Disappearing messages")
        Column(Modifier.selectableGroup()) {
            DisappearOptions.forEach { (secs, label) ->
                ChoiceRow(label, null, selected = current == secs) {
                    if (canChange && current != secs) vm.setDisappearing(ref, secs)
                    else if (!canChange) vm.showToast("Only admins can change disappearing messages")
                    close()
                }
            }
        }
        SheetNote("New messages disappear for everyone after this time. It doesn't stop anyone from copying or photographing a message.")
    }
}

/** Voice styles (§2). Used for the default (chats, Settings) and for one call (the call screen). */
@Composable
fun MaskSheet(current: VoiceStyle, footnote: String?, onPick: (VoiceStyle) -> Unit, onDismiss: () -> Unit) {
    HeySheet(onDismiss = onDismiss) {
        SheetHeading("Voice mask")
        Column(Modifier.selectableGroup()) {
            VoiceStyle.entries.forEach { s -> ChoiceRow(s.label, s.detail, selected = current == s) { onPick(s) } }
        }
        if (footnote != null) SheetNote(footnote)
    }
}

@Composable
private fun HelpSheet(onPick: (SlashCommand) -> Unit, onDismiss: () -> Unit) {
    HeySheet(onDismiss = onDismiss) {
        SheetHeading("Commands")
        SheetNote("Type / at the start of a message. Commands run on this phone and are never sent.")
        Column(Modifier.heightIn(max = 480.dp).verticalScroll(rememberScrollState())) {
            SlashCommands.forEach { c -> CommandRow(c) { onPick(c) } }
        }
    }
}

private val RADII = listOf(100, 500, 2000)

@Composable
private fun LocateSheet(vm: HeyViewModel, ref: ChatRef, close: () -> Unit) {
    val existing = vm.placeLocks[ref.key]
    var radius by remember { mutableIntStateOf(existing?.radiusM ?: 500) }
    var pending by remember { mutableStateOf<(() -> Unit)?>(null) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        val run = pending
        pending = null
        if (result.values.any { it }) run?.invoke() else vm.showToast("Location is needed to lock a chat to a place")
    }
    fun withLocation(action: () -> Unit) {
        if (vm.locator.allowed()) action()
        else {
            pending = action
            permission.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
        }
    }
    HeySheet(onDismiss = close) {
        SheetHeading(if (existing == null) "Lock to this place" else "Location lock")
        if (existing == null) {
            Column(Modifier.selectableGroup()) {
                RADII.forEach { r -> ChoiceRow("Within ${radiusLabel(r)}", null, selected = radius == r) { radius = r } }
            }
            SheetNote("Elsewhere, this chat is hidden on this phone and its notifications stay silent. It isn't encryption, and it isn't sent to anyone.")
            HeyButton(
                if (vm.placeChecking) "Finding you…" else "Lock to where I am now",
                onClick = { withLocation { vm.lockToHere(ref, radius); close() } },
                enabled = !vm.placeChecking,
                icon = Icons.Outlined.LocationOn,
                modifier = Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
            )
        } else {
            SheetNote("This chat opens only within ${radiusLabel(existing.radiusM)} of the place you chose. You can remove the lock only there.")
            HeyButton(
                if (vm.placeChecking) "Checking…" else "Remove lock",
                onClick = { withLocation { vm.removePlaceLock(ref); close() } },
                enabled = !vm.placeChecking,
                variant = Variant.DANGER,
                modifier = Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
            )
        }
    }
}

// ---- scheduler (§7) -------------------------------------------------------------------------------------------------

private val DayFmt = DateTimeFormatter.ofPattern("EEE d")

/** Round up to the next 5 minutes, at least [ahead] minutes from now. */
private fun defaultTime(ahead: Long): LocalTime {
    val t = LocalTime.now().plusMinutes(ahead)
    val m = ((t.minute + 4) / 5) * 5
    return if (m >= 60) t.withMinute(0).plusHours(1).withSecond(0).withNano(0) else t.withMinute(m).withSecond(0).withNano(0)
}

@Composable
fun ScheduleSheet(initialText: String, initialTime: LocalTime?, onSchedule: (String, Instant) -> Unit, onDismiss: () -> Unit) {
    val zone = ZoneId.systemDefault()
    val today = remember { LocalDate.now(zone) }
    var text by remember { mutableStateOf(initialText) }
    val start = remember { initialTime ?: defaultTime(60) }
    var dayOffset by remember {
        // "/schedule 08:00" late in the evening (or a default that passed midnight) means tomorrow
        mutableIntStateOf(if (!today.atTime(start).atZone(zone).toInstant().isAfter(Instant.now().plusSeconds(60))) 1 else 0)
    }
    var hour by remember { mutableIntStateOf(start.hour) }
    var minute by remember { mutableIntStateOf(start.minute) }
    val at = today.plusDays(dayOffset.toLong()).atTime(hour, minute).atZone(zone).toInstant()
    val now = Instant.now()
    val problem = when {
        at.isBefore(now.plusSeconds(60)) -> "Pick a time at least a minute from now"
        at.isAfter(now.plusSeconds(7L * 86_400)) -> "You can schedule up to 7 days ahead"
        else -> null
    }
    HeySheet(onDismiss = onDismiss) {
        Column(Modifier.fillMaxWidth().imePadding()) {
            SheetHeading("Send later")
            Box(
                Modifier.padding(horizontal = HeySpace.Gutter).fillMaxWidth().heightIn(min = 52.dp).clip(RoundedCornerShape(14.dp))
                    .background(HeyColors.Ground).padding(horizontal = 16.dp, vertical = 14.dp),
            ) {
                if (text.isEmpty()) T("Message", size = HeyType.Body, color = HeyColors.Slate, maxLines = 1) // Slate on Ground: 5.41:1 (SlateLight was 4.34:1, A6)
                BasicTextField(
                    value = text,
                    onValueChange = { text = it.take(8000) },
                    textStyle = TextStyle(fontFamily = Body, fontSize = 16.sp, lineHeight = 22.sp, color = HeyColors.Ink),
                    maxLines = 4,
                    cursorBrush = SolidColor(HeyColors.Cobalt),
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                    modifier = Modifier.fillMaxWidth().semantics { contentDescription = "Message to send later" },
                )
            }
            Row(
                Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = HeySpace.Gutter, vertical = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                for (d in 0..7) {
                    val label = when (d) { 0 -> "Today"; 1 -> "Tomorrow"; else -> today.plusDays(d.toLong()).format(DayFmt) }
                    val on = d == dayOffset
                    Box(
                        // Night 2: a 48 dp touch area round a pill that grows with the text (it was exactly 36 dp:
                        // under the touch minimum, and "Tomorrow" was cut at large text). Row padding 12 → 6 dp keeps
                        // the sheet the same height.
                        Modifier.minimumInteractiveComponentSize().heightIn(min = 36.dp).clip(CircleShape).background(if (on) HeyColors.Ink else HeyColors.Ground)
                            .selectable(selected = on, role = Role.Tab) { dayOffset = d }.padding(horizontal = 14.dp),
                        contentAlignment = Alignment.Center,
                    ) { T(label, size = HeyType.Secondary, weight = FontWeight.Medium, color = if (on) Color.White else HeyColors.Ink, maxLines = 1) }
                }
            }
            Row(
                Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
            ) {
                Stepper("%02d".format(hour), "hour", onMinus = { hour = (hour + 23) % 24 }, onPlus = { hour = (hour + 1) % 24 })
                T(":", Modifier.padding(horizontal = 8.dp), size = 28.sp, family = Mono, color = HeyColors.Ink)
                Stepper("%02d".format(minute), "minutes", onMinus = { minute = if (minute % 5 != 0) minute / 5 * 5 else (minute + 55) % 60 }, onPlus = { minute = (minute / 5 * 5 + 5) % 60 })
            }
            T(
                problem ?: "Sends ${co.peacehaven.hey.scheduleLabel(at.toString())}. It's encrypted now, for the devices they use today.",
                Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
                size = HeyType.Secondary, color = if (problem != null) HeyColors.Danger else HeyColors.Slate, align = TextAlign.Center,
            )
            HeyButton(
                "Schedule",
                onClick = { onSchedule(text, at) },
                enabled = problem == null && text.isNotBlank(),
                icon = Icons.Outlined.Schedule,
                modifier = Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 4.dp),
            )
        }
    }
}

@Composable
private fun Stepper(value: String, what: String, onMinus: () -> Unit, onPlus: () -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        IconBtn(Icons.Outlined.Remove, "Earlier $what", onMinus, tint = HeyColors.Ink)
        T(value, Modifier.width(48.dp), size = 28.sp, family = Mono, weight = FontWeight.Medium, color = HeyColors.Ink, align = TextAlign.Center)
        IconBtn(Icons.Outlined.Add, "Later $what", onPlus, tint = HeyColors.Ink)
    }
}

// ---- link check (§9) ------------------------------------------------------------------------------------------------

@Composable
fun LinkCheckSheet(vm: HeyViewModel, url: String, onDismiss: () -> Unit) {
    val report: LinkReport = remember(url) { LinkAnalyser.analyse(url) }
    val uri = LocalUriHandler.current
    val clipboard = LocalClipboardManager.current
    val scope = rememberCoroutineScope()
    var revealing by remember { mutableStateOf(false) }
    var revealed by remember { mutableStateOf<String?>(null) }
    var revealNote by remember { mutableStateOf<String?>(null) }
    var revealError by remember { mutableStateOf<String?>(null) }
    val tint = verdictColor(report.verdict, onDark = false)

    HeySheet(onDismiss = onDismiss) {
        Column(Modifier.fillMaxWidth().heightIn(max = 600.dp).verticalScroll(rememberScrollState()).padding(horizontal = HeySpace.Gutter)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Icon(verdictIcon(report.verdict), contentDescription = null, tint = tint, modifier = Modifier.size(22.dp))
                T(report.verdict.label, size = HeyType.Headline, weight = FontWeight.SemiBold, color = tint)
            }
            Spacer(Modifier.height(10.dp))
            val host = report.unicodeHost.ifBlank { report.scheme + ":" }
            T(host, size = 24.sp, weight = FontWeight.SemiBold, color = HeyColors.Ink, lineHeight = 30.sp)
            if (report.asciiHost.isNotBlank() && report.asciiHost != report.unicodeHost) {
                T(report.asciiHost, Modifier.padding(top = 2.dp), size = 14.sp, family = Mono, color = HeyColors.Slate)
            }
            T(report.url, Modifier.padding(top = 8.dp), size = 13.sp, family = Mono, color = HeyColors.Slate, maxLines = 4)
            Spacer(Modifier.height(12.dp))
            report.reasons.forEach { r ->
                Row(Modifier.padding(vertical = 3.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    T("•", size = HeyType.Body, color = tint)
                    T(r, size = HeyType.Secondary, color = HeyColors.Ink, lineHeight = 20.sp)
                }
            }
            if (report.canOpen) {
                Spacer(Modifier.height(12.dp))
                val shown = revealed
                if (shown != null) {
                    val r2 = remember(shown) { LinkAnalyser.analyse(shown) }
                    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(HeyColors.Ground).padding(12.dp)) {
                        T("It really goes to", size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Slate)
                        Row(Modifier.padding(top = 4.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Icon(verdictIcon(r2.verdict), contentDescription = r2.verdict.label, tint = verdictColor(r2.verdict, false), modifier = Modifier.size(16.dp))
                            T(r2.unicodeHost.ifBlank { shown }, size = HeyType.Body, weight = FontWeight.SemiBold, color = HeyColors.Ink)
                        }
                        T(shown, Modifier.padding(top = 2.dp), size = 12.sp, family = Mono, color = HeyColors.Slate, maxLines = 4)
                        val note = revealNote
                        if (note != null) T(note, Modifier.padding(top = 4.dp), size = HeyType.Caption, color = HeyColors.Slate)
                    }
                } else {
                    HeyButton(
                        if (revealing) "Checking…" else "Reveal real destination",
                        onClick = {
                            revealing = true
                            revealError = null
                            scope.launch {
                                try {
                                    val out = vm.resolveLink(report.openUrl)
                                    revealed = out.finalUrl ?: report.openUrl
                                    val redirects = (out.hops.size - 1).coerceAtLeast(0)
                                    revealNote = listOfNotNull(
                                        out.error?.let { "The check stopped early: $it" },
                                        if (redirects > 0) (if (redirects == 1) "1 redirect" else "$redirects redirects") else "No redirects",
                                    ).joinToString(" · ")
                                } catch (e: ApiError) {
                                    revealError = e.message ?: "Couldn't check where it leads"
                                } catch (e: Exception) {
                                    if (e is kotlinx.coroutines.CancellationException) throw e
                                    revealError = "Couldn't check where it leads"
                                } finally {
                                    revealing = false
                                }
                            }
                        },
                        enabled = !revealing,
                        variant = Variant.OUTLINE,
                        small = true,
                    )
                    T(
                        revealError ?: "Your Hey server will visit this link to see where it leads.",
                        Modifier.padding(top = 6.dp),
                        size = HeyType.Caption, color = if (revealError != null) HeyColors.Danger else HeyColors.Slate,
                    )
                }
            }
            Spacer(Modifier.height(16.dp))
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                HeyButton("Cancel", onClick = onDismiss, variant = Variant.OUTLINE, modifier = Modifier.weight(1f))
                HeyButton(
                    "Copy",
                    onClick = { clipboard.setText(AnnotatedString(report.url)); vm.showToast("Link copied"); onDismiss() },
                    variant = Variant.OUTLINE,
                    icon = Icons.Outlined.ContentCopy,
                    modifier = Modifier.weight(1f),
                )
                if (report.canOpen) {
                    HeyButton(
                        "Open link",
                        onClick = {
                            onDismiss()
                            runCatching { uri.openUri(report.openUrl) }.onFailure { vm.showToast("No app here can open this link") }
                        },
                        variant = if (report.verdict == Verdict.DANGER) Variant.DANGER else Variant.PRIMARY,
                        icon = Icons.Outlined.Link,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}

// ---- pills between messages, voice labels -----------------------------------------------------------------------

/** Where each pill goes: before the first message sent after it, or after the last message. */
class NoticeSlots(val before: Map<Long, List<ChatNotice>>, val after: List<ChatNotice>)

private fun slotBy(times: List<Pair<Long, Long>>, notices: List<ChatNotice>): NoticeSlots {
    if (notices.isEmpty()) return NoticeSlots(emptyMap(), emptyList())
    val before = HashMap<Long, MutableList<ChatNotice>>()
    val after = ArrayList<ChatNotice>()
    for (n in notices.sortedBy { it.at }) {
        val hit = times.firstOrNull { it.second > n.at }
        if (hit == null) after.add(n) else before.getOrPut(hit.first) { mutableListOf() }.add(n)
    }
    return NoticeSlots(before, after)
}

fun slotNotices(messages: List<Message>, notices: List<ChatNotice>): NoticeSlots =
    slotBy(messages.filter { !it.scheduled }.map { it.id to (parseTime(it.createdAt)?.toEpochMilli() ?: 0L) }, notices)

fun slotGroupNotices(messages: List<GroupMessage>, notices: List<ChatNotice>): NoticeSlots =
    slotBy(messages.filter { !it.scheduled }.map { it.id to (parseTime(it.createdAt)?.toEpochMilli() ?: 0L) }, notices)

/** "Deep" for "deep"; a style this version doesn't know keeps its own name. */
fun voiceLabel(id: String): String = VoiceStyle.of(id).takeIf { it != VoiceStyle.OFF }?.label ?: id.replaceFirstChar { it.uppercase() }

/** A small lock row used inside sheets that explain what a feature is not. */
@Composable
fun QuietLine(text: String, icon: ImageVector = Icons.Outlined.Lock) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Icon(icon, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(14.dp))
        T(text, size = HeyType.Caption, color = HeyColors.Slate)
    }
}

/** Full-height stand-in while something loads. */
@Composable
fun Loading(text: String = "Loading…") {
    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { T(text, size = HeyType.Secondary, color = HeyColors.Slate) }
}
