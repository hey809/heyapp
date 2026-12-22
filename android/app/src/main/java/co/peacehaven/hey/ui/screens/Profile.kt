package co.peacehaven.hey.ui.screens

import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.LocalConfiguration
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
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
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
import androidx.compose.material.icons.outlined.Cameraswitch
import androidx.compose.material.icons.outlined.CenterFocusStrong
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Computer
import androidx.compose.material.icons.outlined.Contacts
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.DeleteForever
import androidx.compose.material.icons.outlined.Devices
import androidx.compose.material.icons.outlined.Description
import androidx.compose.material.icons.outlined.Dns
import androidx.compose.material.icons.outlined.DoneAll
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Face
import androidx.compose.material.icons.outlined.Flag
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Info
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
import androidx.compose.material.icons.outlined.SearchOff
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material.icons.outlined.Tune
import androidx.compose.material.icons.outlined.VerifiedUser
import androidx.compose.material.icons.outlined.Videocam
import androidx.compose.material.icons.outlined.Visibility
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
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.LocalView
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
import co.peacehaven.hey.KeepPortraitWhileShown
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
import co.peacehaven.hey.ui.CameraPreview
import co.peacehaven.hey.ui.CipherField
import co.peacehaven.hey.ui.CipherPreset
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.Divider
import co.peacehaven.hey.ui.EmptyState
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.HeySheet
import co.peacehaven.hey.ui.HeyTextField
import co.peacehaven.hey.ui.BannerKind
import co.peacehaven.hey.ui.HeyHaptic
import co.peacehaven.hey.ui.InlineBanner
import co.peacehaven.hey.ui.LoadingState
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ListRow
import co.peacehaven.hey.ui.RowSubtitle
import co.peacehaven.hey.ui.RowTitle
import co.peacehaven.hey.ui.ReportSheet
import co.peacehaven.hey.ui.ReportTarget
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SealBadge
import co.peacehaven.hey.ui.SearchField
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SettingsRow
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.SwitchRow
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.displayPhone
import co.peacehaven.hey.ui.hasCameraPermission
import co.peacehaven.hey.ui.takePhoto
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
    /** Day 4 (D3): a tap on the photo opens it full screen (someone else's profile, when they have one). */
    onAvatarView: (() -> Unit)? = null,
    /** One sentence above the actions saying where you stand ("Request sent…"); null for none. */
    status: ProfileStatus? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    StatusBarIcons(darkIcons = false)
    var menuOpen by remember { mutableStateOf(false) }
    var sealInfo by remember { mutableStateOf(false) }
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
                                else if (onAvatarView != null) Modifier.clickable(onClickLabel = "View profile photo", role = Role.Button, onClick = onAvatarView)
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
                // Night 3: the seal said nothing about itself. It is now a word you can tap for what it means (and
                // what it doesn't) — the same brass mark also marks a sealed line, which is a different thing.
                if (verified) {
                    Row(
                        Modifier
                            .padding(top = 2.dp)
                            .clip(RoundedCornerShape(8.dp))
                            .clickable(onClickLabel = "What the seal means", role = Role.Button) { sealInfo = true }
                            .heightIn(min = 32.dp)
                            .padding(end = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        SealBadge(14.dp)
                        T("Verified · face and ID checked", size = 13.sp, weight = FontWeight.Medium, color = HeyColors.Ink, maxLines = 2)
                        Icon(Icons.Outlined.Info, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(16.dp))
                    }
                }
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

            if (status != null) {
                InlineBanner(
                    status.text,
                    Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 14.dp),
                    kind = status.kind, icon = status.icon,
                )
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
    if (sealInfo) {
        val first = firstName(name)
        InfoDialog(
            title = "What the seal means",
            body = if (vm.isSelf(id)) {
                "Your face matched an ID document that shows this name. People see the seal next to your name. " +
                    "A new date of birth, or a name that no longer matches your ID, takes it away until you verify again."
            } else {
                "$first's face matched an ID document that shows this name. It tells you who they are, not that what they say is true. " +
                    "Verifying is optional, so someone without the seal isn't necessarily fake."
            },
            onDismiss = { sealInfo = false },
        )
    }
}

/** Where you stand with someone, as a banner above the profile's actions (AU1 InlineBanner). */
private class ProfileStatus(val text: String, val kind: BannerKind = BannerKind.Info, val icon: ImageVector? = null)

