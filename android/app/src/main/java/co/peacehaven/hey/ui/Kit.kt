package co.peacehaven.hey.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import kotlin.math.cos
import kotlin.math.sin

/*
 * Hey UI kit. Every screen is built from these, so spacing, sizes and behaviour stay identical everywhere.
 * See DESIGN.md for when to use what.
 */

// ---- the seal (signature element) -----------------------------------------------------------

/**
 * A small brass wax seal with a check: used ONLY for "verified", and (via [SealMark]) for view-once
 * and private-account moments. Never as decoration.
 */
@Composable
fun SealBadge(size: Dp = 16.dp, modifier: Modifier = Modifier, color: Color = HeyColors.Brass) {
    Canvas(modifier.size(size).semantics { contentDescription = "Verified" }) {
        val r = this.size.minDimension / 2f
        val c = Offset(r, r)
        // scalloped edge: 12 bumps
        val path = Path()
        val bumps = 12
        for (i in 0..bumps * 4) {
            val a = (i.toFloat() / (bumps * 4)) * 2f * Math.PI.toFloat()
            val wobble = 0.9f + 0.1f * cos(a * bumps)
            val p = Offset(c.x + cos(a) * r * wobble, c.y + sin(a) * r * wobble)
            if (i == 0) path.moveTo(p.x, p.y) else path.lineTo(p.x, p.y)
        }
        path.close()
        drawPath(path, color)
        // check mark
        val check = Path().apply {
            moveTo(c.x - r * 0.38f, c.y + r * 0.02f)
            lineTo(c.x - r * 0.08f, c.y + r * 0.32f)
            lineTo(c.x + r * 0.42f, c.y - r * 0.30f)
        }
        drawPath(check, Color.White, style = Stroke(width = r * 0.22f, cap = StrokeCap.Round, join = StrokeJoin.Round))
    }
}

/** A larger seal with a label inside (e.g. "1×" for view-once). */
@Composable
fun SealMark(text: String, size: Dp = 44.dp, dim: Boolean = false, onDark: Boolean = false) {
    val fill = when {
        dim -> HeyColors.LineStrong
        onDark -> HeyColors.BrassBright
        else -> HeyColors.Brass
    }
    Box(Modifier.size(size), contentAlignment = Alignment.Center) {
        Canvas(Modifier.size(size)) {
            val r = this.size.minDimension / 2f
            val c = Offset(r, r)
            val path = Path()
            val bumps = 14
            for (i in 0..bumps * 4) {
                val a = (i.toFloat() / (bumps * 4)) * 2f * Math.PI.toFloat()
                val wobble = 0.93f + 0.07f * cos(a * bumps)
                val p = Offset(c.x + cos(a) * r * wobble, c.y + sin(a) * r * wobble)
                if (i == 0) path.moveTo(p.x, p.y) else path.lineTo(p.x, p.y)
            }
            path.close()
            drawPath(path, fill)
            drawCircle(Color.White.copy(alpha = 0.45f), radius = r * 0.68f, center = c, style = Stroke(width = r * 0.06f))
        }
        T(text, size = (size.value * 0.3f).sp, weight = FontWeight.SemiBold, color = if (dim) HeyColors.Slate else if (onDark) HeyColors.Ink else Color.White)
    }
}

// ---- top bars ---------------------------------------------------------------------------------
//
// Every top bar is Ink (under the status bar too) with the CipherField drifting behind white text and icons.
// Icons placed in [TabTopBar]/[ScreenTopBar] actions must be white (`HeyColors.Surface`) or `HeyColors.OnDarkMuted`;
// badges stay Cobalt. Screens with one of these bars call `StatusBarIcons(darkIcons = false, …)`.

/**
 * The top bar of a TAB (Chats, Groups, People, Calls): big white title on the left, up to 3 icon actions on the right,
 * on Ink with the cipher strip behind. At least 64 dp tall — taller when a large font needs it, never clipped — always under the status bar, no divider.
 */
