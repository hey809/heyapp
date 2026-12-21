package co.peacehaven.hey.ui.theme

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.R

/**
 * Hey design tokens. See DESIGN.md at the project root.
 *
 * Ink (near-black navy) carries text, primary buttons and my message bubbles.
 * Cobalt is the only interactive accent (selected tab, unread, links, switches).
 * Brass is reserved for the seal: verified people, view-once photos, private things. Nothing else is brass.
 */
object HeyColors {
    // --- core palette ---
    val Ink = Color(0xFF111A2E)
    val InkSoft = Color(0xFF22304D)
    val Slate = Color(0xFF5A6478) // secondary text (6.0:1 on white)

    /**
     * Tertiary text: timestamps, placeholders, "Photo unavailable".
     *
     * 8.0: this was #8A93A6, which is 3.1:1 on white — below WCAG AA's 4.5:1 for text this size, and it is used
     * for EVERY timestamp in the chat list and every field placeholder, i.e. small grey text on white all over
     * the app. Darkened to 4.8:1. It stays clearly quieter than [Slate] (6.0:1), so the hierarchy survives.
     */
    val SlateLight = Color(0xFF697387)
    val Ground = Color(0xFFF3F4F7)
    val Wallpaper = Color(0xFFECEEF2) // behind chat bubbles
    val Surface = Color(0xFFFFFFFF)
    val Pressed = Color(0xFFF0F2F6)
    val Cobalt = Color(0xFF2350D8)
    val CobaltDeep = Color(0xFF1B3FAE)
    val CobaltSoft = Color(0xFFE9EEFC)
    val Brass = Color(0xFFA47A2A)
    val BrassBright = Color(0xFFD9B66C) // brass on dark surfaces
    val BrassSoft = Color(0xFFF7EFDD)

    // --- aliases kept for older screens (map onto the palette above) ---
    val Navy950 = Color(0xFF0A1120)
    val Navy900 = Ink
    val Navy800 = InkSoft
    val Navy700 = Color(0xFF2E3D5C)
    val Blue600 = Cobalt
    val Blue700 = CobaltDeep
    val Blue400 = Color(0xFF7C9BF0)
    val Blue100 = Color(0xFFDCE4FB)
    val Blue50 = CobaltSoft
    val White = Surface
    val Line = Color(0xFFE6E8EE)
    val LineStrong = Color(0xFFCDD2DC)
    val Text = Ink
    val Muted = Slate
    val Success = Color(0xFF177A55)
    val SuccessBg = Color(0xFFE2F3EB)
    val Warn = Color(0xFF8A5A00)
    val WarnBg = Color(0xFFFFF2D9)
    // 8.0 (ACCESSIBILITY.md A7): was #C23B30, 4.46:1 on DangerBg — the red view-once cards ("Camera detected", "Photo
    // destroyed") missed AA. #B5362C: 5.01:1 on DangerBg, 5.95:1 on white. iOS shares this value — change both.
    val Danger = Color(0xFFB5362C)
    val DangerBg = Color(0xFFFBE7E5)
    val Online = Color(0xFF1E9E62)
    val OnDarkMuted = Color(0xFFB7C0D4)
    // 8.0 (A7): was #FF8F85, 3.96:1 as the view-once "Room check" pill text on its tinted navy. #FFB3AC: 5.12:1.
    // Alert is only ever used on dark surfaces, so lighter is better everywhere it appears. iOS shares it too.
    val Alert = Color(0xFFFFB3AC)
    val Ok = Color(0xFF5CD6A0)
    val Stage = Color(0xFF060B16)
}

val Display = FontFamily(Font(R.font.bricolage_bold, FontWeight.Bold))
val Body = FontFamily(
    Font(R.font.figtree_regular, FontWeight.Normal),
    Font(R.font.figtree_medium, FontWeight.Medium),
    Font(R.font.figtree_semibold, FontWeight.SemiBold),
)
val Mono = FontFamily(Font(R.font.jetbrains_mono_medium, FontWeight.Medium))

