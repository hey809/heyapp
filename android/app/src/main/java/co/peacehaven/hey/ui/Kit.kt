package co.peacehaven.hey.ui

import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.Easing
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.border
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
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.TextSelectionColors
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.CloudOff
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.TextFieldColors
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeyRadius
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
fun SealBadge(
    size: Dp = 16.dp,
    modifier: Modifier = Modifier,
    color: Color = HeyColors.Brass,
    /**
     * Night 3 (AU5): false when text next to the seal already says it ("Verified", "Face and ID verified") — TalkBack
     * then hears it once, not "Verified, Verified". The seal is then pure decoration and is skipped.
     */
    describe: Boolean = true,
) {
    Canvas(modifier.size(size).then(if (describe) Modifier.semantics { contentDescription = "Verified" } else Modifier.clearAndSetSemantics { })) {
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
    /**
     * Night 3: a hairline under the row, starting where the text starts (as the iPhone lists draw it). It is part of
     * the row, so it scrolls, animates and disappears with it. Off by default.
     */
    divider: Boolean = false,
) {
    Row(
        modifier
            .fillMaxWidth()
            .background(if (selected) HeyColors.CobaltSoft else Color.Transparent)
            .then(if (divider) Modifier.drawBehind {
                val y = size.height - 0.5.dp.toPx()
                val start = (if (leading != null) HeySpace.RowTextInset else HeySpace.Gutter).toPx()
                val x0 = if (layoutDirection == LayoutDirection.Ltr) start else 0f
                val x1 = if (layoutDirection == LayoutDirection.Ltr) size.width else size.width - start
                drawLine(HeyColors.Line, Offset(x0, y), Offset(x1, y), strokeWidth = 1.dp.toPx())
            } else Modifier)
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
    // Night 3: 24 dp above, 8 below (was 20/6) — on the 8 dp rhythm, and the gap above is now clearly bigger than the
    // one below, so a header reads as belonging to the rows under it, not the ones above.
    T(text, modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = HeySpace.Xl, bottom = HeySpace.Sm).semantics { heading() }, size = HeyType.Small, weight = FontWeight.SemiBold, color = HeyColors.Cobalt)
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
            .heightIn(min = if (subtitle == null) HeySpace.RowOneLine else HeySpace.RowTwoLine)
            .padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        // Night 3: 16 dp from icon to text (Material's list spacing; was 20). At 320 dp the subtitles of the privacy
        // switches wrapped to three and four lines ("Let people see when / you've read their / messages"); the 4 dp
        // goes back to the text.
        horizontalArrangement = Arrangement.spacedBy(HeySpace.Lg),
    ) {
        if (icon != null) Icon(icon, contentDescription = null, tint = if (danger) HeyColors.Danger else HeyColors.Slate, modifier = Modifier.size(HeySpace.Icon))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(HeySpace.Xxs)) {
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
    val haptics = rememberHaptics()
    Row(
        Modifier
            .fillMaxWidth()
            // Night 3: a light tick when a switch flips — on a privacy screen the hand knows it took.
            .toggleable(value = checked, enabled = enabled, role = Role.Switch, onValueChange = { haptics.perform(HeyHaptic.Toggle); onChange(it) })
            .heightIn(min = if (subtitle == null) HeySpace.RowOneLine else HeySpace.RowTwoLine)
            .padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(HeySpace.Lg),
    ) {
        if (icon != null) Icon(icon, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(HeySpace.Icon))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(HeySpace.Xxs)) {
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
fun InsetDivider(start: Dp = HeySpace.RowTextInset) {
    Divider(Modifier.fillMaxWidth().padding(start = start))
}

// ---- search -------------------------------------------------------------------------------------

/** Rounded search field (48 dp). Placeholder says what can be searched. */
@Composable
fun SearchField(value: String, onChange: (String) -> Unit, placeholder: String, modifier: Modifier = Modifier, autoFocus: Boolean = false) {
    val focus = androidx.compose.runtime.remember { androidx.compose.ui.focus.FocusRequester() }
    androidx.compose.runtime.LaunchedEffect(autoFocus) { if (autoFocus) runCatching { focus.requestFocus() } }
    // Night 3: the field shows where the focus is. A Ground pill looked the same focused or not — with a keyboard,
    // switch access or just a glance, nothing said "you are typing here" but a thin cursor (WCAG 2.4.7).
    var focused by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(false) }
    val pill = RoundedCornerShape(24.dp)
    Row(
        // A minimum, not an exact height: 48 dp is the touch minimum, and the field grows with the font size instead
        // of clipping what was typed (ACCESSIBILITY.md A4; iOS made the same change in Controls.swift).
        modifier.fillMaxWidth().heightIn(min = 48.dp).clip(pill).background(HeyColors.Ground)
            .then(if (focused) Modifier.border(1.5.dp, HeyColors.Ink, pill) else Modifier)
            .padding(start = 14.dp, end = 4.dp),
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
                modifier = Modifier.fillMaxWidth().focusRequester(focus).onFocusChanged { focused = it.isFocused }.semantics { contentDescription = placeholder },
            )
        }
        if (value.isNotEmpty()) IconBtn(Icons.Outlined.Close, "Clear search", { onChange("") }, size = 40.dp)
    }
}

