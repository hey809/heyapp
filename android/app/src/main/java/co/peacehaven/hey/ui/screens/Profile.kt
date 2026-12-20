package co.peacehaven.hey.ui.screens

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.LocalContext
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.outlined.Logout
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Badge
import androidx.compose.material.icons.outlined.Block
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.CenterFocusStrong
import androidx.compose.material.icons.outlined.Computer
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Devices
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.Dns
import androidx.compose.material.icons.outlined.DoneAll
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Face
import androidx.compose.material.icons.outlined.Flag
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.NotificationsOff
import androidx.compose.material.icons.outlined.PersonAdd
import androidx.compose.material.icons.outlined.PersonRemove
import androidx.compose.material.icons.outlined.Phone
import androidx.compose.material.icons.outlined.PhotoCamera
import androidx.compose.material.icons.outlined.PrivacyTip
import androidx.compose.material.icons.outlined.QrCode2
import androidx.compose.material.icons.outlined.QrCodeScanner
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.ScreenRotation
import androidx.compose.material.icons.outlined.Screenshot
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material.icons.outlined.Videocam
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material.icons.outlined.Work
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import co.peacehaven.hey.ui.theme.Body
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.material3.TextButton
import androidx.compose.material3.Text
import androidx.compose.material3.AlertDialog
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.BuildConfig
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.net.Device
import co.peacehaven.hey.net.Dob
import co.peacehaven.hey.net.MePatch
import co.peacehaven.hey.net.Person
import co.peacehaven.hey.net.Policy
import co.peacehaven.hey.net.lastSeenText
import co.peacehaven.hey.net.longDate
import co.peacehaven.hey.net.shortTime
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.CipherField
import co.peacehaven.hey.ui.CipherPreset
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.Divider
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.ReportSheet
import co.peacehaven.hey.ui.ReportTarget
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SealBadge
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.SwitchRow
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.displayPhone
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono
import java.time.LocalDate

// ---- shared profile layout (someone's profile + my profile) ----------------------------------------

/**
 * LinkedIn-like profile: Ink band under the status bar (back + ⋮), a 96 dp avatar overlapping its
 * bottom edge, identity block, one action row, then plain content sections.
 */
@Composable
private fun ProfileLayout(
    vm: HeyViewModel,
    id: String,
    name: String,
    verified: Boolean,
    hasAvatar: Boolean,
    username: String?,
    headline: String,
    title: String,
    company: String,
    location: String,
    website: String,
    memberSince: String?,
    menu: @Composable (close: () -> Unit) -> Unit,
    actions: @Composable RowScope.() -> Unit,
    online: Boolean = false,
    avatarVersion: Int = 0,
    onAvatarClick: (() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    StatusBarIcons(darkIcons = false)
    var menuOpen by remember { mutableStateOf(false) }
    val uriHandler = LocalUriHandler.current

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
            // band + overlapping avatar
            Box(Modifier.fillMaxWidth()) {
                Column(Modifier.fillMaxWidth()) {
                    Box(Modifier.fillMaxWidth().background(HeyColors.Ink).statusBarsPadding().height(100.dp)) {
                        CipherField(Modifier.matchParentSize(), preset = CipherPreset.Strip)
                        Row(
                            Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, "Back", { vm.back() }, tint = Color.White)
                            Spacer(Modifier.weight(1f))
                            Box {
                                IconBtn(Icons.Outlined.MoreVert, "More options", { menuOpen = true }, tint = Color.White)
                                DropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                                    menu { menuOpen = false }
                                }
                            }
                        }
                    }
                    Spacer(Modifier.height(52.dp))
                }
                Box(Modifier.align(Alignment.BottomStart).padding(start = HeySpace.Gutter)) {
                    Box(
                        Modifier
                            .size(104.dp)
                            .clip(CircleShape)
                            .background(HeyColors.Surface)
                            .then(
                                // Named: avatar initials are hidden from TalkBack (they repeat the name), so without
                                // a description this was an unlabelled button on My profile when there is no photo.
                                if (onAvatarClick != null) Modifier.clickable(onClickLabel = "Change profile photo", role = Role.Button, onClick = onAvatarClick).semantics { contentDescription = "Profile photo" }
                                else Modifier
                            ),
                        contentAlignment = Alignment.Center,
                    ) {
                        AvatarImage(id, name, hasAvatar, { vm.avatar(it) }, 96.dp, online = online, version = avatarVersion)
                    }
                    if (onAvatarClick != null) {
                        Box(
                            Modifier
                                .align(Alignment.BottomEnd)
                                .padding(end = 4.dp, bottom = 4.dp)
                                .size(26.dp)
                                .clip(CircleShape)
                                .background(HeyColors.Ink)
                                .border(2.dp, Color.White, CircleShape),
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(Icons.Outlined.PhotoCamera, contentDescription = null, tint = Color.White, modifier = Modifier.size(14.dp))
                        }
                    }
                }
            }

            // identity
            Column(
                Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 12.dp),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    T(
                        name, Modifier.weight(1f, fill = false).semantics { heading() },
                        size = HeyType.Hero, weight = FontWeight.Bold, family = Display, color = HeyColors.Ink,
                        // 32 sp, as OnbHero: a 26 sp name otherwise inherited a 24 sp line, and a long name's two
                        // lines overlapped each other's accents and descenders.
                        maxLines = 2, lineHeight = 32.sp, letterSpacing = (-0.3).sp,
                    )
                    if (verified) SealBadge(20.dp, Modifier.padding(start = 8.dp))
                }
                if (!username.isNullOrBlank()) T("@$username", size = 13.sp, family = Mono, color = HeyColors.Slate, maxLines = 1)
                if (headline.isNotBlank()) {
                    T(headline, Modifier.padding(top = 6.dp), size = HeyType.Body, color = HeyColors.Ink, lineHeight = 22.sp)
                }
                val role = when {
                    title.isNotBlank() && company.isNotBlank() -> "$title at $company"
                    title.isNotBlank() -> title
                    else -> company
                }
                val roleLine = listOf(role, location).filter { it.isNotBlank() }.joinToString(" · ")
                if (roleLine.isNotBlank()) T(roleLine, size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 20.sp)
                if (website.isNotBlank()) {
                    val url = if (website.startsWith("http://") || website.startsWith("https://")) website else "https://$website"
                    T(
                        website.removePrefix("https://").removePrefix("http://"),
                        Modifier.clickable(onClickLabel = "Open website", role = Role.Button) { runCatching { uriHandler.openUri(url) } },
                        size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Cobalt, maxLines = 1,
                    )
                }
                val since = longDate(memberSince)
                if (since.isNotBlank()) T("Member since $since", Modifier.padding(top = 2.dp), size = HeyType.Caption, color = HeyColors.Slate)
            }

            // actions
            Row(
                Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 16.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
                content = actions,
            )

            content()

            Spacer(Modifier.navigationBarsPadding().height(32.dp))
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }
}

