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
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Computer
import androidx.compose.material.icons.outlined.DeleteForever
import androidx.compose.material.icons.outlined.ScreenRotation
import androidx.compose.material.icons.outlined.PhoneAndroid
import androidx.compose.material.icons.outlined.QrCodeScanner
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.Variant
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.crypto.DeviceKeys
import co.peacehaven.hey.crypto.HeyCrypto
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SealBadge
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.qrBitmap
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter

private val SEALED_DATE = DateTimeFormatter.ofPattern("d MMM yyyy")

private fun dateOf(ms: Long): String =
    if (ms <= 0) "" else Instant.ofEpochMilli(ms).atZone(ZoneId.systemDefault()).format(SEALED_DATE)

/**
 * The line page (§6): the pair alias in full, my verify QR and "Scan their code", both people's devices with their
 * fingerprints, whether the line is sealed on this phone, and the raw record the server keeps for the last message.
 */
@Composable
fun LineScreen(vm: HeyViewModel, userId: String) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(userId) { vm.loadLine(userId, fresh = true) }
    val contact = vm.contact(userId)
    val first = contact?.first ?: "them"
    val myId = vm.me?.id
    val alias = vm.pairAlias(userId)
    val line = vm.lines[userId]
    val sealed = vm.lineVerified(userId)
    val reissued = vm.lineReissued(userId)
    val held = vm.lineHeld(userId)
    var confirmAccept by remember { mutableStateOf(false) }
    val theirDevices = vm.lineDevices[userId]
    val myDevices = myId?.let { vm.lineDevices[it] }
    val qrText = vm.myVerifyQr()
    val qr = remember(qrText) { qrText?.let { runCatching { qrBitmap(it, 560).asImageBitmap() }.getOrNull() } }
    val record = vm.lastServerView(userId)

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Line with $first", onBack = { vm.back() })
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                // ---- the alias and the seal ----
                Column(
                    Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 20.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        T(
                            alias ?: "PAIR-····-····-····-····",
                            // 17 sp: at 22 sp the 24 mono characters (~340 dp) were cut off on a 320 dp phone —
                            // the one thing this page is for, read aloud group by group, ended in "…".
                            Modifier.weight(1f, fill = false),
                            size = 17.sp, family = Mono, weight = FontWeight.Medium,
                            color = if (alias != null) HeyColors.Ink else HeyColors.SlateLight,
                            letterSpacing = 0.5.sp, maxLines = 2, // never "…": wraps at the largest font
                        )
                        if (sealed) SealBadge(20.dp, Modifier.padding(start = 8.dp))
                    }
                    T(
                        when {
                            alias == null && theirDevices != null && theirDevices.isEmpty() -> "$first hasn't opened the new Hey yet"
                            alias == null -> "Getting $first's keys…"
                            sealed -> "Sealed since ${dateOf(line?.verifiedAt ?: 0)}"
                            else -> "Not verified yet"
                        },
                        size = HeyType.Secondary, color = HeyColors.Slate, align = TextAlign.Center,
                    )
                    if (held) {
                        // Night 3 (SEC3, SEC2 S4): a VERIFIED line whose key changed is on hold — nothing is sealed to
                        // the new key until you compare codes again or accept it knowingly.
                        Column(
                            Modifier.padding(top = 4.dp).fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(HeyColors.DangerBg).padding(14.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp),
                        ) {
                            T("Key changed — on hold", Modifier.semantics { heading() }, size = HeyType.Body, weight = FontWeight.SemiBold, color = HeyColors.Danger)
                            T(
                                "$first's key changed after you verified it. Hey sends $first nothing until you compare codes again, " +
                                    "or accept the new key without comparing.",
                                size = HeyType.Secondary, color = HeyColors.Ink, lineHeight = 20.sp,
                            )
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                HeyButton(
                                    "Compare codes", onClick = { vm.open(Screen.Scan("verify", userId)) },
                                    small = true, enabled = alias != null, modifier = Modifier.weight(1f),
                                )
                                HeyButton("Accept new key", onClick = { confirmAccept = true }, variant = Variant.OUTLINE, small = true, modifier = Modifier.weight(1f))
                            }
                        }
                    } else if (reissued) {
                        T(
                            "⟳ $first's line was re-issued — verify again",
                            Modifier.clip(RoundedCornerShape(12.dp)).background(HeyColors.DangerBg).padding(horizontal = 12.dp, vertical = 6.dp),
                            size = HeyType.Caption, weight = FontWeight.Medium, color = HeyColors.Danger, align = TextAlign.Center,
                        )
                    }
                    // Night 3: the one sentence on why any of this matters — the page showed a code and a QR but never
                    // said what comparing them is for (docs/trust/VERIFY-IT-YOURSELF.md).
                    T(
                        if (sealed) "You compared codes in person, so nobody — not even the server — is in the middle of your chat with $first."
                        else "If this code matches the one on $first's phone, nobody — not even the server — is in the middle of your chat.",
                        Modifier.padding(top = 4.dp),
                        size = HeyType.Secondary, color = HeyColors.Ink, align = TextAlign.Center, lineHeight = 20.sp,
                    )
                }

                // ---- verify: my QR + scan theirs ----
                Column(
                    Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Box(
                        Modifier.size(216.dp).clip(RoundedCornerShape(20.dp)).background(HeyColors.Ground).padding(12.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        if (qr != null) Image(qr, contentDescription = "Your verify code", modifier = Modifier.fillMaxSize())
                        else T("Loading…", size = HeyType.Secondary, color = HeyColors.Slate)
                    }
                    HeyButton(
                        "Scan their code",
                        onClick = { vm.open(Screen.Scan("verify", userId)) },
                        icon = Icons.Outlined.QrCodeScanner,
                        enabled = alias != null,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }

                // ---- how ----
                SectionHeader("How to compare")
                Column(
                    Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    LineStep(1, "Together: let $first scan the code above, then tap Scan their code and scan theirs. This seals the line.")
                    LineStep(2, "Apart: call $first and read the codes to each other, where you'd know their voice. To seal it, scan when you next meet.")
                    LineStep(3, "If the codes don't match, don't trust this chat: someone may be in between. Check you're both on the right chat.")
                }

                // ---- devices ----
                SectionHeader("$first's devices")
                DeviceList(vm, theirDevices, empty = if (theirDevices == null) "Loading…" else "No devices on the new Hey yet")
                SectionHeader("Your devices")
                DeviceList(vm, myDevices, empty = if (myDevices == null) "Loading…" else "No devices yet")

                // ---- the server's side ----
                SectionHeader("What the server holds for this line")
                Box(
                    Modifier.padding(horizontal = HeySpace.Gutter).fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp)).background(HeyColors.Ground).padding(12.dp),
                ) {
                    T(record ?: "No messages yet.", size = 12.sp, family = Mono, color = HeyColors.Ink, lineHeight = 17.sp)
                }
                Spacer(Modifier.navigationBarsPadding().height(32.dp))
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }
    if (confirmAccept) {
        ConfirmDialog(
            title = "Accept $first's new key?",
            body = "Messages will go to the new key, but the line won't be sealed. If the key isn't really $first's — if the server " +
                "or someone else swapped it — they could read what you send. Comparing codes in person is the safe way.",
            confirmLabel = "Accept new key",
            onConfirm = { vm.acceptNewKey(userId) },
            onDismiss = { confirmAccept = false },
        )
    }
}