// ---- text fields ----------------------------------------------------------------------------------------

/**
 * Night 3: the house field style, shared. The tokens are the ones `heyFieldColors()` (screens/SignIn.kt) has used
 * since 8.0 — Ink border when focused, Slate (5.95:1) when not, Cobalt cursor and selection, red for errors — so
 * adopting [HeyTextField] changes nothing a user can see on the sign-up form, and the other forms (Groups, Profile)
 * stop being a second style.
 */
object HeyFieldDefaults {
    /** 16 sp Figtree Ink, 22 sp lines (so a multi-line field does not crowd). */
    val textStyle = TextStyle(fontFamily = Body, fontSize = HeyType.Body, lineHeight = 22.sp, color = HeyColors.Ink)
    val shape = RoundedCornerShape(HeyRadius.Md)

    @Composable
    fun colors(): TextFieldColors = OutlinedTextFieldDefaults.colors(
        focusedTextColor = HeyColors.Ink,
        unfocusedTextColor = HeyColors.Ink,
        disabledTextColor = HeyColors.Slate,
        focusedContainerColor = HeyColors.Surface,
        unfocusedContainerColor = HeyColors.Surface,
        disabledContainerColor = HeyColors.Ground,
        cursorColor = HeyColors.Cobalt,
        errorCursorColor = HeyColors.Danger,
        selectionColors = TextSelectionColors(handleColor = HeyColors.Cobalt, backgroundColor = HeyColors.Cobalt.copy(alpha = 0.22f)),
        focusedBorderColor = HeyColors.Ink,
        // The outline is the only thing that shows where a field IS: it needs 3:1 (WCAG 1.4.11). Slate is 5.95:1.
        unfocusedBorderColor = HeyColors.Slate,
        disabledBorderColor = HeyColors.Line,
        errorBorderColor = HeyColors.Danger,
        focusedLabelColor = HeyColors.Ink,
        unfocusedLabelColor = HeyColors.Slate,
        errorLabelColor = HeyColors.Danger,
        focusedPlaceholderColor = HeyColors.SlateLight,
        unfocusedPlaceholderColor = HeyColors.SlateLight,
        focusedLeadingIconColor = HeyColors.Slate,
        unfocusedLeadingIconColor = HeyColors.Slate,
        focusedSupportingTextColor = HeyColors.Slate,
        unfocusedSupportingTextColor = HeyColors.Slate,
        errorSupportingTextColor = HeyColors.Danger,
        focusedPrefixColor = HeyColors.Slate,
        unfocusedPrefixColor = HeyColors.Slate,
    )
}

/**
 * Night 3: THE text field. Outlined, 14 dp corners, floating [label] (which is also the field's TalkBack name — keep
 * the words a test looks for, e.g. "Full name", in [label]), optional [placeholder] once focused.
 *
 * Under the box, in this order of priority: [error] (red, the field is marked wrong, read out by TalkBack when it
 * appears), else [help] (one quiet line). With [maxLength] > 0 the text is capped there and "n/max" appears once
 * you are within 20 characters of the limit — never cut silently.
 */
