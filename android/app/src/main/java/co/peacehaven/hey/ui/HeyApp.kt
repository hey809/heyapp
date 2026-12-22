package co.peacehaven.hey.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.ContentTransform
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBars
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Call
import androidx.compose.material.icons.filled.ChatBubble
import androidx.compose.material.icons.filled.Groups
import androidx.compose.material.icons.filled.People
import androidx.compose.material.icons.outlined.AccountCircle
import androidx.compose.material.icons.outlined.Call
import androidx.compose.material.icons.outlined.ChatBubbleOutline
import androidx.compose.material.icons.outlined.Contacts
import androidx.compose.material.icons.outlined.Devices
import androidx.compose.material.icons.outlined.Groups
import androidx.compose.material.icons.outlined.MoreVert
import androidx.compose.material.icons.outlined.People
import androidx.compose.material.icons.outlined.QrCode2
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.Stage
import co.peacehaven.hey.Tab
import co.peacehaven.hey.ui.screens.BlockedScreen
import co.peacehaven.hey.ui.screens.CallScreen
import co.peacehaven.hey.ui.screens.CallsScreen
import co.peacehaven.hey.ui.screens.ChatScreen
import co.peacehaven.hey.ui.screens.ChatsScreen
import co.peacehaven.hey.ui.screens.CreateGroupScreen
import co.peacehaven.hey.ui.screens.EditProfileScreen
import co.peacehaven.hey.ui.screens.FaceGateScreen
import co.peacehaven.hey.ui.screens.FaceVerifyFlow
import co.peacehaven.hey.ui.screens.FlipHideScreen
import co.peacehaven.hey.ui.screens.GroupChatScreen
import co.peacehaven.hey.ui.screens.GroupInfoScreen
import co.peacehaven.hey.ui.screens.GroupsScreen
import co.peacehaven.hey.ui.screens.IdVerifyFlow
import co.peacehaven.hey.ui.screens.LineScreen
import co.peacehaven.hey.ui.screens.LinkedDevicesScreen
import co.peacehaven.hey.ui.screens.LockScreen
import co.peacehaven.hey.ui.screens.LockSettingsScreen
import co.peacehaven.hey.ui.screens.MeScreen
import co.peacehaven.hey.ui.screens.MyCodeScreen
import co.peacehaven.hey.ui.screens.MyConnectionsScreen
import co.peacehaven.hey.ui.screens.PeopleScreen
import co.peacehaven.hey.ui.screens.PermissionsScreen
import co.peacehaven.hey.ui.screens.PhoneScreen
import co.peacehaven.hey.ui.screens.PrivacyScreen
import co.peacehaven.hey.ui.screens.ProfileScreen
import co.peacehaven.hey.ui.screens.ScanScreen
import co.peacehaven.hey.ui.screens.ScheduledScreen
import co.peacehaven.hey.ui.screens.SetPinScreen
import co.peacehaven.hey.ui.screens.SettingsScreen
import co.peacehaven.hey.ui.screens.SosNoticeDialog
import co.peacehaven.hey.ui.screens.SosScreen
import co.peacehaven.hey.ui.screens.SosWarningDialog
import co.peacehaven.hey.ui.screens.TermsUpdatedScreen
import co.peacehaven.hey.ui.screens.UsernameScreen
import co.peacehaven.hey.ui.screens.VerificationScreen
import co.peacehaven.hey.ui.screens.VerifyScreen
import co.peacehaven.hey.ui.screens.ViewOnceScreen
import co.peacehaven.hey.ui.screens.WelcomeScreen
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.HeyColors
import kotlin.math.roundToInt

// Notification permission (Android 13+)
import android.Manifest
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.LaunchedEffect

// ---- motion: tabs and screens glide, they never jump --------------------------------------------------

/** One duration for every navigation move (shared with the rest of the app: [HeyMotion]). */
private const val NAV_MS = HeyMotion.Nav

/** Settles like water: fast start, long soft landing. */
private val Water = HeyMotion.Water

/** Position of a tab in the bottom bar (Chats · Groups · People · Calls), so slides follow the bar, not the enum. */
private fun navIndex(tab: Tab): Int = when (tab) {
    Tab.CHATS -> 0
    Tab.GROUPS -> 1
    Tab.PEOPLE -> 2
    Tab.CALLS -> 3
}