/** A numbered step: a small round number, then the sentence. */
@Composable
private fun LineStep(n: Int, text: String) {
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
        Box(Modifier.size(24.dp).clip(CircleShape).background(HeyColors.CobaltSoft), contentAlignment = Alignment.Center) {
            T("$n", size = 13.sp, weight = FontWeight.SemiBold, color = HeyColors.Cobalt)
        }
        T(text, Modifier.weight(1f), size = HeyType.Secondary, color = HeyColors.Ink, lineHeight = 20.sp)
    }
}

@Composable
private fun DeviceList(vm: HeyViewModel, devices: List<DeviceKeys>?, empty: String) {
    if (devices.isNullOrEmpty()) {
        T(empty, Modifier.padding(horizontal = HeySpace.Gutter, vertical = 8.dp), size = HeyType.Secondary, color = HeyColors.Slate)
        return
    }
    devices.sortedBy { if (it.kind == "phone") 0 else 1 }.forEach { d ->
        val phone = d.kind == "phone"
        ListRow(
            title = { RowTitle(if (phone) "Phone" else "Browser") },
            onClick = null,
            leading = {
                Box(Modifier.size(44.dp).clip(CircleShape).background(HeyColors.Ground), contentAlignment = Alignment.Center) {
                    Icon(
                        if (phone) Icons.Outlined.PhoneAndroid else Icons.Outlined.Computer,
                        contentDescription = null, tint = HeyColors.Ink, modifier = Modifier.size(22.dp),
                    )
                }
            },
            subtitle = {
                T(vm.fingerprintShort(HeyCrypto.b64(d.signPk)) ?: "", size = HeyType.Caption, family = Mono, color = HeyColors.Slate, maxLines = 1)
            },
        )
    }
}

