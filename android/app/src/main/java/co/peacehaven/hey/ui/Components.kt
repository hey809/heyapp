package co.peacehaven.hey.ui

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.ExitTransition
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Verified
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.minimumInteractiveComponentSize
import androidx.compose.material3.ripple
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.foundation.Canvas
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.initialsOf
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.Display
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeyElevation
import co.peacehaven.hey.ui.theme.HeyRadius
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

// ---- text --------------------------------------------------------------------

@Composable
fun T(
    text: String,
    modifier: Modifier = Modifier,
    size: TextUnit = 15.sp,
    weight: FontWeight = FontWeight.Normal,
    color: Color = HeyColors.Text,
    family: FontFamily = Body,
    align: TextAlign? = null,
    maxLines: Int = Int.MAX_VALUE,
    lineHeight: TextUnit = TextUnit.Unspecified,
    letterSpacing: TextUnit = TextUnit.Unspecified,
) {
    Text(
        text = text,
        modifier = modifier,
        fontSize = size,
        fontWeight = weight,
        color = color,
        fontFamily = family,
        textAlign = align,
        maxLines = maxLines,
        overflow = TextOverflow.Ellipsis,
        lineHeight = if (lineHeight == TextUnit.Unspecified) smallTextLineHeight(size) else lineHeight,
        letterSpacing = letterSpacing,
    )
}

/**
 * Night 2 (emulator screenshot 27-chat-sent.png): a [T] with no lineHeight inherited Material 3's bodyLarge line
 * height, a fixed 24 sp, whatever its font size. A 12 sp caption that wrapped ("Notes, links and files only your
 * devices can read") was double-spaced, and every small single line (bubble times, row subtitles) stood in a box
 * twice its size, so Android bubbles and rows were visibly taller than the iPhone's. Text under 16 sp now gets
 * 1.4× its size — the ratio the hand-set ones already use (12/17, 13/18, 14/19–20, 15/21). 16 sp and larger keep
 * what they had, so titles and headings do not move.
 */
internal fun smallTextLineHeight(size: TextUnit): TextUnit =
    if (size.isSp && size.value > 0f && size.value < 16f) (size.value * 1.4f).sp else TextUnit.Unspecified

@Composable
fun H(text: String, modifier: Modifier = Modifier, size: TextUnit = 26.sp, color: Color = HeyColors.Navy900, align: TextAlign? = null) {
    T(text, modifier, size = size, weight = FontWeight.Bold, color = color, family = Display, align = align, letterSpacing = (-0.3).sp)
}

@Composable
fun Eyebrow(text: String, modifier: Modifier = Modifier) {
    T(text.uppercase(), modifier, size = 12.sp, weight = FontWeight.SemiBold, color = HeyColors.Muted, letterSpacing = 1.sp)
}

// ---- avatar / logo / seal ------------------------------------------------------

@Composable
fun Avatar(initials: String, tone: Color, size: Dp = 44.dp, online: Boolean = false, square: Boolean = false, ring: Color = HeyColors.White) {
    Box(Modifier.size(size)) {
        Box(
            Modifier
                .size(size)
                .clip(if (square) RoundedCornerShape(12.dp) else CircleShape)
                .background(tone),
            contentAlignment = Alignment.Center,
        ) {
            // Night 2: the initials are drawn to the circle, not to the reading size. In sp they grew with the font
            // setting until two letters were wider than the circle and were cut by it (at 2× a 50 dp avatar's
            // "AR" needed ~45 dp of a 50 dp circle; a 38 dp bar avatar lost them). The name is always written next
            // to the avatar, so it is also hidden from TalkBack: rows were read as "A R, Asha Rao".
            val initialsSize = with(LocalDensity.current) { (size * 0.36f).toSp() }
            T(initials, Modifier.clearAndSetSemantics { }, size = initialsSize, weight = FontWeight.SemiBold, color = HeyColors.InkSoft)
        }
        if (online) OnlineDot(size, ring, Modifier.align(Alignment.BottomEnd))
    }
}

/**
 * Green online dot with a white ring, positioned at the bottom-end of the avatar — never clipped by it.
 *
 * It is named "online" for screen readers (ACCESSIBILITY.md shared item 3): before, being online was a green dot and
 * nothing else, so TalkBack never said it. Rows are clickable and merge their children, so the row is read as
 * "…, online". Lists whose subtitle is free also write the word (People, group members) — see DESIGN.md.
 */