/** Tab switch: cross-fade plus a small slide towards the tab you moved to ([offsetPx] ≈ 40 dp). */
private fun tabTransform(forward: Boolean, offsetPx: Int): ContentTransform {
    val from = if (forward) offsetPx else -offsetPx
    val enter = fadeIn(tween(NAV_MS, easing = FastOutSlowInEasing)) +
        slideInHorizontally(tween(NAV_MS, easing = Water)) { from }
    val exit = fadeOut(tween(NAV_MS, easing = FastOutSlowInEasing)) +
        slideOutHorizontally(tween(NAV_MS, easing = Water)) { -from }
    return enter togetherWith exit
}

/** Screen pushed: it glides in from the right (30 % of the width) over the old one, which eases back and dims. */
private fun pushTransform(): ContentTransform {
    val enter = fadeIn(tween(NAV_MS, easing = FastOutSlowInEasing)) +
        slideInHorizontally(tween(NAV_MS, easing = Water)) { (it * 0.3f).roundToInt() }
    val exit = fadeOut(tween(NAV_MS, easing = FastOutSlowInEasing)) +
        slideOutHorizontally(tween(NAV_MS, easing = Water)) { -(it * 0.08f).roundToInt() }
    val transform = enter togetherWith exit
    transform.targetContentZIndex = 1f // the new screen draws on top
    return transform
}

/** Screen popped: it slides out to the right and fades while the one underneath comes back. */
private fun popTransform(): ContentTransform {
    val enter = fadeIn(tween(NAV_MS, easing = FastOutSlowInEasing), initialAlpha = 0.4f) +
        slideInHorizontally(tween(NAV_MS, easing = Water)) { -(it * 0.08f).roundToInt() }
    val exit = fadeOut(tween(NAV_MS, easing = FastOutSlowInEasing)) +
        slideOutHorizontally(tween(NAV_MS, easing = Water)) { (it * 0.3f).roundToInt() }
    return enter togetherWith exit
}

/** Remembers whether the last stack change went deeper (push / replace) or back (pop). */
private class NavDirection(var depth: Int) {
    var forward = true
}