/** 48 dp round outline icon button (secondary actions next to the main profile button). */
@Composable
private fun CircleOutlineBtn(icon: ImageVector, label: String, onClick: () -> Unit) {
    Box(Modifier.size(48.dp).border(1.dp, HeyColors.LineStrong, CircleShape), contentAlignment = Alignment.Center) {
        IconBtn(icon, label, onClick, tint = HeyColors.Ink)
    }
}

/** A plain profile section: hairline, sentence-case header, body. */
@Composable
private fun ProfileSection(title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        Divider(Modifier.fillMaxWidth())
        SectionHeader(title)
        content()
        Spacer(Modifier.height(8.dp))
    }
}

@Composable
private fun BioText(bio: String) {
    T(bio, Modifier.padding(horizontal = HeySpace.Gutter), size = HeyType.Body, color = HeyColors.Ink, lineHeight = 24.sp)
}

@Composable
private fun ExperienceRow(title: String, company: String) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Box(Modifier.size(40.dp).clip(RoundedCornerShape(10.dp)).background(HeyColors.Ground), contentAlignment = Alignment.Center) {
            Icon(Icons.Outlined.Work, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(20.dp))
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            T(title.ifBlank { company }, size = HeyType.Body, weight = FontWeight.SemiBold, color = HeyColors.Ink, maxLines = 2)
            if (title.isNotBlank() && company.isNotBlank()) T(company, size = HeyType.Secondary, color = HeyColors.Slate, maxLines = 1)
        }
    }
}

@Composable
private fun ProfileLoading(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    Column(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        ScreenTopBar("Profile", onBack = { vm.back() })
        T("Loading profile…", Modifier.fillMaxWidth().padding(top = 48.dp), size = HeyType.Secondary, color = HeyColors.Slate, align = TextAlign.Center)
    }
}

private fun firstName(name: String): String = name.trim().substringBefore(' ').ifBlank { "them" }

// ---- someone else's profile -------------------------------------------------------------------------