@Composable
fun HeyTextField(
    value: String,
    onValueChange: (String) -> Unit,
    label: String,
    modifier: Modifier = Modifier,
    placeholder: String? = null,
    help: String? = null,
    error: String? = null,
    singleLine: Boolean = true,
    maxLines: Int = if (singleLine) 1 else 5,
    maxLength: Int = 0,
    enabled: Boolean = true,
    keyboardOptions: KeyboardOptions = KeyboardOptions.Default,
    keyboardActions: KeyboardActions = KeyboardActions.Default,
    visualTransformation: VisualTransformation = VisualTransformation.None,
    leadingIcon: ImageVector? = null,
    trailingIcon: (@Composable () -> Unit)? = null,
) {
    val counter = if (maxLength > 0 && value.length >= maxLength - 20) "${value.length}/$maxLength" else null
    val under = error ?: help
    OutlinedTextField(
        value = value,
        onValueChange = { onValueChange(if (maxLength > 0) it.take(maxLength) else it) },
        modifier = modifier.fillMaxWidth(),
        enabled = enabled,
        textStyle = HeyFieldDefaults.textStyle,
        label = { Text(label, fontFamily = Body, fontSize = HeyType.Secondary, maxLines = 1) },
        placeholder = if (placeholder != null) ({ Text(placeholder, fontFamily = Body, fontSize = HeyType.Body, maxLines = 1) }) else null,
        leadingIcon = if (leadingIcon != null) ({ Icon(leadingIcon, contentDescription = null, modifier = Modifier.size(HeySpace.IconSmall)) }) else null,
        trailingIcon = trailingIcon,
        supportingText = if (under != null || counter != null) ({
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(HeySpace.Sm)) {
                Text(
                    under ?: "",
                    Modifier.weight(1f).then(if (error != null) Modifier.semantics { liveRegion = LiveRegionMode.Polite } else Modifier),
                    fontFamily = Body, fontSize = HeyType.Caption, lineHeight = 17.sp,
                )
                if (counter != null) Text(counter, fontFamily = Body, fontSize = HeyType.Caption, maxLines = 1)
            }
        }) else null,
        isError = error != null,
        visualTransformation = visualTransformation,
        keyboardOptions = keyboardOptions,
        keyboardActions = keyboardActions,
        singleLine = singleLine,
        maxLines = maxLines,
        shape = HeyFieldDefaults.shape,
        colors = HeyFieldDefaults.colors(),
    )
}

// ---- empty states / FAB -----------------------------------------------------------------------------

/** Night 3: what an [EmptyState] is saying. Empty = nothing here yet (calm); Error = something went wrong (red seal). */
enum class StateKind { Empty, Error }

/**
 * THE empty / error message of the app: icon, one-line title, one short sentence, optional action. Centred, calm.
 * Not fillMaxSize, so it works as a LazyColumn item.
 *
 * Night 3: one component for every "nothing to show" moment — [kind] = [StateKind.Error] tints the icon disc
 * (DangerBg / Danger) and announces itself to TalkBack; [secondaryLabel] adds a quiet second way out under the main
 * action. Copy: title says what is (not) here in ≤ 4 words; body says what to do about it in one sentence. See also
 * [ErrorState] (retry preset) and [LoadingState] / [SkeletonList] for the moment before.
 */
@Composable
fun EmptyState(
    icon: ImageVector,
    title: String,
    body: String,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
    modifier: Modifier = Modifier,
    kind: StateKind = StateKind.Empty,
    secondaryLabel: String? = null,
    onSecondary: (() -> Unit)? = null,
) {
    val error = kind == StateKind.Error
    Column(
        modifier
            .fillMaxWidth()
            .padding(horizontal = 40.dp, vertical = HeySpace.Xxxl)
            .then(if (error) Modifier.semantics { liveRegion = LiveRegionMode.Polite } else Modifier),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(HeySpace.Sm),
    ) {
        Box(
            Modifier.size(64.dp).clip(CircleShape).background(if (error) HeyColors.DangerBg else HeyColors.Ground),
            contentAlignment = Alignment.Center,
        ) {
            Icon(icon, contentDescription = null, tint = if (error) HeyColors.Danger else HeyColors.Slate, modifier = Modifier.size(28.dp))
        }
        Spacer(Modifier.height(HeySpace.Sm))
        T(title, Modifier.widthIn(max = 360.dp).semantics { heading() }, size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink, align = androidx.compose.ui.text.style.TextAlign.Center)
        T(body, Modifier.widthIn(max = 360.dp), size = HeyType.Secondary, color = HeyColors.Slate, align = androidx.compose.ui.text.style.TextAlign.Center, lineHeight = 20.sp)
        if (actionLabel != null && onAction != null) {
            Spacer(Modifier.height(HeySpace.Sm))
            HeyButton(actionLabel, onClick = onAction, small = true)
        }
        if (secondaryLabel != null && onSecondary != null) {
            HeyButton(secondaryLabel, onClick = onSecondary, small = true, variant = Variant.GHOST)
        }
    }
}

