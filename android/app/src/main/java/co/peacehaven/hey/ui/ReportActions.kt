package co.peacehaven.hey.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.LockOpen
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.crypto.Opened
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

/*
 * Night 2 — Report (Google Play UGC policy; App Store 1.2 on iPhone). Android had Block but no way to report.
 *
 * `POST /api/reports {"user_id","group_id"?,"reason","note","messages":[{"id","kind","text","sent_at"}]}` → 201,
 * the same body the iPhone sends (ios/Hey/UI/Screens/AppModel+Screens.swift, server/app/routers/reports.py):
 *  - reason: spam | harassment | illegal | other;
 *  - note: trimmed, at most 2000 characters ("" when none — iOS always sends it);
 *  - messages: the ONE message long-pressed, or else the reported person's last 10 in this chat (deleted, scheduled
 *    and system messages left out), as this phone decrypted them — the reporter is told so before sending. Never
 *    anybody else's messages. At most 20, text at most 4000 characters (server limits).
 *  - group_id only for a report made from a group chat (left out of the JSON otherwise: `explicitNulls = false`).
 */

/** Why someone is reported. [wire] is the server's value; [label] the words, as on iPhone. */
enum class ReportReason(val wire: String, val label: String) {
    SPAM("spam", "Spam or scam"),
    HARASSMENT("harassment", "Harassment or bullying"),
    ILLEGAL("illegal", "Illegal content"),
    OTHER("other", "Something else"),
}

/** One disclosed message: `{"id","kind","text","sent_at"}`. */
@Serializable
data class ReportMessageIn(
    val id: Long,
    val kind: String,
    val text: String,
    @SerialName("sent_at") val sentAt: String? = null,
)

/** The `POST /api/reports` body. */
@Serializable
data class ReportIn(
    @SerialName("user_id") val userId: String,
    @SerialName("group_id") val groupId: String? = null,
    val reason: String,
    val note: String,
    val messages: List<ReportMessageIn>,
)

/** Who is being reported, from where. [groupId] = from a group chat; [selected] = one long-pressed message. */
data class ReportTarget(val userId: String, val name: String, val groupId: String? = null, val selected: Long? = null)

/** How many of their messages go with a report made from the menu (iPhone: the same 10). */
private const val RECENT = 10

/** The body for [target], built the same way as iOS `AppModel.report` + `reportMessages`. Pure apart from [vm] reads. */
fun reportBody(vm: HeyViewModel, target: ReportTarget, reason: ReportReason, note: String): ReportIn =
    ReportIn(
        userId = target.userId,
        groupId = target.groupId,
        reason = reason.wire,
        note = note.trim().take(2000),
        messages = reportMessages(vm, target).takeLast(20).map { it.copy(text = it.text.take(4000)) },
    )

/** The messages that would go with a report about [target] (shown to the reporter as a count before sending). */
fun reportMessages(vm: HeyViewModel, target: ReportTarget): List<ReportMessageIn> {
    val all: List<ReportMessageIn> = if (target.groupId != null) {
        vm.groupThreads[target.groupId].orEmpty()
            .filter { it.senderId == target.userId && !it.deleted && !it.scheduled && it.kind != "system" }
            .map { m -> disclosed(vm, m.id, m.kind, vm.openedOf(m), m.createdAt) }
    } else {
        vm.threads[target.userId].orEmpty()
            .filter { it.senderId == target.userId && !it.deleted && !it.scheduled }
            .map { m -> disclosed(vm, m.id, m.kind, vm.openedOf(m), m.createdAt) }
    }
    val sel = target.selected
    return if (sel != null) all.filter { it.id == sel } else all.takeLast(RECENT)
}

private fun disclosed(vm: HeyViewModel, id: Long, kind: String, opened: Opened?, sentAt: String): ReportMessageIn {
    val text = if (kind == "text") (opened as? Opened.Ok)?.plain?.text ?: vm.previewText(opened, kind) else vm.previewText(opened, kind)
    return ReportMessageIn(id = id, kind = kind, text = text, sentAt = sentAt)
}