@Composable
fun ProfileScreen(vm: HeyViewModel, userId: String) {
    if (vm.isSelf(userId)) {
        MeScreen(vm)
        return
    }
    val p = vm.profiles[userId]
    val contact = vm.contact(userId)
    var confirm by remember { mutableStateOf<String?>(null) } // "block" | "disconnect" | "withdraw"
    var reportOpen by remember { mutableStateOf(false) } // Night 2: Report (Play UGC policy)

    if (p == null && contact == null) {
        ProfileLoading(vm)
        return
    }

    val name = p?.name ?: contact?.name ?: ""
    val first = firstName(name)
    val relation = p?.relation ?: "connected" // only a contact (no profile yet) means connected
    val connected = relation == "connected"
    val requestId = p?.requestId
    val theirs: Policy = vm.permissions[userId]?.theirs ?: contact?.theirs ?: Policy()
    val isMuted = userId in vm.muted
    val online = connected && (vm.online[userId] ?: p?.online ?: contact?.online ?: false)
    val bio = p?.bio ?: ""
    val title = p?.title ?: contact?.title ?: ""
    val company = p?.company ?: contact?.company ?: ""
    // The pair alias is computed on this phone from both identity keys (§1.3); the server's old alias is never shown.
    LaunchedEffect(userId, connected) { if (connected) vm.loadLine(userId) }
    val pairAlias = vm.pairAlias(userId)
    val lineSealed = vm.lineVerified(userId)
    val connectedAt = p?.connectedAt ?: contact?.connectedAt

    ProfileLayout(
        vm = vm,
        id = userId,
        name = name,
        verified = p?.verified ?: contact?.verified ?: false,
        hasAvatar = p?.hasAvatar ?: contact?.hasAvatar ?: false,
        username = p?.username ?: contact?.username,
        headline = p?.headline ?: contact?.headline ?: "",
        title = title,
        company = company,
        location = p?.location ?: "",
        website = p?.website ?: "",
        memberSince = p?.memberSince,
        online = online,
        menu = { close ->
            if (connected) {
                DropdownMenuItem(text = { T("Permissions", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.open(Screen.Permissions(userId)) })
                DropdownMenuItem(text = { T(if (isMuted) "Unmute" else "Mute", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.toggleMute(userId) })
            }
            DropdownMenuItem(text = { T("Report…", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); reportOpen = true })
            if (relation == "blocked") {
                DropdownMenuItem(text = { T("Unblock", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.unblock(userId, name) })
            } else {
                DropdownMenuItem(text = { T("Block", size = 15.sp, color = HeyColors.Danger) }, onClick = { close(); confirm = "block" })
            }
            if (connected) {
                DropdownMenuItem(text = { T("Disconnect", size = 15.sp, color = HeyColors.Danger) }, onClick = { close(); confirm = "disconnect" })
            }
        },
        actions = {
            when (relation) {
                "connected" -> {
                    HeyButton("Message", onClick = { vm.open(Screen.Chat(userId)) }, modifier = Modifier.weight(1f))
                    if (theirs.allowVoiceCalls) CircleOutlineBtn(Icons.Outlined.Call, "Voice call") { vm.startCall(userId, false) }
                    if (theirs.allowVideoCalls) CircleOutlineBtn(Icons.Outlined.Videocam, "Video call") { vm.startCall(userId, true) }
                }
                "outgoing" -> HeyButton(
                    "Request sent", onClick = { confirm = "withdraw" }, variant = Variant.OUTLINE,
                    icon = Icons.Outlined.Schedule, modifier = Modifier.weight(1f),
                )
                "incoming" -> {
                    HeyButton("Accept", onClick = { requestId?.let { vm.accept(it, name) } }, modifier = Modifier.weight(1f))
                    HeyButton("Decline", onClick = { requestId?.let { vm.decline(it) } }, variant = Variant.OUTLINE, modifier = Modifier.weight(1f))
                }
                "blocked" -> HeyButton("Unblock", onClick = { vm.unblock(userId, name) }, variant = Variant.OUTLINE, modifier = Modifier.weight(1f))
                else -> HeyButton(
                    "Connect", onClick = { vm.connect(p?.asPerson() ?: Person(userId, name)) },
                    icon = Icons.Outlined.PersonAdd, modifier = Modifier.weight(1f),
                )
            }
        },
    ) {
        if (bio.isNotBlank()) ProfileSection("About") { BioText(bio) }
        if (title.isNotBlank() || company.isNotBlank()) ProfileSection("Experience") { ExperienceRow(title, company) }
        if (connected) {
            ProfileSection("Connection") {
                Column(Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (pairAlias != null) {
                        T("Pair alias", size = HeyType.Caption, color = HeyColors.Slate)
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            T(pairAlias, size = 15.sp, family = Mono, color = HeyColors.Ink, letterSpacing = 1.sp, maxLines = 1)
                            if (lineSealed) SealBadge(15.dp, Modifier.padding(start = 6.dp))
                        }
                        T(
                            if (lineSealed) "Sealed on this phone" else "Not verified yet",
                            size = HeyType.Secondary, color = HeyColors.Slate,
                        )
                    }
                    val since = longDate(connectedAt)
                    if (since.isNotBlank()) T("Connected since $since", Modifier.padding(top = 4.dp), size = HeyType.Secondary, color = HeyColors.Slate)
                    if (contact != null) {
                        T(if (online) "Online" else lastSeenText(contact.lastSeen), size = HeyType.Secondary, color = HeyColors.Slate) // own line: capitalised, like "Last seen …"
                    }
                    if (theirs.requireFace) {
                        Row(Modifier.padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            Icon(Icons.Outlined.Face, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(18.dp))
                            T("$first asks for a face check each time you open the chat", size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 19.sp)
                        }
                    }
                }
            }
        }

        Divider(Modifier.fillMaxWidth())
        Spacer(Modifier.height(8.dp))
        if (connected) {
            SettingsRow(
                Icons.Outlined.Lock, "Line & security code", onClick = { vm.open(Screen.Line(userId)) },
                subtitle = if (lineSealed) "Sealed on this phone" else "Compare codes to seal it",
            )
            SettingsRow(Icons.Outlined.Tune, "Permissions", onClick = { vm.open(Screen.Permissions(userId)) }, subtitle = "What $first can send you")
            SettingsRow(
                if (isMuted) Icons.Outlined.Notifications else Icons.Outlined.NotificationsOff,
                if (isMuted) "Unmute" else "Mute",
                onClick = { vm.toggleMute(userId) },
            )
        }
        SettingsRow(Icons.Outlined.Flag, "Report $first", onClick = { reportOpen = true })
        if (relation != "blocked") SettingsRow(Icons.Outlined.Block, "Block $first", onClick = { confirm = "block" }, danger = true)
        if (connected) SettingsRow(Icons.Outlined.PersonRemove, "Disconnect", onClick = { confirm = "disconnect" }, danger = true)
    }

    // From a profile the report carries their last messages in the 1:1 chat, if there is one (as on iPhone).
    if (reportOpen) ReportSheet(vm, ReportTarget(userId, name), onDismiss = { reportOpen = false })
    when (confirm) {
        "block" -> ConfirmDialog(
            title = "Block $first?",
            body = "They can't message, call or find you, and the pair alias is deleted. You can unblock later in Settings.",
            confirmLabel = "Block",
            onConfirm = { vm.block(userId, name) },
            onDismiss = { confirm = null },
        )
        "disconnect" -> ConfirmDialog(
            title = "Disconnect from $first?",
            body = "Neither of you can message or call the other, and the pair alias is deleted. Reconnecting needs a new request.",
            confirmLabel = "Disconnect",
            onConfirm = { vm.removeContact(userId) },
            onDismiss = { confirm = null },
        )
        "withdraw" -> ConfirmDialog(
            title = "Withdraw request?",
            body = "$first won't see your request any more.",
            confirmLabel = "Withdraw",
            onConfirm = { requestId?.let { vm.cancelRequest(it, name) } },
            onDismiss = { confirm = null },
            danger = false,
        )
    }
}

// ---- my profile -------------------------------------------------------------------------------------

@Composable
fun MeScreen(vm: HeyViewModel) {
    val me = vm.me
    // The country list sets the code apart in my number (displayPhone); after a restart it may not be loaded yet.
    LaunchedEffect(Unit) { vm.loadCountries() }
    val context = LocalContext.current
    // Crop flow: pick → try system crop → setAvatar. If the system crop intent is unavailable,
    // the view model's compressSquare does a centre-crop to square automatically.
    var pendingCropUri by remember { mutableStateOf<android.net.Uri?>(null) }
    val cropLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val data = result.data?.data ?: result.data?.extras?.get("data")?.let { bmp ->
            // Some crop intents return the bitmap inline instead of a URI
            null
        }
        val uri = data ?: pendingCropUri // fall back to the original: compressSquare does centre-crop
        if (uri != null) vm.setAvatar(uri)
        pendingCropUri = null
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        // Try the system crop intent
        try {
            val cropIntent = android.content.Intent("com.android.camera.action.CROP").apply {
                setDataAndType(uri, "image/*")
                addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)
                putExtra("crop", "true")
                putExtra("aspectX", 1)
                putExtra("aspectY", 1)
                putExtra("outputX", 512)
                putExtra("outputY", 512)
                putExtra("return-data", false)
                // Write the cropped image to a temp file
                val out = android.net.Uri.fromFile(
                    java.io.File(context.cacheDir, "crop_avatar.jpg")
                )
                putExtra(android.provider.MediaStore.EXTRA_OUTPUT, out)
            }
            if (cropIntent.resolveActivity(context.packageManager) != null) {
                pendingCropUri = uri // keep the original in case crop fails
                cropLauncher.launch(cropIntent)
            } else {
                // No system cropper — fall back to auto centre-crop in compressSquare
                vm.setAvatar(uri)
            }
        } catch (_: Exception) {
            // Fall back to auto centre-crop
            vm.setAvatar(uri)
        }
    }
    var photoSheet by remember { mutableStateOf(false) }
    var confirmRemove by remember { mutableStateOf(false) }

    if (me == null) {
        ProfileLoading(vm)
        return
    }

    fun pickPhoto() = picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    val onAvatar: () -> Unit = {
        if (me.hasAvatar) {
            photoSheet = true
        } else {
            pickPhoto()
        }
    }
    val openCode: () -> Unit = { vm.refreshAlias(); vm.open(Screen.MyCode) }
    val name = me.name.ifBlank { "You" }

    ProfileLayout(
        vm = vm,
        id = me.id,
        name = name,
        verified = me.verified,
        hasAvatar = me.hasAvatar,
        username = me.username,
        headline = me.headline,
        title = me.title,
        company = me.company,
        location = me.location,
        website = me.website,
        memberSince = vm.profiles[me.id]?.memberSince,
        avatarVersion = vm.avatarVersion,
        onAvatarClick = onAvatar,
        menu = { close ->
            DropdownMenuItem(text = { T("Edit profile", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.open(Screen.EditProfile) })
            DropdownMenuItem(text = { T("Change photo", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); onAvatar() })
            DropdownMenuItem(text = { T("Invite code & QR", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); openCode() })
        },
        actions = {
            HeyButton(
                "Edit profile", onClick = { vm.open(Screen.EditProfile) }, variant = Variant.OUTLINE,
                icon = Icons.Outlined.Edit, modifier = Modifier.weight(1f),
            )
            CircleOutlineBtn(Icons.Outlined.Share, "Share profile", openCode)
        },
    ) {
        ProfileSection("About") {
            if (me.bio.isNotBlank()) BioText(me.bio)
            else SettingsRow(Icons.Outlined.Add, "Add a short bio", onClick = { vm.open(Screen.EditProfile) })
        }
        if (me.title.isNotBlank() || me.company.isNotBlank()) ProfileSection("Experience") { ExperienceRow(me.title, me.company) }
        ProfileSection("Contact info") {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(20.dp),
            ) {
                Icon(Icons.Outlined.Phone, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(HeySpace.Icon))
                Column(Modifier.weight(1f)) {
                    // Wave 3: "+91 90000 00001", not "+919000000001" — the country code set apart, as on iPhone (ui/DisplayPhone.kt).
                    T(displayPhone(me.phone, vm.countries.map { it.dialCode }), size = 15.sp, family = Mono, color = HeyColors.Ink, maxLines = 1)
                    T("Mobile · only your connections can call you", size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 19.sp) // wraps: at 320 dp it was cut to "…can…" (walk 40)
                }
            }
            SettingsRow(Icons.Outlined.QrCode2, "Invite code & QR", onClick = openCode)
        }
        ProfileSection("Verification") {
            // 6.0: the server checks the face and the ID; the details and retries are in Settings → Verification.
            SettingsRow(
                Icons.Outlined.Face, "Face check",
                onClick = { vm.open(Screen.Verification) },
                subtitle = if (me.faceVerified) "Verified" else "Not done",
            )
            SettingsRow(
                Icons.Outlined.Badge, "ID",
                onClick = { vm.open(Screen.Verification) },
                subtitle = if (me.idVerified) "Verified" else "Not done",
            )
        }
    }

    if (photoSheet) {
        HeySheet(onDismiss = { photoSheet = false }) {
            T(
                "Profile photo", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
                size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
            )
            SettingsRow(Icons.Outlined.Image, "Choose a new photo", onClick = { photoSheet = false; pickPhoto() })
            SettingsRow(Icons.Outlined.Delete, "Remove photo", onClick = { photoSheet = false; confirmRemove = true }, danger = true)
        }
    }
    if (confirmRemove) {
        ConfirmDialog(
            title = "Remove photo?",
            body = "People will see your initials instead.",
            confirmLabel = "Remove",
            onConfirm = { vm.removeAvatar() },
            onDismiss = { confirmRemove = false },
        )
    }
}