/**
 * Night 3: "couldn't load" with a way forward. Friendly, specific copy beats "Error": say what could not happen and
 * that nothing was lost ("Couldn't load your chats" / "Check your connection — your messages are safe on this phone.").
 */
@Composable
fun ErrorState(
    // Night 3: the defaults agreed with iOS (IU1), word for word. Pass your own when you can say what failed.
    title: String = "Couldn't load this",
    body: String = "Check your connection and try again.",
    onRetry: (() -> Unit)?,
    modifier: Modifier = Modifier,
    retryLabel: String = "Try again",
    icon: ImageVector = Icons.Outlined.CloudOff,
) {
    EmptyState(icon, title, body, retryLabel, onRetry, modifier, kind = StateKind.Error)
}

/**
 * Night 3: a calm "working on it" for places with no list shape (a profile, a code, a check with the server).
 * For lists use [SkeletonList] — the page keeps its shape and nothing jumps when the rows arrive.
 * Not fillMaxSize (works inside a LazyColumn item); read once by TalkBack.
 */
@Composable
fun LoadingState(text: String = "Loading…", modifier: Modifier = Modifier) {
    Column(
        modifier
            .fillMaxWidth()
            .padding(horizontal = 40.dp, vertical = HeySpace.Xxxl)
            .semantics(mergeDescendants = true) { liveRegion = LiveRegionMode.Polite },
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.spacedBy(HeySpace.Md),
    ) {
        CircularProgressIndicator(modifier = Modifier.size(28.dp), color = HeyColors.Cobalt, strokeWidth = 2.5.dp, trackColor = HeyColors.Line)
        T(text, size = HeyType.Secondary, color = HeyColors.Slate, align = androidx.compose.ui.text.style.TextAlign.Center)
    }
}

// ---- skeletons ---------------------------------------------------------------------------------------

/**
 * Night 3: the shared pulse of every skeleton on screen (one transition, however many blocks). Pass it to
 * [SkeletonBlock] / [SkeletonRow] when you draw several; [SkeletonList] does it for you. With "Remove animations"
 * on, the blocks are drawn still.
 */
@Composable
fun rememberSkeletonPulse(): State<Float> {
    val fixed = remember { mutableFloatStateOf(0.8f) }
    if (rememberAnimationsRemoved()) return fixed // no transition at all: nothing ticks
    val transition = rememberInfiniteTransition(label = "skeleton")
    return transition.animateFloat(
        initialValue = 0.55f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(tween(850, easing = HeyMotion.Standard), RepeatMode.Reverse),
        label = "pulse",
    )
}

/** Night 3: one grey placeholder shape (Line on white), pulsing. Hidden from TalkBack — the list says "Loading". */
@Composable
fun SkeletonBlock(modifier: Modifier = Modifier, shape: Shape = RoundedCornerShape(HeyRadius.Xs), pulse: State<Float>? = null, color: Color = HeyColors.Line) {
    val p = pulse ?: rememberSkeletonPulse()
    Box(modifier.graphicsLayer { alpha = p.value }.clip(shape).background(color))
}

private val SkeletonTitleWidths = floatArrayOf(0.46f, 0.6f, 0.38f, 0.52f, 0.42f, 0.56f)
private val SkeletonLineWidths = floatArrayOf(0.8f, 0.66f, 0.74f, 0.88f, 0.6f, 0.7f)

/** Night 3: the placeholder of one [ListRow] — same height, gutters and avatar, so nothing jumps when data lands. */
@Composable
fun SkeletonRow(avatar: Boolean = true, lines: Int = 2, index: Int = 0, pulse: State<Float>? = null) {
    val p = pulse ?: rememberSkeletonPulse()
    Row(
        Modifier.fillMaxWidth().heightIn(min = HeySpace.RowHeight).padding(horizontal = HeySpace.Gutter, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        if (avatar) SkeletonBlock(Modifier.size(HeySpace.ListAvatar), CircleShape, p)
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            SkeletonBlock(Modifier.fillMaxWidth(SkeletonTitleWidths[index % SkeletonTitleWidths.size]).height(14.dp), pulse = p)
            if (lines > 1) SkeletonBlock(Modifier.fillMaxWidth(SkeletonLineWidths[index % SkeletonLineWidths.size]).height(12.dp), pulse = p)
        }
    }
}

/**
 * Night 3: [count] skeleton rows in a plain Column — put it in a LazyColumn `item { }` while the first page loads
 * instead of a blank screen or a lone "Loading…". TalkBack hears [label] once.
 */