/**
 * Settings → Privacy & encryption (§6): plain sentences about what is encrypted and what is not. No marketing.
 */
@Composable
fun PrivacyScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Privacy & encryption", onBack = { vm.back() })
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                // ---- 5.1 controls ----
                SectionHeader("Protection")
                // Emergency wipe and Flip to hide are also in Settings → Privacy & security (Night 3); kept here too.
                val sos = vm.sos
                SettingsRow(
                    Icons.Outlined.DeleteForever, "Emergency wipe",
                    onClick = { vm.open(Screen.Sos) },
                    subtitle = when {
                        sos == null -> "Delete your chats everywhere if you stop using Hey"
                        sos.afterSeconds <= 0 -> "Off"
                        else -> "On · after ${sos.afterSeconds / 86_400} day${if (sos.afterSeconds / 86_400 == 1L) "" else "s"} without sending a message"
                    },
                )
                SettingsRow(
                    Icons.Outlined.ScreenRotation, "Flip to hide",
                    onClick = { vm.open(Screen.FlipHide) },
                    subtitle = if (vm.flipEnabled) "On" else "Off",
                )
                VoiceMaskSettingRow(vm)
                NotificationSettingRow(vm)
                // Night 3: one heading over the explanations, each with a plain bold title — they were ten blue
                // section headers in a row, which read like ten more settings to find.
                SectionHeader("How Hey protects you")
                PrivacyBlock(
                    "Location lock",
                    "A chat locked to a place (⋮ ▸ Lock to this place, or /locate) is hidden on this phone, with no notifications, " +
                        "whenever you're elsewhere or location is off. The place is stored only on this phone and never sent. " +
                        "It hides the chat on this device; it is not encryption.",
                )
                PrivacyBlock(
                    "Links",
                    "Hey checks every link on this phone before you open it: lookalike letters, brand names on someone else's website, " +
                        "short links and risky downloads. “Reveal real destination” asks your own Hey server to follow the link, so the sites it passes through see your server, not you.",
                )
                PrivacyBlock(
                    "Disappearing messages",
                    "When a chat's timer is on, the server deletes each message and its files when the time is up, and this phone hides it to the second. " +
                        "Anyone can still copy or photograph a message before then.",
                )
                PrivacyBlock(
                    "Encrypted on this phone",
                    "Messages, photos, videos, files and voice notes are locked on your phone before they leave it. " +
                        "Only the phones and linked browsers of the people in the chat can open them.",
                )
                PrivacyBlock(
                    "What the server keeps",
                    "Who sent something to whom, when, how big it is and which device sent it. " +
                        "Profiles stay visible so people can find you. The server can't read what you send.",
                )
                PrivacyBlock(
                    "Sealed lines",
                    "Every chat has a pair alias that both phones work out on their own. " +
                        "Compare codes in person (open the line page and scan each other) and the line is sealed. " +
                        "A seal is kept on this phone only; your other devices and the server don't know about it.",
                )
                PrivacyBlock(
                    "If a line is re-issued",
                    "When someone reinstalls Hey or changes phones, their key changes. You'll see that their line was re-issued " +
                        "and the seal comes off until you compare codes again.",
                )
                PrivacyBlock(
                    "No backups",
                    "Your keys never leave this phone. If you uninstall Hey or lose the phone, old messages can't be opened again, " +
                        "and a newly linked browser only sees messages from the moment it was linked.",
                )
                PrivacyBlock(
                    "Limits",
                    "Each message uses a fresh key, and the keys that receive messages change every week. " +
                        "Someone who stole this phone's current keys could open up to the last two weeks of messages sent to it. " +
                        "Hey doesn't use a double ratchet yet. A browser can't protect keys as well as a phone can.",
                )
                PrivacyBlock(
                    "The details",
                    "The full method is written down in PROTOCOL.md, in the Hey server folder.",
                )
                Spacer(Modifier.navigationBarsPadding().height(32.dp))
            }
        }
    }
}

@Composable
private fun PrivacyBlock(title: String, body: String) {
    Column(
        Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 10.dp, bottom = 10.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        T(title, Modifier.semantics { heading() }, size = HeyType.Body, weight = FontWeight.SemiBold, color = HeyColors.Ink)
        T(body, size = 15.sp, color = HeyColors.Ink, lineHeight = 22.sp)
    }
}