@Composable
fun TabTopBar(title: String, actions: @Composable RowScope.() -> Unit = {}) {
    Box(Modifier.fillMaxWidth().background(HeyColors.Ink)) {
        Row(
            Modifier.fillMaxWidth().statusBarsPadding().heightIn(min = 64.dp).padding(start = HeySpace.Gutter, end = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically) {
                T(title, Modifier.semantics { heading() }, size = HeyType.Title, weight = FontWeight.Bold, family = Display, color = HeyColors.Surface, maxLines = 1, letterSpacing = (-0.2).sp)
                BarCipher(Modifier.weight(1f))
            }
            actions()
        }
    }
}

/**
 * The top bar of a pushed SCREEN: back arrow, title (+ optional subtitle), actions on the right,
 * on Ink with the cipher strip behind. At least 64 dp (grows with the font size), under the status bar, no divider.
 */
@Composable
fun ScreenTopBar(
    title: String,
    onBack: () -> Unit,
    subtitle: String? = null,
    actions: @Composable RowScope.() -> Unit = {},
) {
    Box(Modifier.fillMaxWidth().background(HeyColors.Ink)) {
        Row(
            Modifier.fillMaxWidth().statusBarsPadding().heightIn(min = 64.dp).padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, "Back", onBack, tint = HeyColors.Surface)
            Row(Modifier.weight(1f).padding(start = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Column {
                    T(title, Modifier.semantics { heading() }, size = 19.sp, weight = FontWeight.SemiBold, color = HeyColors.Surface, maxLines = 1)
                    if (subtitle != null) T(subtitle, size = HeyType.Caption, color = HeyColors.OnDarkMuted, maxLines = 1)
                }
                BarCipher(Modifier.weight(1f))
            }
            actions()
        }
    }
}

/**
 * The cipher texture of a top bar, in the gap between the title and the actions only.
 *
 * Night 2 (group walk 41/42/45): the strip used to fill the whole bar, behind the text and icons, so its digits ran
 * on from the title ("New group0 1") and sat beside the ⋮ ("0 1 ⋮"), reading as part of the title or a stray badge.
 * Place this after the title (whose own width is measured first) with a weight, before the actions: it starts 24 dp
 * clear of the title, stops 8 dp short of the first action, and draws nothing when a long title takes the room.
 */
@Composable
fun BarCipher(modifier: Modifier = Modifier) {
    Box(modifier.padding(start = 24.dp, end = 8.dp).height(48.dp)) {
        CipherField(Modifier.matchParentSize(), preset = CipherPreset.Strip, density = 0.5f)
    }
}

// ---- lists ----------------------------------------------------------------------------------------

/**
 * The one list row used for chats, people, members, calls, devices.
 * 72 dp min height, 16 dp gutters, leading 50 dp avatar, title + subtitle, optional trailing (time, badge, button).
 * Long-press opens [onLongClick] (context actions) – never put destructive buttons directly in a row.
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun ListRow(
    title: @Composable () -> Unit,
    onClick: (() -> Unit)?,
    modifier: Modifier = Modifier,
    leading: (@Composable () -> Unit)? = null,
    subtitle: (@Composable () -> Unit)? = null,
    trailing: (@Composable ColumnScope.() -> Unit)? = null,
    onLongClick: (() -> Unit)? = null,
    selected: Boolean = false,
) {
    Row(
        modifier
            .fillMaxWidth()
            .background(if (selected) HeyColors.CobaltSoft else Color.Transparent)
            .then(
                // Role.Button only when a tap does something: a long-press-only row was announced as a button whose
                // tap did nothing (ACCESSIBILITY.md A12).
                // Night 2: a long-press-only row still carried an empty onClick, so TalkBack offered "double tap to
                // activate" on it and nothing happened. Such a row now exposes the long press alone.
                if (onClick != null) Modifier.combinedClickable(
                    role = Role.Button, onClick = onClick,
                    onLongClickLabel = if (onLongClick != null) "More actions" else null, onLongClick = onLongClick,
                )
                else if (onLongClick != null) Modifier.longPressOnly("More actions", onLongClick)
                else Modifier
            )
            .heightIn(min = HeySpace.RowHeight)
            .padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        if (leading != null) leading()
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            title()
            if (subtitle != null) subtitle()
        }
        if (trailing != null) Column(horizontalAlignment = Alignment.End, verticalArrangement = Arrangement.spacedBy(6.dp), content = trailing)
    }
}

/** Title text for a [ListRow]: 16 sp semibold, one line, with the verified seal if [verified]. */
@Composable
fun RowTitle(text: String, verified: Boolean = false, color: Color = HeyColors.Ink) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        T(text, Modifier.weight(1f, fill = false), size = HeyType.Body, weight = FontWeight.SemiBold, color = color, maxLines = 1)
        if (verified) SealBadge(15.dp, Modifier.padding(start = 5.dp))
    }
}