@Composable
fun SkeletonList(count: Int = 6, avatar: Boolean = true, lines: Int = 2, label: String = "Loading…", modifier: Modifier = Modifier) {
    val pulse = rememberSkeletonPulse()
    Column(modifier.fillMaxWidth().clearAndSetSemantics { contentDescription = label; liveRegion = LiveRegionMode.Polite }) {
        repeat(count) { i -> SkeletonRow(avatar, lines, i, pulse) }
    }
}

// ---- banners / chips ---------------------------------------------------------------------------------

/** Night 3: the tone of an [InlineBanner]. Colours are the existing *Bg / foreground pairs. */
enum class BannerKind { Info, Success, Warning, Error }

/**
 * Night 3: a one-line notice inside a page ("You're offline — messages will send when you're back", "Not verified
 * yet"). Rounded Md, tinted background, icon in the tone colour, text in Ink for reading, optional text action.
 * Use instead of a toast when the condition lasts; use [ErrorState] when it replaces the page.
 */
@Composable
fun InlineBanner(
    text: String,
    modifier: Modifier = Modifier,
    kind: BannerKind = BannerKind.Info,
    icon: ImageVector? = null,
    actionLabel: String? = null,
    onAction: (() -> Unit)? = null,
) {
    val (bg, fg) = when (kind) {
        BannerKind.Info -> HeyColors.CobaltSoft to HeyColors.Cobalt
        BannerKind.Success -> HeyColors.SuccessBg to HeyColors.Success
        BannerKind.Warning -> HeyColors.WarnBg to HeyColors.Warn
        BannerKind.Error -> HeyColors.DangerBg to HeyColors.Danger
    }
    Row(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(HeyRadius.Md))
            .background(bg)
            .semantics(mergeDescendants = true) { if (kind == BannerKind.Error || kind == BannerKind.Warning) liveRegion = LiveRegionMode.Polite }
            .padding(start = HeySpace.Lg, end = if (actionLabel != null) HeySpace.Xs else HeySpace.Lg, top = HeySpace.Md, bottom = HeySpace.Md),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(HeySpace.Md),
    ) {
        if (icon != null) Icon(icon, contentDescription = null, tint = fg, modifier = Modifier.size(HeySpace.IconSmall))
        T(text, Modifier.weight(1f), size = HeyType.Secondary, color = HeyColors.Ink, lineHeight = 20.sp)
        if (actionLabel != null && onAction != null) {
            TextButton(onClick = onAction) { Text(actionLabel, fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = HeyType.Label, color = fg) }
        }
    }
}

/**
 * Night 3: a filter / choice pill ("All", "Unread"): 36 dp drawn, 48 dp to touch. Selected = Ink with white text,
 * otherwise Ground with Ink text — the same look the Chats filters have, now one component. TalkBack: "All, tab,
 * selected". A tick on change. [count] > 0 adds a small number after the label.
 */
@Composable
fun ChoiceChip(label: String, selected: Boolean, onClick: () -> Unit, modifier: Modifier = Modifier, count: Int = 0) {
    val haptics = rememberHaptics()
    Box(modifier.minimumInteractiveComponentSize(), contentAlignment = Alignment.Center) {
        Row(
            Modifier
                .heightIn(min = 36.dp)
                .clip(RoundedCornerShape(18.dp))
                .background(if (selected) HeyColors.Ink else HeyColors.Ground)
                .selectable(selected = selected, role = Role.Tab, onClick = { if (!selected) haptics.perform(HeyHaptic.Toggle); onClick() })
                .padding(horizontal = HeySpace.Lg),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            T(label, size = HeyType.Label, weight = FontWeight.SemiBold, color = if (selected) HeyColors.Surface else HeyColors.Ink, maxLines = 1)
            if (count > 0) T(if (count > 99) "99+" else "$count", size = HeyType.Caption, weight = FontWeight.SemiBold, color = if (selected) HeyColors.OnDarkMuted else HeyColors.Slate, maxLines = 1)
        }
    }
}

// ---- motion ------------------------------------------------------------------------------------------

/**
 * Night 3: one set of durations and curves for the whole app. Short = small things (press, chip, toast out),
 * Medium = things that move in (toast in, an item appearing), Nav = screens and tabs. [Water] settles softly; use it
 * for anything that slides. Big things never animate longer than [Nav]. Anything that loops or slides checks
 * [rememberAnimationsRemoved] first.
 */
