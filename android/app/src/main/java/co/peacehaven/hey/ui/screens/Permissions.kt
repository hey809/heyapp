package co.peacehaven.hey.ui.screens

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
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AttachFile
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Face
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Mic
import androidx.compose.material.icons.outlined.Videocam
import androidx.compose.material3.Icon
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.net.Policy
import co.peacehaven.hey.net.PolicyPatch
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.SwitchRow
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType

/** What this person may send me / do with me. Enforced by the server the moment it's changed. */
@Composable
fun PermissionsScreen(vm: HeyViewModel, userId: String) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(userId) { vm.loadPermissions(userId) }
    val contact = vm.contact(userId)
    val profile = vm.profiles[userId]
    val name = contact?.name ?: profile?.name ?: "This person"
    val first = contact?.first ?: profile?.first ?: "They"
    val perms = vm.permissions[userId]
    val mine: Policy = perms?.mine ?: contact?.mine ?: Policy()
    val theirs: Policy = perms?.theirs ?: contact?.theirs ?: Policy()

    fun set(patch: PolicyPatch) {
        vm.setPermission(userId, patch)
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Permissions", onBack = { vm.back() }, subtitle = name)
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                T(
                    "What $first can do in your chat. Changes apply instantly.",
                    Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 4.dp),
                    size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 20.sp,
                )

                SectionHeader("Can send you")
                SwitchRow(Icons.Outlined.ChatBubbleOutline, "Messages", null, checked = mine.allowMessages) { set(PolicyPatch(allowMessages = it)) }
                SwitchRow(Icons.Outlined.Image, "Photos", "Including view-once photos", checked = mine.allowImages) { set(PolicyPatch(allowImages = it)) }
                SwitchRow(Icons.Outlined.AttachFile, "Files", null, checked = mine.allowFiles) { set(PolicyPatch(allowFiles = it)) }
                SwitchRow(Icons.Outlined.Mic, "Voice notes", null, checked = mine.allowAudio) { set(PolicyPatch(allowAudio = it)) }
                SwitchRow(Icons.Outlined.Videocam, "Videos", null, checked = mine.allowVideo) { set(PolicyPatch(allowVideo = it)) }

                SectionHeader("Can call you")
                SwitchRow(Icons.Outlined.Call, "Voice calls", null, checked = mine.allowVoiceCalls) { set(PolicyPatch(allowVoiceCalls = it)) }
                SwitchRow(Icons.Outlined.Videocam, "Video calls", null, checked = mine.allowVideoCalls) { set(PolicyPatch(allowVideoCalls = it)) }

                SectionHeader("Extra security")
                SwitchRow(
                    Icons.Outlined.Face, "Verify face every time",
                    "$first must pass a face check on their phone each time they open your chat.",
                    checked = mine.requireFace,
                ) { set(PolicyPatch(requireFace = it)) }

                SectionHeader("What $first allows you")
                Column(Modifier.fillMaxWidth().padding(bottom = 8.dp)) {
                    AllowedLine("Messages", theirs.allowMessages)
                    AllowedLine("Photos", theirs.allowImages)
                    AllowedLine("Files", theirs.allowFiles)
                    AllowedLine("Voice notes", theirs.allowAudio)
                    AllowedLine("Videos", theirs.allowVideo)
                    AllowedLine("Voice calls", theirs.allowVoiceCalls)
                    AllowedLine("Video calls", theirs.allowVideoCalls)
                    AllowedLine("Face check before you open their chat", theirs.requireFace, onLabel = "Required", offLabel = "Not required")
                }
                Spacer(Modifier.navigationBarsPadding().height(24.dp))
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }
}

/** Compact read-only line: check / cross + label. */
@Composable
private fun AllowedLine(label: String, on: Boolean, onLabel: String = "Allowed", offLabel: String = "Not allowed") {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 7.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(20.dp),
    ) {
        Icon(
            if (on) Icons.Outlined.Check else Icons.Outlined.Close,
            contentDescription = if (on) onLabel else offLabel,
            tint = if (on) HeyColors.Ink else HeyColors.SlateLight,
            modifier = Modifier.size(20.dp),
        )
        T(label, Modifier.weight(1f), size = 15.sp, color = if (on) HeyColors.Ink else HeyColors.Slate)
    }
}