@Composable
fun OnlineDot(avatarSize: Dp, ring: Color = HeyColors.White, modifier: Modifier = Modifier) {
    val outer = maxOf(13f, avatarSize.value * 0.28f).dp
    val border = 3.dp
    Box(
        modifier.size(outer).clip(CircleShape).background(ring).semantics { contentDescription = "online" },
        contentAlignment = Alignment.Center,
    ) {
        Box(Modifier.size(outer - border).clip(CircleShape).background(HeyColors.Online))
    }
}

@Composable
fun Logo(size: Dp = 56.dp, light: Boolean = false) {
    // 8.1: read as just "Hey". The seal inside it was announced as "Verified" — on the welcome screen, before anyone
    // has verified anything, which is the wrong thing for this app to say even by accident. And the wordmark is a
    // logo, not text: Dp.toSp() cancels the font scale, so large text cannot push it out of its square.
    val wordmark = with(LocalDensity.current) { (size * 0.38f).toSp() }
    Box(
        Modifier
            .size(size)
            .clip(RoundedCornerShape(size * 0.3f))
            .background(if (light) HeyColors.White else HeyColors.Ink)
            .clearAndSetSemantics { contentDescription = "Hey" },
        contentAlignment = Alignment.Center,
    ) {
        T("hey", size = wordmark, weight = FontWeight.Bold, family = Display, color = if (light) HeyColors.Ink else HeyColors.White)
        Box(Modifier.align(Alignment.TopEnd).padding(size * 0.14f)) { SealBadge(size * 0.2f) }
    }
}

/** The "1×" view-once seal. */
@Composable
fun Seal(size: Dp = 52.dp, dim: Boolean = false) {
    Box(
        Modifier
            .size(size)
            .clip(CircleShape)
            .background(if (dim) HeyColors.LineStrong else Color(0x4D1F5EFF))
            .padding(if (dim) 0.dp else 4.dp)
            .clip(CircleShape)
            .background(if (dim) HeyColors.LineStrong else HeyColors.Blue600),
        contentAlignment = Alignment.Center,
    ) {
        val c = if (dim) HeyColors.Muted else Color(0xD9FFFFFF)
        Canvas(Modifier.size(size * 0.62f)) {
            drawCircle(color = c, style = Stroke(width = 1.5.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(6f, 5f))))
        }
        T("1×", size = (size.value * 0.24f).sp, family = Mono, weight = FontWeight.Medium, color = if (dim) HeyColors.Muted else HeyColors.White)
    }
}

// ---- buttons ---------------------------------------------------------------------

enum class Variant { PRIMARY, NAVY, OUTLINE, GHOST, DANGER, WHITE, GHOST_LIGHT }