/**
 * Type scale (sp). Titles use Display; everything else Body.
 *
 * Night 3: the scale is also handed to Material ([HeyTypography]), role by role, so Material's own text — dialog
 * buttons, menu items, badges, the date picker, text-field labels — is set in Figtree at these sizes instead of
 * Roboto at Material's. Which role is which:
 *   Hero     26  Display  headlineMedium  profile name, onboarding headline
 *   Title    22  Display  headlineSmall   tab titles in the top bar
 *   BarTitle 19  SemiBold titleLarge      pushed-screen title in the top bar
 *   Headline 17  SemiBold titleMedium     dialog / sheet titles, empty-state titles
 *   Body     16  Regular  bodyLarge       row titles (SemiBold), settings rows, message text
 *   Label    14  SemiBold labelLarge      small buttons, chips
 *   Secondary 14 Regular  bodyMedium      previews, subtitles, explanations
 *   Small    13  Regular  —               captions under fields, details in cards
 *   Caption  12  Regular  bodySmall       timestamps, badges, nav labels (labelMedium, SemiBold)
 */
object HeyType {
    val Title = 22.sp // screen titles in the top bar, Display
    val Hero = 26.sp // profile name, onboarding headline, Display
    val Headline = 17.sp // list row titles, dialog titles (SemiBold)
    val Body = 16.sp
    val Secondary = 14.sp // previews, subtitles
    val Caption = 12.sp // timestamps, section headers
    /** Night 3: pushed-screen titles (ScreenTopBar), SemiBold Body. */
    val BarTitle = 19.sp
    /** Night 3: labels of small buttons and chips, SemiBold. */
    val Label = 14.sp
    /** Night 3: helper text under a field, details inside a card. */
    val Small = 13.sp
}

/**
 * Spacing / size tokens (4 dp grid).
 *
 * Night 3: a named rhythm, so gaps stop being picked by eye (10, 14, 18 … dp). Use [Xs]…[Xxl] for gaps and padding:
 * 4 inside a group (icon ↔ its label), 8 between related lines, 12 between items in a group, 16 = the screen edge
 * and between groups, 24 between sections, 32/48 around a hero or an empty state.
 */
object HeySpace {
    val Gutter = 16.dp
    val RowHeight = 72.dp
    val ListAvatar = 50.dp
    val BarAvatar = 38.dp
    val Touch = 48.dp
    val Icon = 24.dp

    // --- night 3: the rhythm ---
    val Xxs = 2.dp
    val Xs = 4.dp
    val Sm = 8.dp
    val Md = 12.dp
    val Lg = 16.dp
    val Xl = 24.dp
    val Xxl = 32.dp
    val Xxxl = 48.dp

    /** Small icons inside fields and chips. */
    val IconSmall = 20.dp
    /** Top bars: at least this tall, taller when the font needs it. */
    val TopBar = 64.dp
    /** A one-line settings row; [RowTwoLine] when it has a subtitle. */
    val RowOneLine = 56.dp
    val RowTwoLine = 68.dp
    /** Where the text of a [RowHeight] row starts (gutter + avatar + gap): dividers inset to this line up. */
    val RowTextInset = 80.dp
    /** Text column of a reading screen never gets wider than this (tablets, landscape). */
    val ReadingWidth = 560.dp
}

/**
 * Night 3: corner radii. Five sizes, chosen by the size of the thing, so a card, its button and its chip nest:
 * Xs chips and tags · Sm small buttons, inputs inside cards · Md buttons, fields, tiles · Lg cards, dialogs,
 * toasts · Xl bottom sheets and hero panels. Avatars and badges are circles.
 */
object HeyRadius {
    val Xs = 6.dp
    val Sm = 10.dp
    val Md = 14.dp
    val Lg = 20.dp
    val Xl = 24.dp
}

/**
 * Night 3: elevation. Hey is flat — separation comes from the Ground/Line tokens, not shadows. Shadows are kept for
 * things that float over content: the FAB, toasts, menus and sheets.
 */
object HeyElevation {
    val Flat = 0.dp
    val Card = 1.dp
    val Raised = 3.dp
    val Floating = 6.dp
}