// ---- settings ---------------------------------------------------------------------------------------

@Composable
fun SettingsScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(Unit) { vm.refreshBlocked() }
    val me = vm.me
    val live = vm.live
    val blockedCount = vm.blocked.size
    var confirmSignOut by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    val legalUri = LocalUriHandler.current
    fun openLegal(url: String?, what: String) {
        if (url == null) { vm.showToast("The $what page isn't available right now"); return }
        if (runCatching { legalUri.openUri(url) }.isFailure) vm.showToast("No app on this phone can open $url")
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Settings", onBack = { vm.back() })
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                if (me != null) {
                    val sub = me.headline.ifBlank { me.username?.let { "@$it" } ?: "" }
                    ListRow(
                        title = { RowTitle(me.name.ifBlank { "You" }, verified = me.verified) },
                        onClick = { vm.open(Screen.Me) },
                        leading = { AvatarImage(me.id, me.name, me.hasAvatar, { vm.avatar(it) }, 56.dp, version = vm.avatarVersion) },
                        subtitle = if (sub.isNotBlank()) ({ RowSubtitle(sub) }) else null,
                        trailing = {
                            Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = HeyColors.SlateLight, modifier = Modifier.size(HeySpace.Icon))
                        },
                    )
                    Divider(Modifier.fillMaxWidth())
                }

                SectionHeader("Account")
                SettingsRow(Icons.Outlined.QrCode2, "Invite code & QR", onClick = { vm.refreshAlias(); vm.open(Screen.MyCode) })
                SettingsRow(Icons.Outlined.Devices, "Linked devices", onClick = { vm.refreshDevices(); vm.open(Screen.LinkedDevices) })
                SettingsRow(
                    Icons.Outlined.VerifiedUser, "Verification",
                    onClick = { vm.open(Screen.Verification) },
                    subtitle = when {
                        me?.verified == true -> "Face and ID verified"
                        me?.faceVerified == true -> "Face verified · ID not done"
                        else -> "Not verified yet"
                    },
                )

                SectionHeader("Privacy")
                SwitchRow(
                    Icons.Outlined.VisibilityOff, "Private account", "Hide me from People search",
                    checked = me?.discoverable == false, enabled = me != null,
                ) { vm.setDiscoverable(!it) }
                SwitchRow(
                    Icons.Outlined.DoneAll, "Read receipts", "Let people see when you've read their messages",
                    checked = me?.readReceipts != false, enabled = me != null,
                ) { vm.setReadReceipts(it) }
                SwitchRow(
                    Icons.Outlined.Screenshot, "Block screenshots", "Chats come out blank in screenshots and recordings",
                    checked = vm.blockScreenshots,
                ) { vm.setBlockScreenshotsOn(it) }
                // 7.3 §A: the room check is no longer a switch. It protected the SENDER, so the person receiving
                // a photo could not be the one allowed to turn it off. It is stated here as a fact, not an option.
                SettingsRow(
                    Icons.Outlined.CenterFocusStrong, "Room check for view-once",
                    onClick = null,
                    subtitle = "Always on. A view-once photo opens only in a lit room, with your face in the frame " +
                        "and no camera pointed at the screen — and the same applies to anyone you send one to.",
                )
                VisibilitySettingRow("Profile photo", me?.profilePhotoVisibility ?: "everyone") { vm.setProfilePhotoVisibility(it) }
                VisibilitySettingRow("Last seen & online", me?.lastSeenVisibility ?: "everyone") { vm.setLastSeenVisibility(it) }
                VisibilitySettingRow("About", me?.aboutVisibility ?: "everyone") { vm.setAboutVisibility(it) }
                NotificationSettingRow(vm)
                VoiceMaskSettingRow(vm)
                SettingsRow(
                    Icons.Outlined.ScreenRotation, "Flip to hide",
                    onClick = { vm.open(Screen.FlipHide) },
                    subtitle = if (vm.flipEnabled) "On · opens ${vm.decoyLabel ?: "the home screen"}" else "Off",
                )
                SettingsRow(
                    Icons.Outlined.Block, "Blocked people",
                    onClick = { vm.refreshBlocked(); vm.open(Screen.Blocked) },
                    subtitle = when {
                        blockedCount == 1 -> "1 person"
                        blockedCount > 1 -> "$blockedCount people"
                        else -> null
                    },
                )

                SectionHeader("Messages")
                SettingsRow(Icons.Outlined.Schedule, "Scheduled messages", onClick = { vm.open(Screen.Scheduled) }, subtitle = "Messages waiting to be sent")

                SectionHeader("Security")
                SettingsRow(Icons.Outlined.Lock, "App lock", onClick = { vm.open(Screen.LockSettings) }, subtitle = "PIN, fingerprint and lock timing")
                SettingsRow(Icons.Outlined.VerifiedUser, "Privacy & encryption", onClick = { vm.open(Screen.Privacy) }, subtitle = "What is encrypted, emergency wipe, location lock")

                SectionHeader("Server")
                Row(
                    Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(20.dp),
                ) {
                    Icon(Icons.Outlined.Dns, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(HeySpace.Icon))
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        T(vm.serverAddress, size = 14.sp, family = Mono, color = HeyColors.Ink, maxLines = 2)
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            Box(Modifier.size(8.dp).clip(CircleShape).background(if (live) HeyColors.Online else HeyColors.LineStrong))
                            T(if (live) "Connected" else "Not connected · retrying…", size = HeyType.Secondary, color = HeyColors.Slate)
                        }
                    }
                }

                // Night 2: the Privacy Policy and Terms were reachable only from the sign-up checkbox, so a signed-in
                // person had no way back to them — Google Play's User Data policy wants the privacy policy inside the
                // app as well as in the listing, and the iPhone has both under About. Same server pages as the checkbox.
                SectionHeader("About")
                SettingsRow(Icons.Outlined.PrivacyTip, "Privacy policy", onClick = { openLegal(vm.privacyUrl(), "Privacy Policy") })
                SettingsRow(Icons.Outlined.Description, "Terms", onClick = { openLegal(vm.termsUrl(), "Terms") })

                Divider(Modifier.fillMaxWidth().padding(top = 12.dp))
                Spacer(Modifier.height(8.dp))
                SettingsRow(Icons.AutoMirrored.Outlined.Logout, "Sign out", onClick = { confirmSignOut = true }, danger = true)
                SettingsRow(
                    Icons.Outlined.Delete, "Delete account", onClick = { confirmDelete = true }, danger = true,
                    subtitle = "Your profile, chats, face template and ID details",
                )

                T(
                    // Was the literal "Hey 6.1" — three releases stale (this build is versionName 8.0).
                    "Hey ${BuildConfig.VERSION_NAME}", Modifier.fillMaxWidth().padding(top = 20.dp),
                    size = HeyType.Caption, color = HeyColors.Slate, align = TextAlign.Center,
                )
                Spacer(Modifier.navigationBarsPadding().height(24.dp))
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }

    if (confirmSignOut) {
        ConfirmDialog(
            title = "Sign out?",
            body = "You'll need a code sent to your phone to sign back in on this device.",
            confirmLabel = "Sign out",
            onConfirm = { vm.signOut() },
            onDismiss = { confirmSignOut = false },
        )
    }
    if (confirmDelete) DeleteAccountDialog(vm, onDismiss = { confirmDelete = false })
}