@Composable
fun HeyButton(
    label: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    variant: Variant = Variant.PRIMARY,
    small: Boolean = false,
    icon: ImageVector? = null,
    enabled: Boolean = true,
    borderColor: Color? = null,
    /**
     * Night 3: the action is under way (signing in, sending a code, saving). A small spinner replaces the icon, the
     * label stays (so CI and TalkBack still find "Continue"), taps are ignored and TalkBack hears "busy". Use instead
     * of disabling the button or swapping its label for "Please wait…".
     */
    loading: Boolean = false,
    /** Night 3: a tick when tapped — only for the moment that matters on a screen (see [HeyHaptic]). */
    haptic: HeyHaptic? = null,
) {
    val (bg, fg, outline) = when (variant) {
        Variant.PRIMARY -> Triple(HeyColors.Ink, HeyColors.White, HeyColors.Ink)
        Variant.NAVY -> Triple(HeyColors.Navy900, HeyColors.White, HeyColors.Navy900)
        Variant.OUTLINE -> Triple(HeyColors.White, HeyColors.Text, HeyColors.LineStrong)
        Variant.GHOST -> Triple(Color.Transparent, HeyColors.Cobalt, Color.Transparent)
        Variant.DANGER -> Triple(HeyColors.White, HeyColors.Danger, HeyColors.Line)
        Variant.WHITE -> Triple(HeyColors.White, HeyColors.Navy900, HeyColors.White)
        Variant.GHOST_LIGHT -> Triple(Color.Transparent, HeyColors.White, Color(0x4DFFFFFF))
    }
    // 8.0: small buttons are the main action in a list row ("Connect", "Accept", "Unblock", "Confirm"). They were
    // 36 dp, then 44 dp (the iOS minimum); Android's minimum is 48 dp (ACCESSIBILITY.md A5). List rows are 72 dp, so
    // nothing moves.
    val h = if (small) 48.dp else 50.dp
    val shape = RoundedCornerShape(if (small) HeyRadius.Sm else HeyRadius.Md)
    val haptics = rememberHaptics()
    // Night 3: press feedback you can see under a thumb. The ripple alone is faint on Ink (white at low alpha on
    // near-black) — the button now also settles 3 % while held. Instant, not animated, with "Remove animations".
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(if (pressed && enabled && !loading) 0.97f else 1f, tween(HeyMotion.Short), label = "press")
    Row(
        modifier
            .graphicsLayer { scaleX = scale; scaleY = scale }
            // Night 2: a minimum, not an exact height — at the largest font setting a fixed 48/50 dp cut the label
            // through the middle on every primary button (Continue, Unlock, Accept…). Top bars and fields already grow.
            .heightIn(min = h)
            .alpha(if (enabled) 1f else 0.45f)
            .clip(shape)
            .background(bg)
            .border(BorderStroke(1.dp, borderColor ?: outline), shape)
            .clickable(
                interactionSource = interaction,
                // Night 3: ripple in the label's colour — an Ink ripple on an Ink button was invisible.
                indication = ripple(color = fg),
                enabled = enabled && !loading,
                role = Role.Button,
                onClick = { if (haptic != null) haptics.perform(haptic); onClick() },
            )
            .semantics { if (loading) stateDescription = "Busy" }
            .padding(horizontal = if (small) 14.dp else 20.dp),
        horizontalArrangement = Arrangement.Center,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (loading) {
            CircularProgressIndicator(modifier = Modifier.size(18.dp), color = fg, strokeWidth = 2.dp, trackColor = Color.Transparent)
            Spacer(Modifier.width(10.dp))
        } else if (icon != null) {
            Icon(icon, contentDescription = null, tint = fg, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(8.dp))
        }
        T(label, size = if (small) HeyType.Label else HeyType.Body, weight = FontWeight.SemiBold, color = fg, maxLines = 1)
    }
}

@Composable
fun IconBtn(
    icon: ImageVector,
    label: String,
    onClick: () -> Unit,
    tint: Color = HeyColors.Slate,
    size: Dp = 48.dp,
    background: Color = Color.Transparent,
    /** False: drawn as it is, but announced as a disabled button and not tappable (ACCESSIBILITY.md A8). */
    enabled: Boolean = true,
) {
    Box(
        Modifier
            // Night 2: never under the 48 dp touch minimum. Callers that draw a smaller button (40 dp clear-search
            // and attach, 44 dp unpin) keep their look; the layout and the touch area round them are 48 dp.
            .minimumInteractiveComponentSize()
            .size(size)
            .clip(CircleShape)
            .background(background)
            // Night 3: the ripple is drawn in the icon's own colour. It took Material's content colour (Ink), so on
            // the Ink top bars — Back, Search, ⋮ — pressing showed a dark ripple on a dark bar: no feedback at all.
            .clickable(interactionSource = null, indication = ripple(color = tint), enabled = enabled, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, contentDescription = label, tint = tint, modifier = Modifier.size(22.dp))
    }
}

// ---- chip / toast -------------------------------------------------------------------

@Composable
fun Chip(label: String, bg: Color, fg: Color) {
    Box(
        Modifier
            .clip(RoundedCornerShape(6.dp))
            .background(bg)
            .padding(horizontal = 8.dp, vertical = 3.dp)
    ) {
        T(label, size = 12.sp, weight = FontWeight.SemiBold, color = fg, maxLines = 1)
    }
}

/**
 * The in-app pop-up. 8.0: it is the app's one channel for "that worked" / "that didn't", and it was invisible to
 * screen readers — now it is a polite live region, so TalkBack reads it when it appears.
 *
 * Night 3: it no longer blinks on and off. It rises in and fades out (the last text is kept for the fade), floats
 * on a soft shadow so it reads as above the page, and never gets wider than a phone (tablets, landscape). With
 * "Remove animations" it simply appears and disappears, as before.
 */