/**
 * Report someone: a reason, an optional note, what will be sent, then "Report" or "Report and block" — the iPhone's
 * ReportSheet. The send goes through `vm.report` (HeyViewModel, android-core).
 */
@Composable
fun ReportSheet(vm: HeyViewModel, target: ReportTarget, onDismiss: () -> Unit) {
    var reason by remember { mutableStateOf<ReportReason?>(null) }
    var note by remember { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    var blocking by remember { mutableStateOf(false) } // which of the two buttons is busy
    var error by remember { mutableStateOf<String?>(null) }
    val count = remember(target) { reportMessages(vm, target).size }
    val first = target.name.trim().substringBefore(' ').ifBlank { "them" }

    fun send(block: Boolean) {
        val r = reason ?: return
        if (sending) return
        sending = true
        blocking = block
        error = null
        vm.report(
            reportBody(vm, target, r, note),
            onSent = {
                sending = false
                onDismiss()
                if (block) vm.block(target.userId, target.name) else vm.showToast("Report sent. Thank you.")
            },
            onError = { message -> sending = false; error = message },
        )
    }

    HeySheet(onDismiss = { if (!sending) onDismiss() }) {
        Column(Modifier.fillMaxWidth().imePadding().verticalScroll(rememberScrollState())) {
            T(
                "Report $first",
                Modifier.padding(horizontal = HeySpace.Gutter, vertical = 8.dp).semantics { heading() },
                size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
            )
            ReportReason.entries.forEach { r ->
                Row(
                    Modifier
                        .fillMaxWidth()
                        .selectable(selected = reason == r, role = Role.RadioButton, onClick = { reason = r; error = null })
                        .heightIn(min = 56.dp)
                        .padding(horizontal = HeySpace.Gutter),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    RadioButton(
                        selected = reason == r, onClick = null, // the row owns the tap: one target, not two
                        colors = RadioButtonDefaults.colors(selectedColor = HeyColors.Cobalt, unselectedColor = HeyColors.Slate),
                    )
                    T(r.label, size = HeyType.Body, color = HeyColors.Ink)
                }
            }
            OutlinedTextField(
                value = note,
                onValueChange = { note = it.take(2000) },
                label = { T("Add a note (optional)", size = 14.sp, color = HeyColors.Slate) },
                minLines = 2,
                maxLines = 5,
                shape = RoundedCornerShape(14.dp),
                keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                modifier = Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 8.dp),
            )
            Row(
                Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Icon(Icons.Outlined.LockOpen, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.padding(top = 2.dp).size(14.dp))
                T(
                    if (count == 0) "Your phone will send the report to the server operator. No messages are sent."
                    else "Your phone will send the reported messages to the server operator, decrypted. Nobody else's messages are sent.",
                    size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 19.sp,
                )
            }
            if (count > 0) {
                T(
                    if (count == 1) "1 message" else "$count messages",
                    Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 6.dp),
                    size = HeyType.Caption, weight = FontWeight.SemiBold, color = HeyColors.Slate,
                )
            }
            val e = error
            if (e != null) {
                T(
                    e, Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
                    size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Danger,
                )
            }
            Column(
                Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                // Night 3: until a reason is picked the buttons are dimmed — and now the sheet says why.
                if (reason == null) {
                    T("Choose a reason to continue.", size = HeyType.Caption, color = HeyColors.Slate, modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite })
                }
                // Night 3: AU1's loading state — the pressed button keeps its words and shows a spinner (was "Sending…").
                HeyButton("Report", onClick = { send(block = false) }, enabled = reason != null && (!sending || !blocking), loading = sending && !blocking, modifier = Modifier.fillMaxWidth())
                HeyButton("Report and block", onClick = { send(block = true) }, variant = Variant.DANGER, enabled = reason != null && (!sending || blocking), loading = sending && blocking, modifier = Modifier.fillMaxWidth())
            }
        }
    }
}