/**
 * Settings → Delete account: type DELETE and the app-lock PIN, as on iPhone (DeleteAccountSheet) and as for the
 * emergency wipe (WipeNowDialog).
 *
 * Night 2: this was one ConfirmDialog — a single tap on a red button erased the account on the server and every key
 * and chat on this phone, unrecoverably (Hey has no backups). Anyone holding an unlocked phone, or a stray thumb,
 * could do it; the iPhone already asked for the word and the PIN. Same words as before, same action.
 */
@Composable
private fun DeleteAccountDialog(vm: HeyViewModel, onDismiss: () -> Unit) {
    var word by remember { mutableStateOf("") }
    var pin by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    val needPin = vm.lock.hasPin
    // the PIN cool-down (Lock.kt pinWaitMs): shown as soon as the dialog opens, and Delete waits for it
    var misses by remember { mutableIntStateOf(0) }
    var lastWasMiss by remember { mutableStateOf(false) }
    val waitMs = if (needPin) pinWaitMs(vm, misses) else 0L
    val ready = word.trim() == "DELETE" && (!needPin || pin.length >= 4) && waitMs <= 0L
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(20.dp),
        title = { Text("Delete your account?", fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = HeyColors.Ink) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text(
                    "Your profile, connections, messages, face template and ID details are deleted from the server, and everything Hey keeps on this phone is erased. This can't be undone.",
                    fontFamily = Body, fontSize = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp,
                )
                OutlinedTextField(
                    value = word,
                    onValueChange = { word = it.take(10); error = null },
                    label = { T("Type DELETE", size = 14.sp, color = HeyColors.Slate) },
                    singleLine = true,
                    textStyle = fieldText.copy(fontFamily = Mono),
                    shape = RoundedCornerShape(14.dp),
                    colors = heyFieldColors(),
                    keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Characters),
                    modifier = Modifier.fillMaxWidth(),
                )
                if (needPin) {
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
                }
                PinWaitLine(vm, misses, waitMs, wrong = lastWasMiss)
                val e = error
                if (e != null) T(e, Modifier.semantics { liveRegion = LiveRegionMode.Polite }, size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Danger)
            }
        },
        confirmButton = {
            TextButton(
                onClick = {
                    if (needPin && !vm.lock.checkPin(pin)) {
                        pin = ""; misses++; lastWasMiss = true
                        // during a wait the wait line says it all; otherwise plainly wrong
                        error = if (vm.lock.cooldownRemainingMs() > 0L) null else "That isn't your PIN."
                    }
                    else { onDismiss(); vm.deleteAccount() }
                },
                enabled = ready,
            ) { Text("Delete account", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = if (ready) HeyColors.Danger else HeyColors.SlateLight) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Slate) } },
    )
}