/** Material's shape roles, mapped onto [HeyRadius] (menus, snackbars, date picker, text fields that take defaults). */
val HeyShapes = Shapes(
    extraSmall = RoundedCornerShape(8.dp),
    small = RoundedCornerShape(HeyRadius.Sm),
    medium = RoundedCornerShape(HeyRadius.Md),
    large = RoundedCornerShape(HeyRadius.Lg),
    extraLarge = RoundedCornerShape(HeyRadius.Xl),
)

/**
 * Material's type roles, mapped onto [HeyType] (see the table there).
 *
 * Built from Material's defaults with `copy`, so each role keeps Material's line-height style and platform text
 * style. Letter spacing is 0 everywhere: Figtree is spaced for 0, Material's +0.5 sp (meant for Roboto) made every
 * Android line ~4 % wider than the same line on the iPhone, which also tracks at 0 — at 320 dp that is the
 * difference between "Let people see when you've read their messages" fitting on two lines or three.
 * [bodyLarge] keeps its 24 sp line height: it is the default style under every [T], so nothing moves vertically.
 */
val HeyTypography: Typography = Typography().let { m ->
    fun TextStyle.hey(family: FontFamily, weight: FontWeight, size: TextUnit, line: TextUnit) =
        copy(fontFamily = family, fontWeight = weight, fontSize = size, lineHeight = line, letterSpacing = 0.sp)
    Typography(
        displayLarge = m.displayLarge.hey(Display, FontWeight.Bold, 48.sp, 56.sp),
        displayMedium = m.displayMedium.hey(Display, FontWeight.Bold, 40.sp, 48.sp),
        displaySmall = m.displaySmall.hey(Display, FontWeight.Bold, 32.sp, 40.sp),
        headlineLarge = m.headlineLarge.hey(Display, FontWeight.Bold, 28.sp, 34.sp),
        headlineMedium = m.headlineMedium.hey(Display, FontWeight.Bold, HeyType.Hero, 32.sp),
        headlineSmall = m.headlineSmall.hey(Display, FontWeight.Bold, HeyType.Title, 28.sp),
        titleLarge = m.titleLarge.hey(Body, FontWeight.SemiBold, HeyType.BarTitle, 26.sp),
        titleMedium = m.titleMedium.hey(Body, FontWeight.SemiBold, HeyType.Headline, 24.sp),
        titleSmall = m.titleSmall.hey(Body, FontWeight.SemiBold, HeyType.Secondary, 20.sp),
        bodyLarge = m.bodyLarge.hey(Body, FontWeight.Normal, HeyType.Body, 24.sp),
        bodyMedium = m.bodyMedium.hey(Body, FontWeight.Normal, HeyType.Secondary, 20.sp),
        bodySmall = m.bodySmall.hey(Body, FontWeight.Normal, HeyType.Caption, 17.sp),
        labelLarge = m.labelLarge.hey(Body, FontWeight.SemiBold, HeyType.Label, 20.sp),
        labelMedium = m.labelMedium.hey(Body, FontWeight.SemiBold, HeyType.Caption, 16.sp),
        labelSmall = m.labelSmall.hey(Body, FontWeight.Medium, 11.sp, 16.sp),
    )
}

@Composable
fun HeyTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        typography = HeyTypography,
        shapes = HeyShapes,
        colorScheme = lightColorScheme(
            primary = HeyColors.Cobalt,
            onPrimary = HeyColors.Surface,
            primaryContainer = HeyColors.CobaltSoft,
            onPrimaryContainer = HeyColors.CobaltDeep,
            secondary = HeyColors.Ink,
            onSecondary = HeyColors.Surface,
            secondaryContainer = HeyColors.CobaltSoft,
            onSecondaryContainer = HeyColors.Ink,
            background = HeyColors.Surface,
            onBackground = HeyColors.Ink,
            surface = HeyColors.Surface,
            onSurface = HeyColors.Ink,
            surfaceVariant = HeyColors.Ground,
            onSurfaceVariant = HeyColors.Slate,
            surfaceContainer = HeyColors.Surface,
            surfaceContainerHigh = HeyColors.Surface,
            surfaceContainerHighest = HeyColors.Ground,
            surfaceContainerLow = HeyColors.Surface,
            outline = HeyColors.LineStrong,
            outlineVariant = HeyColors.Line,
            error = HeyColors.Danger,
        ),
        content = content,
    )
}