@Composable
fun HeyApp(vm: HeyViewModel) {
    // Screenshots are blocked on the view-once viewer, while locked, and in chats when the setting is on.
    // Night 2: "in chats" includes group chats. Only Screen.Chat was listed, so with "Block screenshots" on (the
    // default, and the switch promises "Chats come out blank in screenshots and recordings") a group conversation
    // could still be screenshotted or screen-recorded in full.
    val top = vm.top
    // Night 3 (SEC3): "Block screenshots" now covers every surface that shows who you talk to or what was said, not
    // only an open conversation: the chat and group lists (names + last-message previews — the same text the chat
    // shows), group info (members), a call in progress (who, with video), and the face and ID checks (a live face, a
    // photo of an identity document). With the switch off nothing here is blocked — the CI walk turns it off before its chat shots.
    // Locked and view-once stay blocked whatever the switch says.
    val inApp = vm.stage == Stage.APP
    val chatSurface = inApp && !vm.needsPinSetup && (
        top is Screen.Chat || top is Screen.GroupChat || top is Screen.GroupInfo ||
            (top == null && (vm.tab == Tab.CHATS || vm.tab == Tab.GROUPS))
        )
    val inCall = vm.activeCall != null
    // The face check streams the user's face the same way; it goes with the ID check.
    val idCheck = vm.stage == Stage.ID || vm.stage == Stage.FACE || (inApp && (top is Screen.VerifyId || top is Screen.VerifyFace))
    // Choosing a PIN is as private as typing it on the lock screen (always blocked): it is always blocked too. It was
    // caught by the "Chats tab" rule above only by accident — the stack is empty while it is drawn (walk shot 15).
    val pinSetup = vm.needsPinSetup && inApp
    SecureWindow(vm.locked || pinSetup || top is Screen.ViewOnce || (vm.blockScreenshots && (chatSurface || inCall || idCheck)))

    Box(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        when {
            // 8.1: the PIN is chosen once the account exists, as on iPhone — not as the very first thing a new
            // person sees before they know what Hey is (first emulator screenshots). Keys are protected by the
            // Android Keystore, not the PIN, so nothing before sign-in depends on it.
            vm.needsPinSetup && vm.stage == Stage.APP -> SetPinScreen(vm)
            vm.locked -> LockScreen(vm)
            // 8.0 §A: the Terms changed since this account accepted them. One screen, the same checkbox, and no way
            // past it but agreeing or signing out — what both stores ask for on a material change.
            vm.needsTermsReconsent -> TermsUpdatedScreen(vm)
            else -> when (vm.stage) {
                // 7.3 §F: the server address, then Log in or Create account, then the number.
                Stage.WELCOME -> WelcomeScreen(vm)
                Stage.PHONE -> {
                    BackHandler { vm.backToWelcome() }
                    PhoneScreen(vm)
                }
                Stage.VERIFY -> {
                    BackHandler { vm.error = null; vm.stage = Stage.PHONE }
                    VerifyScreen(vm)
                }
                Stage.USERNAME -> UsernameScreen(vm)
                // 6.0: face, then ID. Both can be left for later (Settings → Verification); the flows handle Back themselves.
                Stage.FACE -> FaceVerifyFlow(
                    vm,
                    onBack = { vm.faceBack() },
                    onPassed = { vm.faceStepDone() },
                    onLater = { vm.verificationFinished() },
                )
                Stage.ID -> IdVerifyFlow(
                    vm,
                    onBack = { vm.idBack() },
                    onDone = { vm.verificationFinished() },
                    onLater = { vm.verificationFinished() },
                    onEditName = { vm.editNameForId() },
                    onNeedFace = { vm.idBack() },
                )
                Stage.APP -> AppContent(vm)
            }
        }
        // POST_NOTIFICATIONS permission prompt (Android 13+): shown once, when sign-up is finished.
        // 8.1 (emulator walk): it used to appear right after the sign-in code, on top of "Set up your profile" — an
        // interruption in the middle of onboarding, which is where permission prompts collect refusals. It now waits
        // for the app itself: profile done, verification done or skipped, PIN chosen, not locked.
        if (vm.showNotificationPrompt && Build.VERSION.SDK_INT >= 33 && vm.stage == Stage.APP && !vm.needsPinSetup && !vm.locked) {
            val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
                vm.dismissNotificationPrompt()
            }
            ConfirmDialog(
                title = "Get told about new messages?",
                // Every claim here is checked against the code: the body is always the fixed text "New message"
                // (notify/HeyNotifications.kt), and the title is the sender's name only when the notification
                // setting allows it, otherwise just "Hey" (HeyViewModel.notifyIncoming). Hence "at most who".
                body = "Hey will show a notification when a message or a call comes in. It never shows what was " +
                    "said, at most who it is from.\n\n" +
                    "If you say no, everything still works: messages arrive as usual and you'll see them when you open " +
                    "Hey. You can turn notifications on later in the phone's Settings → Apps → Hey → Notifications.",
                confirmLabel = "Allow",
                onConfirm = {
                    vm.dismissNotificationPrompt()
                    launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
                },
                onDismiss = { vm.dismissNotificationPrompt() },
                danger = false,
                dismissLabel = "Not now",
            )
        }

        // A call sits on top of everything else (but not on top of the lock screen).
        val call = vm.activeCall
        if (call != null && !vm.locked && !vm.needsPinSetup) {
            CallScreen(vm, call)
        }
        // Emergency wipe (5.1 §5): the blocking warning a day before, and the notice after a wipe ran.
        if (!vm.locked && !vm.needsPinSetup && vm.stage == Stage.APP) {
            val warn = vm.sosWarningAt
            val ran = vm.sosNotice
            if (ran != null) SosNoticeDialog(vm, ran)
            else if (warn != null && vm.top != Screen.Sos) SosWarningDialog(vm, warn)
        }
    }
}