/** A dialog that only explains: one "OK". */
@Composable
private fun InfoDialog(title: String, body: String, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(20.dp),
        title = { Text(title, fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = HeyColors.Ink) },
        text = { Text(body, fontFamily = Body, fontSize = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp) },
        confirmButton = { TextButton(onClick = onDismiss) { Text("OK", fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Cobalt) } },
    )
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
        LoadingState("Loading profile…", Modifier.padding(top = 48.dp))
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
    var viewPhoto by remember { mutableStateOf(false) } // Day 4 (D3): their photo, full screen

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

    // Night 3: one sentence that says where you stand, so the buttons below never have to explain themselves.
    val status = when (relation) {
        "incoming" -> ProfileStatus("$first wants to connect with you.", icon = Icons.Outlined.PersonAdd)
        "outgoing" -> ProfileStatus("Request sent. You can chat once $first accepts.", icon = Icons.Outlined.Schedule)
        "blocked" -> ProfileStatus("You blocked $first. They can't message, call or find you.", BannerKind.Error, Icons.Outlined.Block)
        "connected" -> null
        else -> ProfileStatus("Send a request to chat and call. $first decides whether to accept.", icon = Icons.Outlined.Info)
    }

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
        status = status,
        // Day 4 (D3): a new photo of theirs shows at once ("contacts_changed" bumps the version), and it opens big.
        avatarVersion = vm.avatarVersion,
        onAvatarView = if (p?.hasAvatar ?: contact?.hasAvatar ?: false) ({ viewPhoto = true }) else null,
        menu = { close ->
            if (connected) {
                DropdownMenuItem(text = { T("Permissions", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.open(Screen.Permissions(userId)) })
                DropdownMenuItem(text = { T(if (isMuted) "Unmute" else "Mute", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.toggleMute(userId) })
            }
            DropdownMenuItem(text = { T("Report…", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); reportOpen = true })
            if (relation == "blocked") {
                DropdownMenuItem(text = { T("Unblock", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.unblock(userId, name) })
            } else {
                DropdownMenuItem(text = { T("Block…", size = 15.sp, color = HeyColors.Danger) }, onClick = { close(); confirm = "block" })
            }
            if (connected) {
                DropdownMenuItem(text = { T("Disconnect…", size = 15.sp, color = HeyColors.Danger) }, onClick = { close(); confirm = "disconnect" })
            }
        },
        actions = {
            when (relation) {
                "connected" -> {
                    HeyButton("Message", onClick = { vm.open(Screen.Chat(userId)) }, icon = Icons.Outlined.ChatBubbleOutline, modifier = Modifier.weight(1f))
                    if (theirs.allowVoiceCalls) CircleOutlineBtn(Icons.Outlined.Call, "Voice call") { vm.startCall(userId, false) }
                    if (theirs.allowVideoCalls) CircleOutlineBtn(Icons.Outlined.Videocam, "Video call") { vm.startCall(userId, true) }
                }
                "outgoing" -> HeyButton(
                    "Request sent", onClick = { confirm = "withdraw" }, variant = Variant.OUTLINE,
                    icon = Icons.Outlined.Schedule, modifier = Modifier.weight(1f),
                )
                "incoming" -> {
                    HeyButton("Accept", onClick = { requestId?.let { vm.accept(it, name) } }, modifier = Modifier.weight(1f), haptic = HeyHaptic.Confirm)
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
                // Night 3: the pair alias is a card that says why it matters and opens the line page (it was a bare code
                // and "Not verified yet"). The "Line & security code" row below stays: the CI walk opens the line by it.
                LineCard(first, pairAlias, lineSealed, reissued = vm.lineReissued(userId), held = vm.lineHeld(userId)) { vm.open(Screen.Line(userId)) }
                Column(
                    Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 10.dp),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    val since = longDate(connectedAt)
                    if (since.isNotBlank()) T("Connected since $since", size = HeyType.Secondary, color = HeyColors.Slate)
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

        if (connected) {
            Divider(Modifier.fillMaxWidth())
            Spacer(Modifier.height(8.dp))
            // CI walk label: "Line & security code" (tools/android-screens.sh opens it from here).
            SettingsRow(
                Icons.Outlined.Lock, "Line & security code", onClick = { vm.open(Screen.Line(userId)) },
                subtitle = if (lineSealed) "Sealed on this phone" else "Compare codes to seal it",
            )
            SettingsRow(Icons.Outlined.Tune, "Permissions", onClick = { vm.open(Screen.Permissions(userId)) }, subtitle = "What $first can send you")
            SettingsRow(
                if (isMuted) Icons.Outlined.Notifications else Icons.Outlined.NotificationsOff,
                if (isMuted) "Unmute" else "Mute",
                onClick = { vm.toggleMute(userId) },
                subtitle = if (isMuted) "You get no notifications from $first" else "Stop notifications from $first",
            )
        }
        // Report / Block / Disconnect: reachable, but last and quiet — set apart from everyday actions by a gap, and
        // each asks before it does anything.
        Spacer(Modifier.height(16.dp))
        Divider(Modifier.fillMaxWidth())
        Spacer(Modifier.height(8.dp))
        SettingsRow(Icons.Outlined.Flag, "Report $first", onClick = { reportOpen = true })
        if (connected) SettingsRow(Icons.Outlined.PersonRemove, "Disconnect", onClick = { confirm = "disconnect" }, danger = true)
        if (relation != "blocked") SettingsRow(Icons.Outlined.Block, "Block $first", onClick = { confirm = "block" }, danger = true)
    }

    // From a profile the report carries their last messages in the 1:1 chat, if there is one (as on iPhone).
    if (reportOpen) ReportSheet(vm, ReportTarget(userId, name), onDismiss = { reportOpen = false })
    if (viewPhoto) PhotoViewer(vm, userId, name, onDismiss = { viewPhoto = false })
    when (confirm) {
        "block" -> ConfirmDialog(
            title = "Block $first?",
            body = "They can't message, call or find you, and the pair alias is deleted. You can unblock them in Settings → Blocked people.",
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
        // Night 3: the same words as the People tab ("Cancel request?"), which called the same action something else.
        "withdraw" -> ConfirmDialog(
            title = "Cancel request?",
            body = "$first won't see your request any more. You can send a new one later.",
            confirmLabel = "Cancel request",
            onConfirm = { requestId?.let { vm.cancelRequest(it, name) } },
            onDismiss = { confirm = null },
            danger = false,
            dismissLabel = "Keep it",
        )
    }
}

/**
 * The pair alias on someone's profile: the code, whether this phone has sealed it, and one sentence on why comparing
 * codes matters. Tapping it opens the line page, where the comparing is done.
 */
@Composable
private fun LineCard(first: String, alias: String?, sealed: Boolean, reissued: Boolean, held: Boolean, onClick: () -> Unit) {
    Column(
        Modifier
            .padding(horizontal = HeySpace.Gutter)
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(if (reissued || held) HeyColors.DangerBg else HeyColors.Ground)
            .clickable(onClickLabel = "Open the line page", role = Role.Button, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        T("Pair alias", size = HeyType.Caption, color = HeyColors.Slate)
        Row(verticalAlignment = Alignment.CenterVertically) {
            T(
                alias ?: "Getting $first's keys…",
                Modifier.weight(1f, fill = false),
                size = if (alias != null) 15.sp else HeyType.Secondary, family = if (alias != null) Mono else Body,
                color = if (alias != null) HeyColors.Ink else HeyColors.Slate, letterSpacing = if (alias != null) 0.5.sp else 0.sp, maxLines = 2,
            )
            if (sealed) SealBadge(15.dp, Modifier.padding(start = 6.dp))
        }
        T(
            when {
                held -> "Key changed: on hold. Hey sends $first nothing until you compare codes again or accept the new key."
                reissued -> "$first's line was re-issued. Compare codes again before you trust it."
                sealed -> "Sealed on this phone: you compared codes in person."
                else -> "Not verified yet. Compare codes in person to be sure nobody, not even the server, is in the middle."
            },
            size = HeyType.Secondary, color = if (reissued || held) HeyColors.Danger else HeyColors.Slate, lineHeight = 19.sp,
        )
        T(
            if (sealed && !reissued && !held) "View line" else "Compare codes",
            Modifier.padding(top = 2.dp),
            size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Cobalt,
        )
    }
}

// ---- my profile -------------------------------------------------------------------------------------

/**
 * Change / remove my profile photo: pick → upload (centre-cropped to a square by the view model). With no photo yet it goes straight to the
 * picker; with one it offers Choose / Remove first. Returns what a tap on the photo does. Used by My profile and by
 * Edit profile, so the photo can be changed from either.
 *
 * Night 3: an upload said nothing until "Profile photo updated" — on a slow line, a few seconds of nothing after
 * picking a photo, so people picked it again. [uploading] is true from the pick to the end of the upload.
 */
private class AvatarEditor(val open: () -> Unit, val uploading: Boolean)

/**
 * Day 4 (D3): the photo sheet is WhatsApp's: Take a photo (Hey's own camera, below), Choose a photo, View photo and
 * Remove photo. It always opens now, also with no photo yet, because there are two ways to add one.
 */
@Composable
private fun rememberAvatarEditor(vm: HeyViewModel, hasAvatar: Boolean): AvatarEditor {
    val context = LocalContext.current
    var uploading by remember { mutableStateOf(false) }
    fun upload(uri: android.net.Uri) {
        uploading = true
        vm.setAvatar(uri).invokeOnCompletion { uploading = false }
    }
    fun uploadPhoto(jpeg: ByteArray) {
        uploading = true
        vm.setAvatarPhoto(jpeg).invokeOnCompletion { uploading = false }
    }
    // Night 3 (SEC3): no "com.android.camera.action.CROP" any more. It was an implicit intent: any installed app could
    // claim it and hand back a URI of its choosing — a file private to Hey or to another app — which Hey then uploaded
    // as the photo. The picked photo goes straight to setAvatar, whose compressSquare centre-crops it to a square.
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) upload(uri)
    }
    var photoSheet by remember { mutableStateOf(false) }
    var confirmRemove by remember { mutableStateOf(false) }
    var camera by remember { mutableStateOf(false) }
    var viewing by remember { mutableStateOf(false) }
    fun pickPhoto() = picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    // Day 4 (D3): Hey's own camera (CameraX, as the face check), not the phone's camera app: no other app is handed a
    // place to write to, and nothing is saved to the gallery.
    val cameraPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) camera = true
        else vm.showToast("To take a photo, allow the camera for Hey in your phone's settings")
    }
    fun openCamera() {
        if (context.hasCameraPermission()) camera = true else cameraPermission.launch(android.Manifest.permission.CAMERA)
    }

    if (photoSheet) {
        HeySheet(onDismiss = { photoSheet = false }) {
            T(
                "Profile photo", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 8.dp).semantics { heading() },
                size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
            )
            SettingsRow(Icons.Outlined.PhotoCamera, "Take a photo", onClick = { photoSheet = false; openCamera() })
            SettingsRow(Icons.Outlined.Image, if (hasAvatar) "Choose a new photo" else "Choose a photo", onClick = { photoSheet = false; pickPhoto() })
            if (hasAvatar) {
                SettingsRow(Icons.Outlined.Visibility, "View photo", onClick = { photoSheet = false; viewing = true })
                SettingsRow(Icons.Outlined.Delete, "Remove photo", onClick = { photoSheet = false; confirmRemove = true }, danger = true)
            }
            Spacer(Modifier.navigationBarsPadding().height(8.dp))
        }
    }
    if (camera) {
        AvatarCamera(onDismiss = { camera = false }, onPhoto = { jpeg -> camera = false; uploadPhoto(jpeg) })
    }
    val me = vm.me
    if (viewing && me != null) PhotoViewer(vm, me.id, me.name.ifBlank { "You" }, onDismiss = { viewing = false })
    if (confirmRemove) {
        ConfirmDialog(
            title = "Remove photo?",
            body = "People will see your initials instead.",
            confirmLabel = "Remove",
            onConfirm = {
                uploading = true
                vm.removeAvatar().invokeOnCompletion { uploading = false }
            },
            onDismiss = { confirmRemove = false },
        )
    }
    return AvatarEditor(open = { photoSheet = true }, uploading = uploading)
}

/**
 * Day 4 (D3): take a profile photo with Hey's own camera. Live preview (front camera first, switchable), a shutter,
 * then the photo as it will be kept (the centre square, in a circle) with Retake and Use photo. Nothing is written
 * to the phone: the JPEG stays in memory until it is uploaded.
 */
@Composable
private fun AvatarCamera(onDismiss: () -> Unit, onPhoto: (ByteArray) -> Unit) {
    val context = LocalContext.current
    var front by remember { mutableStateOf(true) }
    var capture by remember { mutableStateOf<androidx.camera.core.ImageCapture?>(null) }
    var busy by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    var shot by remember { mutableStateOf<ByteArray?>(null) }
    val taken: ImageBitmap? = remember(shot) {
        shot?.let { b -> runCatching { android.graphics.BitmapFactory.decodeByteArray(b, 0, b.size)?.asImageBitmap() }.getOrNull() }
    }

    // Day 4 (D1's rule): the app rotates now, but a camera in a dialog keeps the phone in portrait while it is open
    // (MainActivity.kt). Called here, in the screen's own composition, where LocalContext is the activity.
    KeepPortraitWhileShown()
    // The kept photo's circle: at most 360 dp, and never so tall that Retake / Use photo fall off a short screen
    // (top row ~56 dp + buttons ~96 dp + margins).
    val circle = minOf(360, LocalConfiguration.current.screenWidthDp * 4 / 5, LocalConfiguration.current.screenHeightDp - 200).coerceAtLeast(160).dp
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(Color.Black)) {
            if (taken == null) {
                CameraPreview(
                    Modifier.fillMaxSize(),
                    front = front,
                    onReady = { failed = false },
                    onError = { failed = true },
                    captureRef = { capture = it },
                )
            } else {
                Box(
                    Modifier.align(Alignment.Center).size(circle)
                        .clip(CircleShape).border(2.dp, Color.White, CircleShape),
                ) {
                    androidx.compose.foundation.Image(
                        taken, contentDescription = "Your new profile photo",
                        contentScale = ContentScale.Crop, modifier = Modifier.fillMaxSize(),
                    )
                }
            }

            Column(Modifier.fillMaxSize().systemBarsPadding()) {
                Row(Modifier.fillMaxWidth().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
                    IconBtn(Icons.Outlined.Close, "Close", onDismiss, tint = Color.White)
                    T(
                        if (taken == null) "Take a photo" else "Use this photo?",
                        Modifier.weight(1f).semantics { heading() },
                        size = HeyType.Headline, weight = FontWeight.SemiBold, color = Color.White, maxLines = 1,
                    )
                }
                if (failed && taken == null) {
                    T(
                        "The camera couldn't start. Close this and choose a photo instead, or try again.",
                        Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 8.dp).semantics { liveRegion = LiveRegionMode.Polite },
                        size = HeyType.Secondary, color = Color.White, align = TextAlign.Center,
                    )
                }
                Spacer(Modifier.weight(1f))
                if (taken == null) {
                    Row(
                        Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 24.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Spacer(Modifier.size(48.dp))
                        Box(
                            Modifier
                                .size(76.dp)
                                .clip(CircleShape)
                                .border(4.dp, Color.White, CircleShape)
                                .padding(8.dp)
                                .clip(CircleShape)
                                .background(if (capture != null && !busy) Color.White else Color.White.copy(alpha = 0.4f))
                                .clickable(enabled = capture != null && !busy, onClickLabel = "Take photo", role = Role.Button) {
                                    val cap = capture ?: return@clickable
                                    busy = true
                                    takePhoto(context, cap, 1024) { bytes ->
                                        busy = false
                                        if (bytes != null) shot = bytes else failed = true
                                    }
                                }
                                .semantics { contentDescription = "Take photo" },
                        )
                        IconBtn(Icons.Outlined.Cameraswitch, "Switch camera", { capture = null; front = !front }, tint = Color.White)
                    }
                } else {
                    Row(
                        Modifier.fillMaxWidth().padding(horizontal = HeySpace.Gutter, vertical = 24.dp),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        HeyButton("Retake", onClick = { shot = null }, variant = Variant.GHOST_LIGHT, modifier = Modifier.weight(1f))
                        HeyButton("Use photo", onClick = { shot?.let(onPhoto) }, variant = Variant.WHITE, modifier = Modifier.weight(1f))
                    }
                }
            }
        }
    }
}