/** Subtitle text for a [ListRow]: 14 sp slate, one line. */
@Composable
fun RowSubtitle(text: String, color: Color = HeyColors.Slate, weight: FontWeight = FontWeight.Normal) {
    T(text, size = HeyType.Secondary, color = color, weight = weight, maxLines = 1)
}

/** Small round unread counter (cobalt). A screen reader hears "3 unread", not a bare "3". */
@Composable
fun UnreadBadge(count: Int) {
    if (count <= 0) return
    Box(
        Modifier
            .heightIn(min = 20.dp)
            .widthIn(min = 20.dp)
            .clip(CircleShape)
            .background(HeyColors.Cobalt)
            .padding(horizontal = 6.dp)
            .semantics { contentDescription = if (count == 1) "1 unread message" else "$count unread messages" },
        contentAlignment = Alignment.Center,
    ) { T(if (count > 99) "99+" else "$count", size = 12.sp, weight = FontWeight.SemiBold, color = Color.White) }
}

/** Section header inside a list or settings page: 13 sp semibold cobalt, sentence case. */
@Composable
fun SectionHeader(text: String, modifier: Modifier = Modifier) {
    T(text, modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 20.dp, bottom = 6.dp).semantics { heading() }, size = 13.sp, weight = FontWeight.SemiBold, color = HeyColors.Cobalt)
}

/**
 * A settings-style row: 24 dp icon, title, optional one-line subtitle, optional trailing (switch, value).
 * Destructive rows pass [danger] = true (red text and icon).
 */
@Composable
fun SettingsRow(
    icon: ImageVector?,
    title: String,
    onClick: (() -> Unit)?,
    subtitle: String? = null,
    danger: Boolean = false,
    trailing: (@Composable () -> Unit)? = null,
) {
    Row(
        Modifier
            .fillMaxWidth()
            .then(if (onClick != null) Modifier.combinedClickableCompat(onClick) else Modifier)
            .heightIn(min = if (subtitle == null) 56.dp else 68.dp)
            .padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(20.dp),
    ) {
        if (icon != null) Icon(icon, contentDescription = null, tint = if (danger) HeyColors.Danger else HeyColors.Slate, modifier = Modifier.size(HeySpace.Icon))
        Column(Modifier.weight(1f)) {
            T(title, size = HeyType.Body, color = if (danger) HeyColors.Danger else HeyColors.Ink)
            // Night 2: no line cap. At 320 dp, two lines cut "Let people see when you've read their messa…" and
            // left the Room-check row — five lines of what the check does — at its first nine words.
            if (subtitle != null) T(subtitle, size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 19.sp)
        }
        if (trailing != null) trailing()
    }
}

@OptIn(ExperimentalFoundationApi::class)
private fun Modifier.combinedClickableCompat(onClick: () -> Unit): Modifier = this.combinedClickable(role = Role.Button, onClick = onClick)

