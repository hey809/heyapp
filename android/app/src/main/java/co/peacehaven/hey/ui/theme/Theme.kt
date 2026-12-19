package co.peacehaven.hey.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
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

/** Type scale (sp). Titles use Display; everything else Body. */
object HeyType {
    val Title = 22.sp // screen titles in the top bar, Display
    val Hero = 26.sp // profile name, onboarding headline, Display
    val Headline = 17.sp // list row titles, dialog titles (SemiBold)
    val Body = 16.sp
    val Secondary = 14.sp // previews, subtitles
    val Caption = 12.sp // timestamps, section headers
}

/** Spacing / size tokens (4 dp grid). */
object HeySpace {
    val Gutter = 16.dp
    val RowHeight = 72.dp
    val ListAvatar = 50.dp
    val BarAvatar = 38.dp
    val Touch = 48.dp
    val Icon = 24.dp
}

@Composable
fun HeyTheme(content: @Composable () -> Unit) {
    MaterialTheme(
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