/**
 * Day 4 (D3): a profile photo full screen, as WhatsApp opens one: tap the photo on a profile (or View photo on your
 * own). Shows the same copy the lists use; nothing is saved.
 */
@Composable
private fun PhotoViewer(vm: HeyViewModel, userId: String, name: String, onDismiss: () -> Unit) {
    var bitmap by remember(userId) { mutableStateOf<ImageBitmap?>(null) }
    var loaded by remember(userId) { mutableStateOf(false) }
    LaunchedEffect(userId, vm.avatarVersion) {
        bitmap = vm.avatar(userId)
        loaded = true
    }
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Box(Modifier.fillMaxSize().background(Color.Black)) {
            val b = bitmap
            if (b != null) {
                androidx.compose.foundation.Image(
                    b, contentDescription = "$name's profile photo",
                    contentScale = ContentScale.Fit,
                    // fillMaxSize + Fit: the whole square photo in portrait AND landscape (a width-based square was
                    // taller than a landscape screen and cut off top and bottom).
                    modifier = Modifier.fillMaxSize(),
                )
            } else {
                T(
                    if (loaded) "This photo can't be shown right now." else "Loading photo…",
                    Modifier.align(Alignment.Center).padding(HeySpace.Gutter).semantics { liveRegion = LiveRegionMode.Polite },
                    size = HeyType.Secondary, color = Color.White, align = TextAlign.Center,
                )
            }
            Row(Modifier.fillMaxWidth().systemBarsPadding().padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
                IconBtn(Icons.Outlined.Close, "Close", onDismiss, tint = Color.White)
                T(name, Modifier.weight(1f).semantics { heading() }, size = HeyType.Headline, weight = FontWeight.SemiBold, color = Color.White, maxLines = 1)
            }
        }
    }
}