@Composable
fun Toast(text: String?, modifier: Modifier = Modifier) {
    val last = remember { LastText() }
    SideEffect { if (text != null) last.value = text }
    val shown = text ?: last.value
    val still = rememberAnimationsRemoved()
    AnimatedVisibility(
        visible = text != null,
        modifier = modifier,
        enter = if (still) EnterTransition.None else fadeIn(tween(HeyMotion.Medium)) + slideInVertically(tween(HeyMotion.Medium, easing = HeyMotion.Water)) { it / 2 },
        exit = if (still) ExitTransition.None else fadeOut(tween(HeyMotion.Short)),
        label = "toast",
    ) {
        if (shown != null) {
            val shape = RoundedCornerShape(HeyRadius.Md)
            Box(
                Modifier
                    .padding(horizontal = HeySpace.Lg)
                    .widthIn(max = 480.dp)
                    .shadow(HeyElevation.Floating, shape)
                    .clip(shape)
                    .background(HeyColors.Ink)
                    .padding(horizontal = HeySpace.Lg, vertical = HeySpace.Md)
                    .semantics { liveRegion = LiveRegionMode.Polite }
            ) {
                T(shown, size = HeyType.Secondary, weight = FontWeight.Medium, color = HeyColors.White, align = TextAlign.Center)
            }
        }
    }
}

/** The last text a [Toast] showed, kept outside snapshot state so it can fade out with its words. */
private class LastText(var value: String? = null)

// ---- helpers -------------------------------------------------------------------------

fun Context.findActivity(): Activity? {
    var c: Context = this
    while (c is ContextWrapper) {
        if (c is Activity) return c
        c = c.baseContext
    }
    return null
}

/** Loads a picked photo (content:// uri) into an ImageBitmap off the main thread. */
@Composable
fun rememberUriBitmap(uri: Uri?): ImageBitmap? {
    val context = LocalContext.current
    var bitmap by remember(uri) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(uri) {
        if (uri == null) return@LaunchedEffect
        bitmap = withContext(Dispatchers.IO) {
            runCatching {
                context.contentResolver.openInputStream(uri)?.use { stream ->
                    val opts = BitmapFactory.Options().apply { inSampleSize = 2 }
                    BitmapFactory.decodeStream(stream, null, opts)?.asImageBitmap()
                }
            }.getOrNull()
        }
    }
    return bitmap
}

@Composable
fun Divider(modifier: Modifier = Modifier) {
    Box(modifier.height(1.dp).background(HeyColors.Line))
}

// ---- people ----------------------------------------------------------------------------

private val TONES = listOf(
    Color(0xFFDCE4F5), Color(0xFFD9EBE4), Color(0xFFF1E1D3), Color(0xFFE4E0F0),
    Color(0xFFD7E8EF), Color(0xFFEFE6D2), Color(0xFFE6E9EE), Color(0xFFDDE9D6),
)

/** A steady avatar colour for each person. */
fun toneFor(id: String): Color = TONES[(id.hashCode() and 0x7FFFFFFF) % TONES.size]

/** A photo from the server, loaded (and cached) by the view model. */
@Composable
fun RemoteImage(
    attachmentId: String?,
    load: suspend (String) -> ImageBitmap?,
    modifier: Modifier = Modifier,
    description: String = "Photo",
) {
    var bitmap by remember(attachmentId) { mutableStateOf<ImageBitmap?>(null) }
    var failed by remember(attachmentId) { mutableStateOf(false) }
    LaunchedEffect(attachmentId) {
        if (attachmentId == null) { failed = true; return@LaunchedEffect }
        bitmap = load(attachmentId)
        failed = bitmap == null
    }
    Box(modifier.background(HeyColors.Line), contentAlignment = Alignment.Center) {
        val b = bitmap
        when {
            b != null -> androidx.compose.foundation.Image(
                b, contentDescription = description,
                contentScale = androidx.compose.ui.layout.ContentScale.Crop,
                modifier = Modifier.matchParentSize(),
            )
            failed -> T("Photo unavailable", size = 13.sp, color = HeyColors.Muted)
            // Night 3: a gentle pulse instead of the word "Loading…" in every photo while it downloads — a grid of
            // photos read as a grid of error messages. TalkBack still hears "Loading photo".
            else -> SkeletonBlock(Modifier.matchParentSize().semantics { contentDescription = "Loading photo" }, RectangleShape, color = HeyColors.Ground)
        }
    }
}

// ---- verified badge / avatars with photos ------------------------------------------------