// ---- linked devices ---------------------------------------------------------------------------------

@Composable
fun LinkedDevicesScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(Unit) { vm.refreshDevices() }
    val devices = vm.devices
    var target by remember { mutableStateOf<Device?>(null) }
    var confirmFor by remember { mutableStateOf<Device?>(null) }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Linked devices", onBack = { vm.back() })
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                Box(
                    Modifier
                        .padding(horizontal = HeySpace.Gutter, vertical = 8.dp)
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(20.dp))
                        .background(HeyColors.Ground),
                ) {
                    Column(
                        Modifier
                            .fillMaxWidth()
                            .padding(20.dp),
                        verticalArrangement = Arrangement.spacedBy(16.dp),
                    ) {
                        Box(Modifier.size(48.dp).clip(CircleShape).background(HeyColors.Surface), contentAlignment = Alignment.Center) {
                            Icon(Icons.Outlined.Devices, contentDescription = null, tint = HeyColors.Ink, modifier = Modifier.size(HeySpace.Icon))
                        }
                        T(
                            "Use Hey in a browser. Open the web app and scan its QR code.",
                            size = HeyType.Body, color = HeyColors.Ink, lineHeight = 22.sp,
                        )
                        HeyButton(
                            "Link a device", onClick = { vm.open(Screen.Scan("link")) },
                            icon = Icons.Outlined.QrCodeScanner, modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }

                SectionHeader("Signed in")
                // Night 2 (security): a browser waiting to be confirmed would be able to read new messages. Said only
                // while one is waiting, next to the Confirm buttons.
                if (devices.any { it.kind != "phone" && !it.active && it.signPk != null }) {
                    T(
                        "Confirm only browsers you recognise",
                        Modifier.padding(horizontal = HeySpace.Gutter, vertical = 4.dp),
                        size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Danger,
                    )
                }
                if (devices.none { it.kind != "phone" }) {
                    T(
                        "No other devices are signed in.", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
                        size = HeyType.Secondary, color = HeyColors.Slate,
                    )
                }
                // This phone first, then the browsers. Each shows its key's fingerprint (compare it with the one the web shows).
                devices.sortedBy { if (it.kind == "phone") 0 else 1 }.forEach { d ->
                    val isPhone = d.kind == "phone"
                    val fp = vm.fingerprintShort(d.signPk)
                    val needsConfirming = !isPhone && !d.active && d.signPk != null
                    val state = when {
                        isPhone -> "This phone"
                        d.active -> "Active"
                        needsConfirming -> "Needs confirming"
                        else -> "Can't read messages"
                    }
                    val seen = if (!isPhone) d.lastSeen?.let { " · seen ${shortTime(it)}" } ?: "" else ""
                    ListRow(
                        title = { RowTitle(d.name) },
                        onClick = if (isPhone) null else ({ target = d }),
                        leading = {
                            Box(Modifier.size(44.dp).clip(CircleShape).background(HeyColors.Ground), contentAlignment = Alignment.Center) {
                                Icon(
                                    if (d.kind == "web") Icons.Outlined.Computer else Icons.Outlined.Devices,
                                    contentDescription = null, tint = HeyColors.Ink, modifier = Modifier.size(22.dp),
                                )
                            }
                        },
                        subtitle = {
                            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                RowSubtitle(
                                    "$state$seen",
                                    color = if (needsConfirming) HeyColors.Danger else HeyColors.Slate,
                                    weight = if (needsConfirming) FontWeight.Medium else FontWeight.Normal,
                                )
                                if (fp != null) T(fp, size = HeyType.Caption, family = Mono, color = HeyColors.Slate, maxLines = 1)
                            }
                        },
                        trailing = if (needsConfirming) ({ HeyButton("Confirm", onClick = { confirmFor = d }, small = true) }) else null,
                    )
                }
                Spacer(Modifier.navigationBarsPadding().height(24.dp))
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }

    val c = confirmFor
    if (c != null) {
        ConfirmDialog(
            title = "Confirm ${c.name}?",
            body = "This phone's keys changed, so ${c.name} can't read new messages until you confirm it. " +
                "Its code is ${vm.fingerprintShort(c.signPk) ?: "unknown"}: it should match the code shown in that browser.",
            confirmLabel = "Confirm",
            onConfirm = { vm.confirmDevice(c) },
            onDismiss = { confirmFor = null },
            danger = false,
        )
    }

    val t = target
    if (t != null) {
        ConfirmDialog(
            title = "Sign out ${t.name}?",
            body = "It's signed out right away. You can link it again by scanning its QR code.",
            confirmLabel = "Sign out",
            onConfirm = { vm.revokeDevice(t) },
            onDismiss = { target = null },
        )
    }
}