@Composable
private fun AppContent(vm: HeyViewModel) {
    val top = vm.top
    val depth = vm.stack.size
    // Push or pop is decided by whether the stack grew or shrank (a replace counts as forward).
    val nav = remember { NavDirection(depth) }
    if (depth != nav.depth) {
        nav.forward = depth > nav.depth
        nav.depth = depth
    }
    BackHandler(enabled = vm.stack.isNotEmpty() || vm.tab != Tab.CHATS) {
        if (!vm.back()) vm.tab = Tab.CHATS
    }
    // Night 2: the tabs leave composition whenever a screen is pushed over them, and everything they remembered went
    // with them — so coming back from a chat always put the chat list back at the top, however far down it had been
    // scrolled (likewise Groups, People and Calls). The lists' scroll states are saveable; this holder keeps them
    // while the tabs are off screen. Only the tabs: pushed screens start fresh each time, as they did.
    val saved = rememberSaveableStateHolder()
    // Night 3: "Remove animations" means no slides between screens — the new one is simply there.
    val still = rememberAnimationsRemoved()
    AnimatedContent(
        targetState = top,
        modifier = Modifier.fillMaxSize(),
        transitionSpec = {
            // A view-once photo never lingers in a fade: it appears and disappears at once.
            if (still || initialState is Screen.ViewOnce || targetState is Screen.ViewOnce) {
                EnterTransition.None togetherWith ExitTransition.None
            } else if (nav.forward) {
                pushTransform()
            } else {
                popTransform()
            }
        },
        contentKey = { it ?: "tabs" },
        label = "screen",
    ) { screen ->
        when (screen) {
            is Screen.Chat -> ChatScreen(vm, screen.userId)
            is Screen.FaceGate -> FaceGateScreen(vm, screen.userId)
            is Screen.Profile -> ProfileScreen(vm, screen.userId)
            is Screen.Permissions -> PermissionsScreen(vm, screen.userId)
            is Screen.ViewOnce -> ViewOnceScreen(vm, screen.userId, screen.messageId)
            is Screen.GroupChat -> GroupChatScreen(vm, screen.groupId)
            is Screen.GroupInfo -> GroupInfoScreen(vm, screen.groupId)
            is Screen.CreateGroup -> CreateGroupScreen(vm, screen.parentId, screen.community)
            is Screen.Scan -> ScanScreen(vm, screen.mode, screen.target)
            is Screen.Line -> LineScreen(vm, screen.userId)
            Screen.Privacy -> PrivacyScreen(vm)
            Screen.Me -> MeScreen(vm)
            Screen.Settings -> SettingsScreen(vm)
            Screen.EditProfile -> EditProfileScreen(vm)
            Screen.MyCode -> MyCodeScreen(vm)
            Screen.Blocked -> BlockedScreen(vm)
            Screen.LinkedDevices -> LinkedDevicesScreen(vm)
            Screen.LockSettings -> LockSettingsScreen(vm)
            Screen.Sos -> SosScreen(vm)
            Screen.FlipHide -> FlipHideScreen(vm)
            Screen.Scheduled -> ScheduledScreen(vm)
            Screen.Connections -> MyConnectionsScreen(vm) // Day 4 (D3)
            Screen.Verification -> VerificationScreen(vm)
            Screen.VerifyFace -> FaceVerifyFlow(
                vm,
                onBack = { vm.back() },
                // passed: on to the ID when it is still missing, otherwise back to Settings → Verification
                onPassed = { vm.back(); if (vm.me?.idVerified != true) vm.open(Screen.VerifyId) },
                onLater = { vm.back() },
                passedLabel = if (vm.me?.idVerified != true) "Continue to ID" else "Done",
                laterLabel = "Not now",
                redo = true,
            )
            Screen.VerifyId -> IdVerifyFlow(
                vm,
                onBack = { vm.back() },
                onDone = { vm.refreshVerifyStatus(); vm.back() },
                onLater = { vm.back() },
                onEditName = { vm.editNameForId() },
                onNeedFace = { vm.back(); vm.open(Screen.VerifyFace) },
                doneLabel = "Done",
                laterLabel = "Not now",
            )
            null -> saved.SaveableStateProvider("tabs") { Tabs(vm) }
        }
    }
}

/** The four tabs: content on top (each tab draws its own TabTopBar under the status bar), navigation bar below. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Tabs(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false) // Ink top bar and Ink navigation bar: light icons at both ends
    val slidePx = with(LocalDensity.current) { 40.dp.roundToPx() }
    // Saved inside AppContent's "tabs" entry, so it outlives a pushed screen too.
    val saved = rememberSaveableStateHolder()
    val still = rememberAnimationsRemoved()
    Column(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        // The navigation bar below already sits above the system bar, so the tab content (FAB included)
        // must not add the system navigation inset a second time.
        Box(
            Modifier
                .weight(1f)
                .fillMaxWidth()
                .consumeWindowInsets(WindowInsets.navigationBars),
        ) {
            AnimatedContent(
                targetState = vm.tab,
                modifier = Modifier.fillMaxSize(),
                transitionSpec = {
                    if (still) EnterTransition.None togetherWith ExitTransition.None
                    else tabTransform(forward = navIndex(targetState) > navIndex(initialState), offsetPx = slidePx)
                },
                label = "tab",
            ) { tab ->
                // Each tab keeps its own scroll position when you switch away and back (see AppContent).
                saved.SaveableStateProvider("tab:${tab.name}") {
                    when (tab) {
                        Tab.CHATS -> ChatsScreen(vm)
                        Tab.GROUPS -> GroupsScreen(vm)
                        Tab.PEOPLE -> PeopleScreen(vm)
                        Tab.CALLS -> CallsScreen(vm)
                    }
                }
            }
            // Above the nav bar and clear of the FAB.
            Toast(vm.toast, Modifier.align(Alignment.BottomCenter).padding(bottom = 88.dp))
        }
        HeyNavigationBar(vm)
    }
}

/**
 * Ink navigation bar (it extends under the system bar) with the cipher strip drifting behind the items.
 * The bar itself is painted by the Box so the canvas shows through a transparent Material container.
 */