/**
 * A settings row with a switch on the right. The whole row toggles.
 *
 * Night 2: the row was a plain button wrapped round a second, separately focusable Switch. TalkBack met each privacy
 * setting twice — "Read receipts, Let people see…, button" with no state, then a bare "On, switch" with no name —
 * and a switch user had two stops per row. Now the row IS the switch (toggleable, Role.Switch): one stop that says
 * the name, the explanation and On/Off. The drawn Switch has no handler of its own, so it is not a second target.
 */
@Composable
fun SwitchRow(icon: ImageVector?, title: String, subtitle: String?, checked: Boolean, enabled: Boolean = true, onChange: (Boolean) -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .toggleable(value = checked, enabled = enabled, role = Role.Switch, onValueChange = onChange)
            .heightIn(min = if (subtitle == null) 56.dp else 68.dp)
            .padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(20.dp),
    ) {
        if (icon != null) Icon(icon, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(HeySpace.Icon))
        Column(Modifier.weight(1f)) {
            T(title, size = HeyType.Body, color = HeyColors.Ink)
            if (subtitle != null) T(subtitle, size = HeyType.Secondary, color = HeyColors.Slate, lineHeight = 19.sp)
        }
        androidx.compose.material3.Switch(
            checked = checked, onCheckedChange = null, enabled = enabled,
            colors = androidx.compose.material3.SwitchDefaults.colors(
                checkedTrackColor = HeyColors.Cobalt, checkedThumbColor = Color.White,
                // Off must be as readable as on (ACCESSIBILITY.md A2). It was a white thumb on a #E6E8EE track inside
                // a #CDD2DC outline — 1.23:1 and 1.52:1, so on a privacy screen nobody with low vision could tell
                // whether a protection was on. Slate outline + thumb: 5.95:1 and 4.86:1. The state is also carried by
                // the thumb's position, so it is not colour alone.
                uncheckedTrackColor = HeyColors.Line, uncheckedThumbColor = HeyColors.Slate, uncheckedBorderColor = HeyColors.Slate,
            ),
        )
    }
}

/** Thin divider inset to line up with text after a leading avatar/icon. */
@Composable
fun InsetDivider(start: Dp = 80.dp) {
    Divider(Modifier.fillMaxWidth().padding(start = start))
}

// ---- search -------------------------------------------------------------------------------------

/** Rounded search field (48 dp). Placeholder says what can be searched. */
@Composable
fun SearchField(value: String, onChange: (String) -> Unit, placeholder: String, modifier: Modifier = Modifier, autoFocus: Boolean = false) {
    val focus = androidx.compose.runtime.remember { androidx.compose.ui.focus.FocusRequester() }
    androidx.compose.runtime.LaunchedEffect(autoFocus) { if (autoFocus) runCatching { focus.requestFocus() } }
    Row(
        // A minimum, not an exact height: 48 dp is the touch minimum, and the field grows with the font size instead
        // of clipping what was typed (ACCESSIBILITY.md A4; iOS made the same change in Controls.swift).
        modifier.fillMaxWidth().heightIn(min = 48.dp).clip(RoundedCornerShape(24.dp)).background(HeyColors.Ground).padding(start = 14.dp, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Icon(Icons.Outlined.Search, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(20.dp))
        Box(Modifier.weight(1f)) {
            if (value.isEmpty()) T(placeholder, size = HeyType.Body, color = HeyColors.Slate, maxLines = 1) // Slate on Ground: 5.41:1 (SlateLight was 4.34:1, A6)
            BasicTextField(
                value = value, onValueChange = onChange, singleLine = true,
                textStyle = androidx.compose.ui.text.TextStyle(fontFamily = Body, fontSize = HeyType.Body, color = HeyColors.Ink),
                keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                modifier = Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = placeholder },
            )
        }
        if (value.isNotEmpty()) IconBtn(Icons.Outlined.Close, "Clear search", { onChange("") }, size = 40.dp)
    }
}