@Composable
fun MeScreen(vm: HeyViewModel) {
    val me = vm.me
    // The country list sets the code apart in my number (displayPhone); after a restart it may not be loaded yet.
    LaunchedEffect(Unit) { vm.loadCountries() }
    val avatar = rememberAvatarEditor(vm, me?.hasAvatar == true)

    if (me == null) {
        ProfileLoading(vm)
        return
    }

    val openCode: () -> Unit = { vm.refreshAlias(); vm.open(Screen.MyCode) }
    val edit: () -> Unit = { vm.open(Screen.EditProfile) }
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
        onAvatarClick = avatar.open,
        status = if (avatar.uploading) ProfileStatus("Updating your photo…", icon = Icons.Outlined.PhotoCamera) else null,
        menu = { close ->
            DropdownMenuItem(text = { T("Edit profile", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); edit() })
            DropdownMenuItem(text = { T("Change photo", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); avatar.open() })
            DropdownMenuItem(text = { T("Invite code & QR", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); openCode() })
            DropdownMenuItem(text = { T("My connections", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.open(Screen.Connections) })
            DropdownMenuItem(text = { T("Settings", size = 15.sp, color = HeyColors.Ink) }, onClick = { close(); vm.open(Screen.Settings) })
        },
        actions = {
            HeyButton(
                "Edit profile", onClick = edit, variant = Variant.OUTLINE,
                icon = Icons.Outlined.Edit, modifier = Modifier.weight(1f),
            )
            CircleOutlineBtn(Icons.Outlined.Share, "Share profile", openCode)
        },
    ) {
        // Night 3: what's missing is offered where it would show, one tap into Edit profile — instead of an empty
        // profile that doesn't say a headline, a bio or a photo is possible.
        val missing = buildList {
            if (!me.hasAvatar) add("a photo")
            if (me.headline.isBlank()) add("a headline")
            if (me.title.isBlank() && me.company.isBlank()) add("your work")
        }
        if (missing.isNotEmpty()) {
            InlineBanner(
                "Add ${joinWithAnd(missing)} so people know it's you.",
                Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, bottom = 12.dp),
                icon = Icons.Outlined.Add,
                actionLabel = "Add",
                onAction = { if (!me.hasAvatar && missing.size == 1) avatar.open() else edit() },
            )
        }
        ProfileSection("About") {
            if (me.bio.isNotBlank()) BioText(me.bio)
            else SettingsRow(Icons.Outlined.Add, "Add a short bio", onClick = edit)
        }
        if (me.title.isNotBlank() || me.company.isNotBlank()) ProfileSection("Experience") { ExperienceRow(me.title, me.company) }
        // Day 4 (D3): the people you're connected with, as on a LinkedIn profile, one tap into the A to Z list.
        ProfileSection("Connections") {
            val n = vm.myConnections.size
            SettingsRow(
                Icons.Outlined.Contacts, "My connections",
                onClick = { vm.open(Screen.Connections) },
                subtitle = if (n == 0) "Nobody yet. Share your invite code to connect" else "${ConnectionIndex.countText(n)} · A to Z",
            )
        }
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
            SettingsRow(Icons.Outlined.QrCode2, "Invite code & QR", onClick = openCode, subtitle = "Let people send you a request")
        }
        ProfileSection("Verification") {
            // 6.0: the server checks the face and the ID; the details and retries are in Settings → Verification.
            SettingsRow(
                Icons.Outlined.Face, "Face check",
                onClick = { vm.open(Screen.Verification) },
                subtitle = if (me.faceVerified) "Verified" else "Not done · optional",
            )
            SettingsRow(
                Icons.Outlined.Badge, "ID",
                onClick = { vm.open(Screen.Verification) },
                subtitle = if (me.idVerified) "Verified" else "Not done · optional",
            )
        }
    }
}