// ---- edit my profile --------------------------------------------------------------------------------

@Composable
fun EditProfileScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    val me = vm.me
    var name by remember { mutableStateOf(me?.name ?: "") }
    var username by remember { mutableStateOf(me?.username ?: "") }
    var headline by remember { mutableStateOf(me?.headline ?: "") }
    var bio by remember { mutableStateOf(me?.bio ?: "") }
    var company by remember { mutableStateOf(me?.company ?: "") }
    var title by remember { mutableStateOf(me?.title ?: "") }
    var location by remember { mutableStateOf(me?.location ?: "") }
    var website by remember { mutableStateOf(me?.website ?: "") }
    val savedDob = remember(me?.dob) { Dob.parse(me?.dob) }
    var dob by remember { mutableStateOf(savedDob) }
    var saving by remember { mutableStateOf(false) }
    var check by remember { mutableStateOf<Pair<Boolean, String?>?>(null) }

    LaunchedEffect(username) {
        check = null
        if (username.length < 3 || username == me?.username) return@LaunchedEffect
        kotlinx.coroutines.delay(400)
        check = vm.checkUsername(username)
    }
    val toast = vm.toast
    LaunchedEffect(toast) { if (saving && toast != null && toast != "Profile saved") saving = false }

    val unchangedUsername = username == (me?.username ?: "")
    val usernameOk = username.length >= 3 && (unchangedUsername || check?.first == true)
    val changed = me == null || name != me.name || username != (me.username ?: "") || headline != me.headline || bio != me.bio ||
        company != me.company || title != me.title || location != me.location || website != me.website || dob != savedDob
    // 7.1: the date of birth is sent only when it changed (a change means verifying the ID again).
    val dobChanged = dob != null && dob != savedDob
    val dobProblem = if (dobChanged) Dob.problem(dob, LocalDate.now()) else null
    val canSave = !saving && name.isNotBlank() && usernameOk && changed && dobProblem == null

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Edit profile", onBack = { vm.back() }) {
                Box(
                    Modifier
                        .padding(end = 4.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .clickable(enabled = canSave, onClickLabel = "Save profile", role = Role.Button) {
                            saving = true
                            vm.saveProfile(
                                MePatch(
                                    name = name.trim(), username = username.trim().ifBlank { null }, headline = headline.trim(), bio = bio.trim(),
                                    company = company.trim(), title = title.trim(), location = location.trim(), website = website.trim(),
                                    dob = dob?.takeIf { dobChanged }?.let { Dob.wire(it) },
                                ),
                            ) { saving = false; vm.back() }
                        }
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                ) {
                    T(
                        if (saving) "Saving…" else "Save",
                        size = HeyType.Body, weight = FontWeight.SemiBold,
                        color = if (canSave || saving) HeyColors.Surface else HeyColors.OnDarkMuted, // on the Ink bar
                    )
                }
            }
            Column(Modifier.weight(1f).fillMaxWidth().imePadding().verticalScroll(rememberScrollState())) {
                Column(
                    Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    EditField("Name", name, { name = it.take(80) }, KeyboardCapitalization.Words)
                    OutlinedTextField(
                        value = username,
                        // ASCII only: isLetterOrDigit() also let in "é" or "ü", which the server's USERNAME_RE ([a-z0-9_.]) refuses.
                        onValueChange = { username = it.lowercase().filter { c -> c.code < 128 && (c.isLetterOrDigit() || c == '_' || c == '.') }.take(32) },
                        label = { T("Username", size = 14.sp) },
                        prefix = { T("@", size = 16.sp, family = Mono, color = HeyColors.Slate) },
                        singleLine = true,
                        textStyle = fieldText.copy(fontFamily = Mono),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, keyboardType = KeyboardType.Ascii),
                        supportingText = {
                            val c = check
                            when {
                                username.length < 3 -> T("At least 3 letters, numbers, dots or underscores", size = 12.sp, color = HeyColors.Slate)
                                unchangedUsername -> T("This is your username", size = 12.sp, color = HeyColors.Slate)
                                c == null -> T("Checking…", size = 12.sp, color = HeyColors.Slate)
                                c.first -> T("@$username is available", size = 12.sp, color = HeyColors.Success)
                                else -> T(c.second ?: "Not available", size = 12.sp, color = HeyColors.Danger)
                            }
                        },
                        shape = RoundedCornerShape(14.dp),
                        colors = heyFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    EditField("Headline", headline, { headline = it.take(120) }, KeyboardCapitalization.Sentences, placeholder = "e.g. Founder, building Hey")
                    DobField(
                        value = dob,
                        onChange = { dob = it },
                        note = when {
                            me?.idVerified == true && dobChanged -> "Saving this removes your ID seal until you verify your ID again."
                            me?.idVerified == true -> "Must match your ID. Changing it means verifying your ID again."
                            else -> "Must match your ID. Only you see it."
                        },
                        error = dobProblem,
                        enabled = !saving,
                    )
                }

                SectionHeader("Work")
                Column(Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    EditField("Title", title, { title = it.take(100) }, KeyboardCapitalization.Words)
                    EditField("Company", company, { company = it.take(100) }, KeyboardCapitalization.Words)
                    EditField("Location", location, { location = it.take(100) }, KeyboardCapitalization.Words, placeholder = "City, country")
                    EditField("Website", website, { website = it.take(200) }, KeyboardCapitalization.None, keyboard = KeyboardType.Uri)
                }

                SectionHeader("About")
                Column(Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter)) {
                    OutlinedTextField(
                        value = bio,
                        onValueChange = { bio = it.take(2000) },
                        label = { T("Bio", size = 14.sp) },
                        placeholder = { T("A few lines about you and your work", size = 16.sp, color = HeyColors.SlateLight) },
                        supportingText = {
                            T("${bio.length} / 2000", Modifier.fillMaxWidth(), size = 12.sp, color = HeyColors.Slate, align = TextAlign.End)
                        },
                        minLines = 4,
                        textStyle = fieldText,
                        shape = RoundedCornerShape(14.dp),
                        colors = heyFieldColors(),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                Spacer(Modifier.navigationBarsPadding().height(32.dp))
            }
        }
        // Above the keyboard: a failed save is reported in a toast, usually while the keyboard is still up.
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding().padding(bottom = 24.dp))
    }
}