// ---- empty states / FAB -----------------------------------------------------------------------------

/** Empty screen: icon, one-line title, one short sentence, optional single action. Centered, calm. */
@Composable
fun EmptyState(icon: ImageVector, title: String, body: String, actionLabel: String? = null, onAction: (() -> Unit)? = null, modifier: Modifier = Modifier) {
    Column(modifier.fillMaxWidth().padding(horizontal = 40.dp, vertical = 48.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(Modifier.size(64.dp).clip(CircleShape).background(HeyColors.Ground), contentAlignment = Alignment.Center) {
            Icon(icon, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(28.dp))
        }
        Spacer(Modifier.height(8.dp))
        T(title, size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink, align = androidx.compose.ui.text.style.TextAlign.Center)
        T(body, size = HeyType.Secondary, color = HeyColors.Slate, align = androidx.compose.ui.text.style.TextAlign.Center, lineHeight = 20.sp)
        if (actionLabel != null && onAction != null) {
            Spacer(Modifier.height(8.dp))
            HeyButton(actionLabel, onClick = onAction, small = true)
        }
    }
}

/** Floating action button: 56 dp ink square-ish, bottom-right, one per tab. */
@Composable
fun Fab(icon: ImageVector, label: String, onClick: () -> Unit, modifier: Modifier = Modifier) {
    androidx.compose.material3.FloatingActionButton(
        onClick = onClick,
        containerColor = HeyColors.Ink,
        contentColor = Color.White,
        shape = RoundedCornerShape(18.dp),
        modifier = modifier.navigationBarsPadding().padding(16.dp).semantics { contentDescription = label },
    ) { Icon(icon, contentDescription = null) }
}

// ---- dialogs / sheets ------------------------------------------------------------------------------

/**
 * Confirmation dialog for anything that can't be undone (block, disconnect, leave, delete, sign out).
 * [confirmLabel] repeats the action verb ("Block", "Leave"). [danger] makes it red.
 */
@Composable
fun ConfirmDialog(
    title: String,
    body: String,
    confirmLabel: String,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
    danger: Boolean = true,
    /** The quiet way out. "Cancel" suits a destructive confirm; a question ("Allow notifications?") wants "Not now". */
    dismissLabel: String = "Cancel",
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(20.dp),
        title = { Text(title, fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = HeyColors.Ink) },
        text = { Text(body, fontFamily = Body, fontSize = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp) },
        confirmButton = {
            TextButton(onClick = { onDismiss(); onConfirm() }) {
                Text(confirmLabel, fontFamily = Body, fontWeight = FontWeight.SemiBold, color = if (danger) HeyColors.Danger else HeyColors.Cobalt)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(dismissLabel, fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Slate) } },
    )
}

/** Bottom sheet with a drag handle. Use for "new chat", attachments, message actions. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HeySheet(onDismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(topStart = 24.dp, topEnd = 24.dp),
    ) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(bottom = 12.dp), content = content)
    }
}

/** A big round action in a sheet grid (attachments): 56 dp tinted circle + label. */
@Composable
fun SheetAction(icon: ImageVector, label: String, tint: Color, onClick: () -> Unit, modifier: Modifier = Modifier) {
    Column(
        modifier.clip(RoundedCornerShape(14.dp)).combinedClickableCompat(onClick).padding(vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Box(Modifier.size(56.dp).clip(CircleShape).background(tint.copy(alpha = 0.12f)), contentAlignment = Alignment.Center) {
            Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(26.dp))
        }
        T(label, size = 13.sp, color = HeyColors.Ink, maxLines = 1)
    }
}

/** Padding for a list that sits above the bottom navigation bar / FAB, so the last row is never hidden. */
val ListBottomPadding = PaddingValues(bottom = 96.dp)