/** "a, b and c". */
private fun joinWithAnd(items: List<String>): String = when (items.size) {
    0 -> ""
    1 -> items[0]
    else -> items.dropLast(1).joinToString(", ") + " and " + items.last()
}

// ---- settings ---------------------------------------------------------------------------------------

/**
 * One row of Settings and the words it is found by. [words] holds its title, its subtitle and other words people
 * might type for it ("pin", "fingerprint" for App lock).
 */
private class SettingEntry(val words: String, val content: @Composable () -> Unit)

/** Settings search: every word typed must appear in the row's words or its section's title. */
private class SettingsFilter(query: String) {
    private val terms = query.trim().lowercase().split(Regex("\\s+")).filter { it.isNotBlank() }
    val active: Boolean get() = terms.isNotEmpty()
    fun matches(section: String, words: String): Boolean {
        if (terms.isEmpty()) return true
        val hay = "$section $words".lowercase()
        return terms.all { it in hay }
    }
}

/** A titled group of rows; while searching, only its matching rows (and nothing at all if none match). */
@Composable
private fun SettingsGroup(title: String, filter: SettingsFilter, entries: List<SettingEntry>): Boolean {
    val shown = entries.filter { filter.matches(title, it.words) }
    if (shown.isEmpty()) return false
    SectionHeader(title)
    shown.forEach { it.content() }
    return true
}

private fun lockAfterText(seconds: Int): String = when {
    seconds <= 0 -> "Locks immediately"
    seconds < 60 -> "Locks after $seconds seconds"
    seconds == 60 -> "Locks after 1 minute"
    seconds % 60 == 0 -> "Locks after ${seconds / 60} minutes"
    else -> "Locks after ${seconds / 60} min"
}

/**
 * Settings.
 *
 * Night 3: grouped the way people look for things — Account, Privacy & security, Notifications, Chats, Devices,
 * Help & legal, About — with a short line under every row, and searchable from the top ("lock", "blocked",
 * "notifications"). Sign out and Delete account sit apart at the very bottom. Emergency wipe and Flip to hide are
 * reachable from here directly instead of only through Privacy & encryption.
 *
 * CI walk (tools/android-screens.sh) relies on: "Block screenshots" being on the FIRST screen without scrolling (it is
 * tapped straight after opening Settings on a 320 × 640 dp emulator), and "App lock" / "Sign out" being reachable by
 * scrolling. Keep Block screenshots the first row of Privacy & security and Account to two rows.
 */