@Composable
private fun HeyNavigationBar(vm: HeyViewModel) {
    Box(Modifier.fillMaxWidth().background(HeyColors.Ink)) {
        // 8.1 (emulator screenshots): no cipher strip here. Its digits sat on the same line as the item labels
        // ("Chats 0 1 0 Groups") on every screen of the app, which reads as a rendering fault, not decoration. The
        // field stays on the hero screens and the top bars, where there is room around the text.
        NavigationBar(containerColor = Color.Transparent, contentColor = Color.White, tonalElevation = 0.dp) {
            NavItem("Chats", Icons.Outlined.ChatBubbleOutline, Icons.Filled.ChatBubble, vm.tab == Tab.CHATS, vm.unreadTotal) { vm.tab = Tab.CHATS }
            NavItem("Groups", Icons.Outlined.Groups, Icons.Filled.Groups, vm.tab == Tab.GROUPS, vm.groupUnreadTotal) { vm.tab = Tab.GROUPS }
            NavItem("People", Icons.Outlined.People, Icons.Filled.People, vm.tab == Tab.PEOPLE, vm.requests.incoming.size) { vm.tab = Tab.PEOPLE }
            NavItem("Calls", Icons.Outlined.Call, Icons.Filled.Call, vm.tab == Tab.CALLS, vm.missedCalls) { vm.tab = Tab.CALLS }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun RowScope.NavItem(
    label: String,
    icon: ImageVector,
    selectedIcon: ImageVector,
    selected: Boolean,
    badge: Int,
    onClick: () -> Unit,
) {
    NavigationBarItem(
        selected = selected,
        onClick = onClick,
        icon = {
            BadgedBox(
                badge = {
                    if (badge > 0) {
                        Badge(
                            containerColor = HeyColors.Cobalt,
                            contentColor = Color.White,
                            // Without this a screen reader reads the tab as "Chats, 3" — now "Chats, 3 new".
                            modifier = Modifier.semantics { contentDescription = "$badge new" },
                        ) {
                            Text(if (badge > 99) "99+" else "$badge", fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 12.sp)
                        }
                    }
                },
            ) {
                Icon(if (selected) selectedIcon else icon, contentDescription = null)
            }
        },
        label = {
            Text(
                label,
                fontFamily = Body,
                fontSize = 12.sp,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
                maxLines = 1,
            )
        },
        alwaysShowLabel = true,
        colors = NavigationBarItemDefaults.colors(
            selectedIconColor = Color.White,
            selectedTextColor = Color.White,
            indicatorColor = Color(0x2E7C9BF0), // Blue400 at 18 % on Ink
            unselectedIconColor = HeyColors.OnDarkMuted,
            unselectedTextColor = HeyColors.OnDarkMuted,
        ),
    )
}

/**
 * The ⋮ main menu, placed by every tab at the right end of its TabTopBar.
 * Account things only; creation lives in each tab's FAB and sign out lives in Settings.
 */
@Composable
fun MainMenuButton(vm: HeyViewModel) {
    var open by remember { mutableStateOf(false) }
    Box {
        IconBtn(Icons.Outlined.MoreVert, "More options", { open = true }, tint = HeyColors.Surface) // on the Ink bar
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            // Night 3: each item has its icon (the same ones Settings uses), so the menu is scanned, not read.
            MainMenuItem("My profile", Icons.Outlined.AccountCircle) { open = false; vm.open(Screen.Me) }
            // Day 4 (D3): the contacts list, one tap from every tab (as WhatsApp's). CI label: "My connections".
            MainMenuItem("My connections", Icons.Outlined.Contacts) { open = false; vm.open(Screen.Connections) }
            MainMenuItem("Invite code & QR", Icons.Outlined.QrCode2) { open = false; vm.refreshAlias(); vm.open(Screen.MyCode) }
            MainMenuItem("Linked devices", Icons.Outlined.Devices) { open = false; vm.refreshDevices(); vm.open(Screen.LinkedDevices) }
            MainMenuItem("Settings", Icons.Outlined.Settings) { open = false; vm.open(Screen.Settings) }
        }
    }
}

@Composable
private fun MainMenuItem(label: String, icon: ImageVector, onClick: () -> Unit) {
    DropdownMenuItem(
        text = { T(label, size = 15.sp, color = HeyColors.Ink, maxLines = 1) },
        onClick = onClick,
        leadingIcon = { Icon(icon, contentDescription = null, tint = HeyColors.Slate) },
        modifier = Modifier.widthIn(min = 200.dp),
    )
}