object HeyMotion {
    const val Short = 120
    const val Medium = 200
    const val Nav = 280
    val Standard: Easing = FastOutSlowInEasing
    val Water: Easing = CubicBezierEasing(0.22f, 1f, 0.36f, 1f)
}

/**
 * Floating action button: 56 dp ink square-ish, bottom-right, one per tab.
 *
 * Night 3: [text] makes it an extended FAB (icon + words) — clearer for a first-time user than a bare pencil.
 * Pass the same words as [label] (CI and TalkBack find it by [label] either way). [expanded] = false folds it back to
 * the icon, e.g. while the list is scrolled down (`expanded = listState.firstVisibleItemIndex == 0`).
 */
@Composable
fun Fab(icon: ImageVector, label: String, onClick: () -> Unit, modifier: Modifier = Modifier, text: String? = null, expanded: Boolean = true) {
    val placed = modifier.navigationBarsPadding().padding(HeySpace.Lg).semantics { contentDescription = label }
    if (text == null) {
        androidx.compose.material3.FloatingActionButton(
            onClick = onClick,
            containerColor = HeyColors.Ink,
            contentColor = Color.White,
            shape = RoundedCornerShape(18.dp),
            modifier = placed,
        ) { Icon(icon, contentDescription = null) }
    } else {
        androidx.compose.material3.ExtendedFloatingActionButton(
            text = { Text(text, fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = HeyType.Label, maxLines = 1) },
            icon = { Icon(icon, contentDescription = null) },
            onClick = onClick,
            modifier = placed,
            expanded = expanded,
            shape = RoundedCornerShape(18.dp),
            containerColor = HeyColors.Ink,
            contentColor = Color.White,
        )
    }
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
    val haptics = rememberHaptics()
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(HeyRadius.Lg),
        title = { Text(title, Modifier.semantics { heading() }, fontFamily = Body, fontWeight = FontWeight.SemiBold, fontSize = 18.sp, color = HeyColors.Ink, lineHeight = 24.sp) },
        text = { Text(body, fontFamily = Body, fontSize = 15.sp, color = HeyColors.Slate, lineHeight = 21.sp) },
        confirmButton = {
            // Night 3 (SEC3): on Android 8–11 another app can draw a see-through overlay over this dialog and trick a
            // tap onto "Delete" / "Block" / "Sign out" (tapjacking; 12+ blocks such overlays itself). A destructive
            // confirm drops touches that arrive through another window. LocalView here is the dialog's own window.
            if (danger) {
                val dialogView = LocalView.current
                DisposableEffect(dialogView) {
                    val before = dialogView.filterTouchesWhenObscured
                    dialogView.filterTouchesWhenObscured = true
                    onDispose { dialogView.filterTouchesWhenObscured = before }
                }
            }
            // Night 3: a destructive confirm (block, delete, sign out) gets the heavier "reject" tick, anything else the
            // light "confirm" one — the hand feels which kind of thing it just did.
            TextButton(onClick = { haptics.perform(if (danger) HeyHaptic.Reject else HeyHaptic.Confirm); onDismiss(); onConfirm() }) {
                Text(confirmLabel, fontFamily = Body, fontWeight = FontWeight.SemiBold, color = if (danger) HeyColors.Danger else HeyColors.Cobalt)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(dismissLabel, fontFamily = Body, fontWeight = FontWeight.SemiBold, color = HeyColors.Slate) } },
    )
}

/**
 * Bottom sheet with a drag handle. Use for "new chat", attachments, message actions.
 *
 * Night 3: [title] gives the sheet one consistent heading (17 sp SemiBold, a TalkBack heading, gutters aligned with
 * the rows below) instead of each sheet styling its own — or having none, so a sheet of rows opened with no word
 * about what it is for.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HeySheet(onDismiss: () -> Unit, title: String? = null, content: @Composable ColumnScope.() -> Unit) {
    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = HeyColors.Surface,
        shape = RoundedCornerShape(topStart = HeyRadius.Xl, topEnd = HeyRadius.Xl),
    ) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(bottom = HeySpace.Md)) {
            if (title != null) {
                T(
                    title,
                    Modifier.padding(start = HeySpace.Gutter, end = HeySpace.Gutter, bottom = HeySpace.Sm).semantics { heading() },
                    size = HeyType.Headline, weight = FontWeight.SemiBold, color = HeyColors.Ink,
                )
            }
            content()
        }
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