@Composable
fun SettingsScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    LaunchedEffect(Unit) { vm.refreshBlocked(); vm.refreshSos() }
    val me = vm.me
    val live = vm.live
    val blockedCount = vm.blocked.size
    val sos = vm.sos
    val context = LocalContext.current
    var confirmSignOut by remember { mutableStateOf(false) }
    var confirmDelete by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }
    val filter = SettingsFilter(query)
    val legalUri = LocalUriHandler.current
    fun openLegal(url: String?, what: String) {
        if (url == null) { vm.showToast("The $what page isn't available right now"); return }
        if (runCatching { legalUri.openUri(url) }.isFailure) vm.showToast("No app on this phone can open $url")
    }
    fun openSystemNotifications() {
        val intent = android.content.Intent(android.provider.Settings.ACTION_APP_NOTIFICATION_SETTINGS)
            .putExtra(android.provider.Settings.EXTRA_APP_PACKAGE, context.packageName)
            .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
        if (runCatching { context.startActivity(intent) }.isFailure) vm.showToast("Open your phone's Settings app › Apps › Hey › Notifications")
    }

    val account = listOf(
        SettingEntry("invite code qr share connect request") {
            SettingsRow(
                Icons.Outlined.QrCode2, "Invite code & QR",
                onClick = { vm.refreshAlias(); vm.open(Screen.MyCode) },
                subtitle = "Let people send you a request",
            )
        },
        SettingEntry("verification verify face id seal badge") {
            SettingsRow(
                Icons.Outlined.VerifiedUser, "Verification",
                onClick = { vm.open(Screen.Verification) },
                subtitle = when {
                    me?.verified == true -> "Face and ID verified"
                    me?.faceVerified == true -> "Face verified · ID not done"
                    else -> "Not verified yet · optional"
                },
            )
        },
    )
    val privacy = listOf(
        SettingEntry("block screenshots screen recording capture") {
            SwitchRow(
                Icons.Outlined.Screenshot, "Block screenshots", "Chats, calls and your ID check come out blank in screenshots and recordings",
                checked = vm.blockScreenshots,
            ) { vm.setBlockScreenshotsOn(it) }
        },
        SettingEntry("app lock pin fingerprint face unlock biometric timeout lock after") {
            SettingsRow(
                Icons.Outlined.Lock, "App lock", onClick = { vm.open(Screen.LockSettings) },
                subtitle = if (vm.lock.hasPin) "PIN and fingerprint · ${lockAfterText(vm.lock.lockAfterSeconds)}" else "PIN and fingerprint",
            )
        },
        SettingEntry("private account hide me from people search discoverable") {
            SwitchRow(
                Icons.Outlined.VisibilityOff, "Private account", "Hide me from People search",
                checked = me?.discoverable == false, enabled = me != null,
            ) { vm.setDiscoverable(!it) }
        },
        SettingEntry("read receipts seen ticks") {
            SwitchRow(
                Icons.Outlined.DoneAll, "Read receipts", "Let people see when you've read their messages",
                checked = me?.readReceipts != false, enabled = me != null,
            ) { vm.setReadReceipts(it) }
        },
        SettingEntry("profile photo picture who can see visibility") {
            VisibilitySettingRow(Icons.Outlined.Image, "Profile photo", me?.profilePhotoVisibility ?: "everyone") { vm.setProfilePhotoVisibility(it) }
        },
        SettingEntry("last seen online status who can see visibility") {
            VisibilitySettingRow(Icons.Outlined.Schedule, "Last seen & online", me?.lastSeenVisibility ?: "everyone") { vm.setLastSeenVisibility(it) }
        },
        SettingEntry("about bio who can see visibility") {
            VisibilitySettingRow(Icons.Outlined.Description, "About", me?.aboutVisibility ?: "everyone") { vm.setAboutVisibility(it) }
        },
        SettingEntry("blocked people unblock") {
            SettingsRow(
                Icons.Outlined.Block, "Blocked people",
                onClick = { vm.refreshBlocked(); vm.open(Screen.Blocked) },
                subtitle = when {
                    blockedCount == 1 -> "1 person"
                    blockedCount > 1 -> "$blockedCount people"
                    else -> "Nobody is blocked"
                },
            )
        },
        SettingEntry("emergency wipe sos delete chats stolen phone") {
            SettingsRow(
                Icons.Outlined.DeleteForever, "Emergency wipe",
                onClick = { vm.open(Screen.Sos) },
                subtitle = when {
                    sos == null -> "Delete your chats everywhere if you stop using Hey"
                    sos.afterSeconds <= 0 -> "Off"
                    else -> "On · after ${sos.afterSeconds / 86_400} day${if (sos.afterSeconds / 86_400 == 1L) "" else "s"} without sending a message"
                },
            )
        },
        SettingEntry("flip to hide decoy face down panic") {
            SettingsRow(
                Icons.Outlined.ScreenRotation, "Flip to hide",
                onClick = { vm.open(Screen.FlipHide) },
                subtitle = if (vm.flipEnabled) "On · opens ${vm.decoyLabel ?: "the home screen"}" else "Off · turn the phone face down to hide Hey",
            )
        },
        SettingEntry("privacy encryption encrypted keys server location lock links disappearing backups how it works") {
            SettingsRow(Icons.Outlined.Shield, "Privacy & encryption", onClick = { vm.open(Screen.Privacy) }, subtitle = "What is encrypted and what the server keeps")
        },
        // 7.3 §A: the room check is no longer a switch. It protected the SENDER, so the person receiving
        // a photo could not be the one allowed to turn it off. It is stated here as a fact, not an option.
        SettingEntry("room check view once photo camera") {
            SettingsRow(
                Icons.Outlined.CenterFocusStrong, "Room check for view-once",
                onClick = null,
                subtitle = "Always on. A view-once photo opens only in a lit room, with your face in the frame " +
                    "and no camera pointed at the screen, and the same applies to anyone you send one to.",
            )
        },
    )
    val notifications = listOf(
        SettingEntry("notification previews pop up message text hidden sender") { NotificationSettingRow(vm) },
        SettingEntry("notifications sound vibration badges system android") {
            SettingsRow(
                Icons.Outlined.Notifications, "Sounds & alerts",
                onClick = { openSystemNotifications() },
                subtitle = "Sound, vibration and badges, in your phone's settings",
            )
        },
    )
    val chats = listOf(
        SettingEntry("scheduled messages send later") {
            SettingsRow(Icons.Outlined.Schedule, "Scheduled messages", onClick = { vm.open(Screen.Scheduled) }, subtitle = "Messages waiting to be sent")
        },
        SettingEntry("voice mask voice notes calls disguise") { VoiceMaskSettingRow(vm) },
    )
    val devices = listOf(
        SettingEntry("linked devices browser web computer link") {
            SettingsRow(
                Icons.Outlined.Devices, "Linked devices",
                onClick = { vm.refreshDevices(); vm.open(Screen.LinkedDevices) },
                subtitle = "Use Hey in a browser",
            )
        },
        SettingEntry("server address connection connected ${vm.serverAddress}") {
            Row(
                Modifier.fillMaxWidth().heightIn(min = 68.dp).padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(16.dp), // as SettingsRow (AU1: 16 dp icon → text)
            ) {
                Icon(Icons.Outlined.Dns, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(HeySpace.Icon))
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    T("Server", size = HeyType.Body, color = HeyColors.Ink)
                    T(vm.serverAddress, size = 13.sp, family = Mono, color = HeyColors.Slate, maxLines = 2)
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Box(Modifier.size(8.dp).clip(CircleShape).background(if (live) HeyColors.Online else HeyColors.LineStrong))
                        T(if (live) "Connected" else "Not connected · retrying…", size = HeyType.Secondary, color = HeyColors.Slate)
                    }
                }
            }
        },
    )
    // Night 2: the Privacy Policy and Terms were reachable only from the sign-up checkbox, so a signed-in
    // person had no way back to them — Google Play's User Data policy wants the privacy policy inside the
    // app as well as in the listing, and the iPhone has both under About. Same server pages as the checkbox.
    val help = listOf(
        SettingEntry("privacy policy legal data") {
            SettingsRow(Icons.Outlined.PrivacyTip, "Privacy policy", onClick = { openLegal(vm.privacyUrl(), "Privacy Policy") }, subtitle = "What Hey collects and why")
        },
        SettingEntry("terms of service legal rules") {
            SettingsRow(Icons.Outlined.Description, "Terms", onClick = { openLegal(vm.termsUrl(), "Terms") }, subtitle = "The rules for using Hey")
        },
    )
    val about = listOf(
        SettingEntry("version about build hey ${BuildConfig.VERSION_NAME}") {
            // Was the literal "Hey 6.1" — three releases stale (this build is versionName 8.0).
            SettingsRow(Icons.Outlined.Info, "Version", onClick = null, subtitle = "Hey ${BuildConfig.VERSION_NAME}")
        },
    )
    val leave = listOf(
        SettingEntry("sign out log out logout") {
            SettingsRow(
                Icons.AutoMirrored.Outlined.Logout, "Sign out", onClick = { confirmSignOut = true }, danger = true,
                subtitle = "Signing back in needs a code sent to your phone",
            )
        },
        SettingEntry("delete account erase remove close") {
            SettingsRow(
                Icons.Outlined.Delete, "Delete account", onClick = { confirmDelete = true }, danger = true,
                subtitle = "Your profile, chats, face template and ID details. Can't be undone",
            )
        },
    )

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Settings", onBack = { vm.back() })
            Column(Modifier.weight(1f).fillMaxWidth().imePadding().verticalScroll(rememberScrollState())) {
                SearchField(
                    value = query,
                    onChange = { query = it.take(40) },
                    placeholder = "Search settings",
                    modifier = Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 8.dp, bottom = 8.dp),
                )
                if (me != null && !filter.active) {
                    val sub = me.username?.let { "@$it" } ?: me.headline
                    ListRow(
                        title = { RowTitle(me.name.ifBlank { "You" }, verified = me.verified) },
                        onClick = { vm.open(Screen.Me) },
                        leading = { AvatarImage(me.id, me.name, me.hasAvatar, { vm.avatar(it) }, 56.dp, version = vm.avatarVersion) },
                        subtitle = {
                            if (sub.isNotBlank()) RowSubtitle(sub)
                            RowSubtitle("View and edit", color = HeyColors.Cobalt) // short: "…your profile" was cut at the largest font (walk 84)
                        },
                        trailing = {
                            Icon(Icons.AutoMirrored.Outlined.KeyboardArrowRight, contentDescription = null, tint = HeyColors.SlateLight, modifier = Modifier.size(HeySpace.Icon))
                        },
                    )
                    Divider(Modifier.fillMaxWidth())
                }

                // Each group draws itself only if something in it matches; `or` (not `||`) so every group is drawn.
                val any = SettingsGroup("Account", filter, account) or
                    SettingsGroup("Privacy & security", filter, privacy) or
                    SettingsGroup("Notifications", filter, notifications) or
                    SettingsGroup("Chats", filter, chats) or
                    SettingsGroup("Devices", filter, devices) or
                    SettingsGroup("Help & legal", filter, help) or
                    SettingsGroup("About", filter, about)

                // Sign out and Delete account: apart from everything else, at the very end, red, and each confirms.
                val leaving = leave.filter { filter.matches("", it.words) }
                if (leaving.isNotEmpty()) {
                    Spacer(Modifier.height(24.dp))
                    Box(Modifier.fillMaxWidth().height(8.dp).background(HeyColors.Ground))
                    Spacer(Modifier.height(8.dp))
                    leaving.forEach { it.content() }
                }
                if (!any && leaving.isEmpty()) {
                    EmptyState(
                        Icons.Outlined.SearchOff, "No settings found",
                        "Try another word, like lock, blocked or notifications.",
                    )
                }
                Spacer(Modifier.navigationBarsPadding().height(24.dp))
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding().padding(bottom = 24.dp))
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
                        "Confirm only browsers you recognise: you'll scan the code on its screen",
                        Modifier.padding(horizontal = HeySpace.Gutter, vertical = 4.dp),
                        size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.Danger,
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
                // After "This phone", not above it (walk 67 read "No other devices are signed in." over the phone's row).
                if (devices.none { it.kind != "phone" }) {
                    T(
                        "No browsers are linked. Use Link a device above to add one.", Modifier.padding(horizontal = HeySpace.Gutter, vertical = 8.dp),
                        size = HeyType.Secondary, color = HeyColors.Slate,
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
            // Night 3 (SEC3/SEC2): confirming from this list no longer certifies a browser — a tap can't tell your
            // browser from one someone else linked. Scanning the QR on its screen proves it's the one in front of you.
            body = "Open Hey for web on ${c.name} and scan the QR code it shows. Scanning proves it's your browser, not one someone else linked. " +
                "Its code should read ${vm.fingerprintShort(c.signPk) ?: "unknown"}.",
            confirmLabel = "Scan its code",
            onConfirm = { vm.open(Screen.Scan("confirm", c.id)) },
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

/** Website: optional; if given, one word with a dot in it ("example.com", "https://example.com/me"). */
private fun websiteProblem(w: String): String? {
    val t = w.trim()
    if (t.isEmpty()) return null
    if (t.any { it.isWhitespace() }) return "A web address has no spaces"
    val host = t.removePrefix("https://").removePrefix("http://").substringBefore('/')
    if (!host.contains('.') || host.startsWith('.') || host.endsWith('.')) return "Enter a web address, like example.com"
    return null
}

/**
 * Edit profile.
 *
 * Night 3: the photo is here too (it was only on My profile, behind a tap on the picture); every field says what is
 * wrong with it, under it, as you type — an empty name, a taken username, a website with a space — instead of a
 * greyed-out Save with no reason; the headline counts its 120 characters; Save shows "Saving…" and stays put on an
 * error; and leaving with unsaved changes asks first instead of dropping them.
 */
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
    var confirmDiscard by remember { mutableStateOf(false) }
    val avatar = rememberAvatarEditor(vm, me?.hasAvatar == true)

    LaunchedEffect(username) {
        check = null
        if (username.length < 3 || username == me?.username) return@LaunchedEffect
        kotlinx.coroutines.delay(400)
        check = vm.checkUsername(username)
    }

    val unchangedUsername = username == (me?.username ?: "")
    val usernameOk = username.length >= 3 && (unchangedUsername || check?.first == true)
    val changed = me == null || name != me.name || username != (me.username ?: "") || headline != me.headline || bio != me.bio ||
        company != me.company || title != me.title || location != me.location || website != me.website || dob != savedDob
    // 7.1: the date of birth is sent only when it changed (a change means verifying the ID again).
    val dobChanged = dob != null && dob != savedDob
    val dobProblem = if (dobChanged) Dob.problem(dob, LocalDate.now()) else null
    val nameProblem = if (name.isBlank()) "Your name can't be empty" else null
    val webProblem = websiteProblem(website)
    val canSave = !saving && nameProblem == null && usernameOk && changed && dobProblem == null && webProblem == null

    fun save() {
        if (!canSave) return
        saving = true
        vm.saveProfile(
            MePatch(
                name = name.trim(), username = username.trim().ifBlank { null }, headline = headline.trim(), bio = bio.trim(),
                company = company.trim(), title = title.trim(), location = location.trim(), website = website.trim(),
                dob = dob?.takeIf { dobChanged }?.let { Dob.wire(it) },
            ),
        ) { vm.back() }.invokeOnCompletion { saving = false } // an error leaves the form as it was, with the toast
    }
    fun leave() { if (changed && me != null && !saving) confirmDiscard = true else vm.back() }
    BackHandler(enabled = changed && me != null && !saving) { confirmDiscard = true }

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Column(Modifier.fillMaxSize()) {
            ScreenTopBar("Edit profile", onBack = { leave() }) {
                Box(
                    Modifier
                        .padding(end = 4.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .clickable(enabled = canSave, onClickLabel = "Save profile", role = Role.Button) { save() }
                        .heightIn(min = 48.dp)
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                    contentAlignment = Alignment.Center,
                ) {
                    T(
                        if (saving) "Saving…" else "Save",
                        size = HeyType.Body, weight = FontWeight.SemiBold,
                        color = if (canSave || saving) HeyColors.Surface else HeyColors.OnDarkMuted, // on the Ink bar
                    )
                }
            }
            Column(Modifier.weight(1f).fillMaxWidth().imePadding().verticalScroll(rememberScrollState())) {
                // ---- photo ----
                if (me != null) {
                    Row(
                        Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 16.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(16.dp),
                    ) {
                        Box(
                            Modifier.clip(CircleShape).clickable(onClickLabel = "Change profile photo", role = Role.Button, onClick = avatar.open)
                                .semantics { contentDescription = "Profile photo" },
                        ) {
                            AvatarImage(me.id, name.ifBlank { me.name }, me.hasAvatar, { vm.avatar(it) }, 72.dp, version = vm.avatarVersion)
                        }
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            HeyButton(
                                if (me.hasAvatar) "Change photo" else "Add a photo",
                                onClick = avatar.open, variant = Variant.OUTLINE, small = true, icon = Icons.Outlined.PhotoCamera,
                            )
                            if (avatar.uploading) {
                                T("Updating your photo…", Modifier.semantics { liveRegion = LiveRegionMode.Polite }, size = HeyType.Caption, color = HeyColors.Slate)
                            }
                        }
                    }
                }

                Column(
                    Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    EditField(
                        "Name", name, { name = it.take(80) }, KeyboardCapitalization.Words,
                        error = nameProblem, help = "Your real name. People find you by it.",
                    )
                    OutlinedTextField(
                        value = username,
                        // ASCII only: isLetterOrDigit() also let in "é" or "ü", which the server's USERNAME_RE ([a-z0-9_.]) refuses.
                        onValueChange = { username = it.lowercase().filter { c -> c.code < 128 && (c.isLetterOrDigit() || c == '_' || c == '.') }.take(32) },
                        label = { T("Username", size = 14.sp) },
                        prefix = { T("@", size = 16.sp, family = Mono, color = HeyColors.Slate) },
                        singleLine = true,
                        isError = username.length >= 3 && !unchangedUsername && check?.first == false,
                        textStyle = fieldText.copy(fontFamily = Mono),
                        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, keyboardType = KeyboardType.Ascii),
                        supportingText = {
                            val c = check
                            val (text, color) = when {
                                username.length < 3 -> "At least 3 letters, numbers, dots or underscores" to HeyColors.Slate
                                unchangedUsername -> "This is your username" to HeyColors.Slate
                                c == null -> "Checking…" to HeyColors.Slate
                                c.first -> "@$username is available" to HeyColors.Success
                                else -> (c.second ?: "Not available") to HeyColors.Danger
                            }
                            T(text, Modifier.semantics { liveRegion = LiveRegionMode.Polite }, size = 12.sp, color = color)
                        },
                        shape = RoundedCornerShape(14.dp),
                        colors = heyFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    EditField(
                        "Headline", headline, { headline = it.take(120) }, KeyboardCapitalization.Sentences,
                        placeholder = "e.g. Founder, building Hey",
                        help = "Shown under your name · ${headline.length} / 120",
                    )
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
                    EditField(
                        "Website", website, { website = it.take(200) }, KeyboardCapitalization.None, keyboard = KeyboardType.Uri,
                        placeholder = "example.com", error = webProblem,
                    )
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

                // The same Save at the end of the form, where a thumb that has scrolled through it is.
                HeyButton(
                    "Save changes",
                    onClick = { save() },
                    enabled = canSave || saving,
                    loading = saving,
                    modifier = Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 20.dp),
                )
                if (!changed && me != null) {
                    T(
                        "No changes yet",
                        Modifier.fillMaxWidth().padding(top = 8.dp),
                        size = HeyType.Caption, color = HeyColors.Slate, align = TextAlign.Center,
                    )
                }
                Spacer(Modifier.navigationBarsPadding().height(32.dp))
            }
        }
        // Above the keyboard: a failed save is reported in a toast, usually while the keyboard is still up.
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().imePadding().padding(bottom = 24.dp))
    }

    if (confirmDiscard) {
        ConfirmDialog(
            title = "Discard changes?",
            body = "What you changed on this page isn't saved.",
            confirmLabel = "Discard",
            onConfirm = { vm.back() },
            onDismiss = { confirmDiscard = false },
            dismissLabel = "Keep editing",
        )
    }
}