@Composable
private fun EditField(
    label: String,
    value: String,
    onChange: (String) -> Unit,
    cap: KeyboardCapitalization,
    placeholder: String? = null,
    keyboard: KeyboardType = KeyboardType.Text,
) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { T(label, size = 14.sp) },
        placeholder = if (placeholder != null) ({ T(placeholder, size = 16.sp, color = HeyColors.SlateLight) }) else null,
        singleLine = true,
        textStyle = fieldText,
        shape = RoundedCornerShape(14.dp),
        colors = heyFieldColors(),
        keyboardOptions = KeyboardOptions(capitalization = cap, keyboardType = keyboard),
        modifier = Modifier.fillMaxWidth(),
    )
}

// ---- privacy visibility picker ("Profile photo", "Last seen & online", "About") --------------------

private val VISIBILITY_OPTIONS = listOf("everyone" to "Everyone", "connections" to "My connections", "nobody" to "Nobody")

/** A settings row that opens a dropdown with Everyone / My connections / Nobody. */
@Composable
private fun VisibilitySettingRow(label: String, current: String, onChange: (String) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val display = VISIBILITY_OPTIONS.firstOrNull { it.first == current }?.second ?: "Everyone"
    Box {
        SettingsRow(
            Icons.Outlined.VisibilityOff, label,
            onClick = { expanded = true },
            subtitle = display,
        )
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
            VISIBILITY_OPTIONS.forEach { (value, text) ->
                DropdownMenuItem(
                    text = {
                        T(text, size = 15.sp, color = if (value == current) HeyColors.Cobalt else HeyColors.Ink,
                            weight = if (value == current) FontWeight.SemiBold else FontWeight.Normal)
                    },
                    onClick = { expanded = false; if (value != current) onChange(value) },
                )
            }
        }
    }
}

// ---- blocked people ---------------------------------------------------------------------------------

@Composable
fun BlockedScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(Unit) { vm.refreshBlocked() }
    val blocked = vm.blocked

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Blocked people", onBack = { vm.back() })
            Column(Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState())) {
                if (blocked.isEmpty()) {
                    EmptyState(
                        icon = Icons.Outlined.Block,
                        title = "Nobody is blocked",
                        body = "People you block can't message, call or find you.",
                    )
                }
                blocked.forEach { p ->
                    val handle = p.username
                    ListRow(
                        title = { RowTitle(p.name, verified = p.verified) },
                        onClick = null,
                        leading = { AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar) },
                        subtitle = if (!handle.isNullOrBlank()) ({ RowSubtitle("@$handle") }) else null,
                        trailing = {
                            HeyButton("Unblock", onClick = { vm.unblock(p.id, p.name) }, variant = Variant.OUTLINE, small = true)
                        },
                    )
                }
                Spacer(Modifier.navigationBarsPadding().height(24.dp))
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }
}