/** Verified: the brass seal (face check + ID photo done). */
@Composable
fun VerifiedBadge(size: Dp = 16.dp, modifier: Modifier = Modifier, describe: Boolean = true) {
    SealBadge(size, modifier, describe = describe)
}

@Composable
fun NameWithBadge(name: String, verified: Boolean, size: TextUnit = 16.sp, weight: FontWeight = FontWeight.SemiBold, color: Color = HeyColors.Text, family: FontFamily = Body) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        T(name, Modifier.weight(1f, fill = false), size = size, weight = weight, color = color, family = family, maxLines = 1)
        if (verified) VerifiedBadge((size.value + 2).dp, Modifier.padding(start = 4.dp))
    }
}

/**
 * Someone's profile photo if they have one, otherwise their initials on a colour.
 * [load] fetches the photo (the view model caches it); [version] forces a reload after a change.
 */
@Composable
fun AvatarImage(
    userId: String,
    name: String,
    hasPhoto: Boolean,
    load: suspend (String) -> ImageBitmap?,
    size: Dp = 44.dp,
    online: Boolean = false,
    ring: Color = HeyColors.White,
    version: Int = 0,
    tone: Color = toneFor(userId),
) {
    var bitmap by remember(userId, hasPhoto, version) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(userId, hasPhoto, version) {
        bitmap = if (hasPhoto) load(userId) else null
    }
    val b = bitmap
    if (b == null) {
        Avatar(initialsOf(name), tone, size, online = online, ring = ring)
    } else {
        Box(Modifier.size(size)) {
            androidx.compose.foundation.Image(
                b, contentDescription = name,
                contentScale = androidx.compose.ui.layout.ContentScale.Crop,
                modifier = Modifier
                    .size(size)
                    .aspectRatio(1f)
                    .clip(CircleShape),
            )
            if (online) OnlineDot(size, ring, Modifier.align(Alignment.BottomEnd))
        }
    }
}

// ---- shared rows ---------------------------------------------------------------------------

@Composable
fun SectionCard(modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Column(
        modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(20.dp))
            .border(1.dp, HeyColors.Line, RoundedCornerShape(20.dp))
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) { content() }
}

@Composable
fun Toggle(label: String, detail: String, value: Boolean, enabled: Boolean = true, onChange: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth().padding(vertical = 10.dp).alpha(if (enabled) 1f else 0.5f), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f).padding(end = 12.dp)) {
            T(label, weight = FontWeight.Medium)
            if (detail.isNotBlank()) T(detail, size = 13.sp, color = HeyColors.Muted, lineHeight = 18.sp)
        }
        Switch(
            checked = value,
            onCheckedChange = onChange,
            enabled = enabled,
            colors = SwitchDefaults.colors(
                checkedTrackColor = HeyColors.Blue600,
                checkedThumbColor = HeyColors.White,
                // Off must be as readable as on (ACCESSIBILITY.md A2): a Slate outline and thumb on the pale track —
                // 5.95:1 and 4.86:1 — where white-on-LineStrong was 1.52:1, i.e. a switch you could not see. Same
                // tokens as SwitchRow in Kit.kt.
                uncheckedTrackColor = HeyColors.Line,
                uncheckedThumbColor = HeyColors.Slate,
                uncheckedBorderColor = HeyColors.Slate,
            ),
        )
    }
}

/** A tappable settings-style row with an icon. */
@Composable
fun MenuRow(icon: ImageVector, label: String, detail: String? = null, tint: Color = HeyColors.Blue600, color: Color = HeyColors.Text, onClick: () -> Unit) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .clickable(role = Role.Button, onClick = onClick)
            .padding(horizontal = 4.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Icon(icon, contentDescription = null, tint = tint, modifier = Modifier.size(22.dp))
        Column(Modifier.weight(1f)) {
            T(label, weight = FontWeight.Medium, color = color)
            if (detail != null) T(detail, size = 13.sp, color = HeyColors.Muted, lineHeight = 18.sp)
        }
    }
}

@Composable
fun Fact(label: String, value: String, mono: Boolean = false) {
    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
        T(label, size = 13.sp, color = HeyColors.Muted)
        if (mono) T(value, size = 15.sp, family = Mono, color = HeyColors.Navy900, letterSpacing = 1.sp) else T(value, lineHeight = 21.sp)
    }
}