/** One profile field: AU1's HeyTextField (label, help or error underneath, error read out by TalkBack). */
@Composable
private fun EditField(
    label: String,
    value: String,
    onChange: (String) -> Unit,
    cap: KeyboardCapitalization,
    placeholder: String? = null,
    keyboard: KeyboardType = KeyboardType.Text,
    /** Shown in red under the field, and the field is marked as wrong. */
    error: String? = null,
    /** A quiet line under the field when there is no error. */
    help: String? = null,
) {
    HeyTextField(
        value = value,
        onValueChange = onChange,
        label = label,
        placeholder = placeholder,
        help = help,
        error = error,
        keyboardOptions = KeyboardOptions(capitalization = cap, keyboardType = keyboard),
    )
}

// ---- privacy visibility picker ("Profile photo", "Last seen & online", "About") --------------------

private val VISIBILITY_OPTIONS = listOf("everyone" to "Everyone", "connections" to "My connections", "nobody" to "Nobody")

/** A settings row that opens a dropdown with Everyone / My connections / Nobody. */
@Composable
private fun VisibilitySettingRow(icon: ImageVector, label: String, current: String, onChange: (String) -> Unit) {
    var expanded by remember { mutableStateOf(false) }
    val display = VISIBILITY_OPTIONS.firstOrNull { it.first == current }?.second ?: "Everyone"
    Box {
        // Night 3: each had the same crossed-out eye, and the subtitle was a bare "Everyone" — who? Now its own icon
        // and "Who can see it: Everyone".
        SettingsRow(
            icon, label,
            onClick = { expanded = true },
            subtitle = "Who can see it: $display",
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
                        leading = { AvatarImage(p.id, p.name, p.hasAvatar, { vm.avatar(it) }, HeySpace.ListAvatar, version = vm.avatarVersion) },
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
