package co.peacehaven.hey.ui

import android.content.Context
import android.database.ContentObserver
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.StartOffset
import androidx.compose.animation.core.StartOffsetType
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxScope
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.text.BasicText
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.AbsoluteAlignment
import androidx.compose.ui.Alignment
import androidx.compose.ui.BiasAbsoluteAlignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.Mono
import kotlin.math.max
import kotlin.math.roundToInt
import kotlin.random.Random

/**
 * CipherField: the quiet background of every Ink (dark blue) surface in Hey — the welcome band, the lock screen,
 * the top bars, the bottom navigation bar and my own message bubbles.
 *
 * Short strings of 0/1 glyphs (bright head, fading tail) travel in straight lines: top to bottom on tall surfaces,
 * left to right on wide, short bars. Nothing else: no locks, no Morse, no ripples, no touch handling.
 *
 * Built to cost almost nothing per frame on a cheap phone:
 *  • each stream is ONE [BasicText] whose [AnnotatedString] (one colour span per glyph) is built once and never
 *    re-laid-out — the glyph bitmaps are rasterised once into the text node's display list;
 *  • movement is a single `translationX` / `translationY` on the stream's own [graphicsLayer], driven by one
 *    [rememberInfiniteTransition] per field. The animated value is read ONLY inside the layer block, so a frame
 *    recomposes nothing, re-measures nothing and re-records nothing: the render thread just moves a few layers;
 *  • counts are small (Full 6–14, Strip 2–5, Mini 1), fixed per surface and seeded, so recomposition never
 *    reshuffles anything;
 *  • [CipherPreset.Mini] (my bubbles) is a single static text — zero per-frame cost however many bubbles a chat
 *    has on screen; LazyColumn recycling is the only "animation" there;
 *  • the system "Remove animations" setting (animator duration scale 0) places the streams once and runs no
 *    transition at all. Compose pauses the infinite transition on its own while the window is stopped.
 *
 * Three presets pick the budget from the surface:
 *  [CipherPreset.Full]  — screens and stages (welcome band, lock screen): 6–10 glyphs per stream, 13 sp.
 *  [CipherPreset.Strip] — bars (top bars, navigation bar, profile band): 4–6 glyphs, 12 sp, dimmer.
 *  [CipherPreset.Mini]  — my message bubbles: one faint 3–4 glyph string at a remembered spot, never moving.
 *
 * Dark surfaces only — never put it on white. The ends of the flow are faded with the surface colour (Ink).
 */
enum class CipherPreset { Full, Strip, Mini }

/**
 * @param density multiplies the stream count (Lock screen uses 0.45 so it never competes with the PIN pad).
 * @param interactive kept so call sites keep compiling; the field no longer reads touches (it is scenery only).
 */
@Suppress("UNUSED_PARAMETER")
@Composable
fun CipherField(
    modifier: Modifier = Modifier,
    preset: CipherPreset = CipherPreset.Full,
    density: Float = 1f,
    interactive: Boolean = true,
) {
    // 8.1: pure decoration, hidden from screen readers. The first emulator run's accessibility tree began with the
    // digits themselves ("1 0 0 1 1 0 1 …") — a TalkBack user would have heard them before any content.
    val hidden = modifier.clearAndSetSemantics { }
    if (preset == CipherPreset.Mini) MiniField(hidden) else StreamField(hidden, preset, density)
}

// ---- palette (dark surfaces only) --------------------------------------------------------------------

private const val LEVELS = 10
private const val STRIP_DIM = 0.7f // bars carry white titles and icons: keep the field quieter there
private const val LINE_FACTOR = 1.05f // line height of a vertical stream, in font sizes
private const val MONO_ADVANCE = 0.6f // JetBrains Mono: glyph advance in font sizes (estimate used for timing only)

private val GLYPH = HeyColors.Blue400
private val HEAD = HeyColors.Blue100.copy(alpha = 0.95f)

/** The ten tail shades, far end (dim) to the glyph next to the head: Blue400 warming towards Blue100. */
private val TAIL: Array<Color> = Array(LEVELS) { l ->
    val t = l / (LEVELS - 1).toFloat()
    lerp(GLYPH, HeyColors.Blue100, t * t * 0.5f).copy(alpha = 0.12f + t * 0.5f)
}

private val INK_CLEAR = HeyColors.Ink.copy(alpha = 0f)
private val TopFade = Brush.verticalGradient(listOf(HeyColors.Ink, INK_CLEAR))
private val BottomFade = Brush.verticalGradient(listOf(INK_CLEAR, HeyColors.Ink))
private val LeftFade = Brush.horizontalGradient(listOf(HeyColors.Ink, INK_CLEAR))
private val RightFade = Brush.horizontalGradient(listOf(INK_CLEAR, HeyColors.Ink))

private val FullStyle = TextStyle(
    color = GLYPH, fontFamily = Mono, fontWeight = FontWeight.Medium,
    fontSize = 13.sp, lineHeight = 13.65.sp, textAlign = TextAlign.Center,
)
private val StripStyle = TextStyle(
    color = GLYPH, fontFamily = Mono, fontWeight = FontWeight.Medium,
    fontSize = 12.sp, lineHeight = 12.6.sp, textAlign = TextAlign.Center,
)
private val MiniStyle = TextStyle(
    color = GLYPH, fontFamily = Mono, fontWeight = FontWeight.Medium,
    fontSize = 11.sp, lineHeight = 11.55.sp,
)

// ---- the strings (built once per stream) --------------------------------------------------------------

/**
 * A stream's glyphs as one string, index 0 the far end of the tail and index n-1 the head (the leading glyph
 * in the direction of travel). Vertical streams put a newline between glyphs, horizontal ones a space.
 */
private fun streamText(rnd: Random, n: Int, vertical: Boolean, alpha: Float): AnnotatedString = buildAnnotatedString {
    for (i in 0 until n) {
        val base = if (i == n - 1) HEAD else TAIL[((i.toFloat() / (n - 2)) * (LEVELS - 1)).roundToInt().coerceIn(0, LEVELS - 1)]
        withStyle(SpanStyle(color = base.copy(alpha = base.alpha * alpha))) {
            append(if (rnd.nextBoolean()) "1" else "0")
            if (i < n - 1) append(if (vertical) "\n" else " ")
        }
    }
}

/** The bubble string: 3–4 very faint glyphs (≈ .18 alpha on average), a touch brighter at the head. */
private fun miniText(rnd: Random, n: Int): AnnotatedString = buildAnnotatedString {
    for (i in 0 until n) {
        val colour = if (i == n - 1) HeyColors.Blue100.copy(alpha = 0.24f) else GLYPH.copy(alpha = 0.12f + 0.03f * i)
        withStyle(SpanStyle(color = colour)) {
            append(if (rnd.nextBoolean()) "1" else "0")
            if (i < n - 1) append(" ")
        }
    }
}

// ---- Full / Strip: straight streams on one infinite transition ------------------------------------------

private class StreamSpec(
    val text: AnnotatedString,
    /** Fixed cross-axis position (and the flow-axis start edge), layout-direction independent. */
    val align: BiasAbsoluteAlignment,
    /** Where along its pass the stream is at t = 0 (0..1), so the field is alive from the first frame. */
    val phase: Float,
    /** One pass from fully off the start edge to fully off the end edge. */
    val durationMs: Int,
)

private class FieldSpec(
    val vertical: Boolean,
    /** Length of the surface along the flow axis, px. */
    val surface: Float,
    val style: TextStyle,
    val edge: Dp,
    val streams: List<StreamSpec>,
)

private fun buildField(preset: CipherPreset, densityFactor: Float, w: Int, h: Int, px: Float, fontScale: Float, seed: Int): FieldSpec {
    val rnd = Random(seed)
    val wDp = w / px
    val hDp = h / px
    val full = preset == CipherPreset.Full
    // Night 3 (CI shots 26, 51, 69–74, 82–83): a Strip squeezed into the narrow gap between a long title and the bar's
    // actions was taller than wide, so it turned vertical — a sliver of stacked digits beside the ⋮ that read as a
    // rendering fault. A Strip runs left to right unless its surface is a genuinely tall band.
    val vertical = if (full) h >= w * 0.9f || hDp > 170f else hDp > 170f
    val fontPx = (if (full) 13f else 12f) * px * fontScale
    val count = if (full) {
        (wDp * hDp / 45000f * densityFactor).roundToInt().coerceIn(6, 14)
    } else {
        (max(wDp, hDp) / 150f * densityFactor).roundToInt().coerceIn(2, 5)
    }
    val dim = if (full) 1f else STRIP_DIM
    val surface = if (vertical) h.toFloat() else w.toFloat()
    val streams = ArrayList<StreamSpec>(count)
    for (i in 0 until count) {
        val n = if (full) rnd.nextInt(6, 11) else rnd.nextInt(4, 7)
        val speedDp = if (full) 160f + rnd.nextFloat() * 160f else 120f + rnd.nextFloat() * 100f
        val lenPx = if (vertical) n * LINE_FACTOR * fontPx else (2 * n - 1) * MONO_ADVANCE * fontPx
        val durationMs = ((surface + lenPx) / (speedDp * px) * 1000f).roundToInt().coerceAtLeast(400)
        // spread evenly across the surface, each nudged a little, and kept off the very edge
        val cross = ((i + 0.5f + (rnd.nextFloat() - 0.5f) * 0.7f) / count).coerceIn(0.03f, 0.97f)
        val bias = (cross * 2f - 1f) * 0.94f
        val align = if (vertical) BiasAbsoluteAlignment(bias, -1f) else BiasAbsoluteAlignment(-1f, bias)
        val alpha = (0.6f + rnd.nextFloat() * 0.4f) * dim
        streams.add(StreamSpec(streamText(rnd, n, vertical, alpha), align, rnd.nextFloat(), durationMs))
    }
    return FieldSpec(
        vertical = vertical,
        surface = surface,
        style = if (full) FullStyle else StripStyle,
        edge = if (full) 56.dp else 28.dp,
        streams = streams,
    )
}

@Composable
private fun StreamField(modifier: Modifier, preset: CipherPreset, densityFactor: Float) {
    // Night 2 (ACCESSIBILITY.md A12): "Remove animations" is followed while the field is on screen, and switches the
    // field to StillStreams the moment it changes (see [rememberAnimationsRemoved]).
    val still = rememberAnimationsRemoved()
    // One seed per field instance: a resize rebuilds the same streams at the new scale instead of reshuffling.
    val seed = remember { Random.nextInt() }
    val density = LocalDensity.current
    var size by remember { mutableStateOf(IntSize.Zero) }
    Box(modifier.clipToBounds().onSizeChanged { size = it }) {
        val w = size.width
        val h = size.height
        // Night 3: a Strip with less than 56 dp of room shows nothing rather than one or two lonely digits.
        val tooNarrow = preset == CipherPreset.Strip && w < 56f * density.density
        if (w > 1 && h > 1 && !tooNarrow) {
            val field = remember(preset, densityFactor, w, h, density.density, density.fontScale) {
                buildField(preset, densityFactor, w, h, density.density, density.fontScale, seed)
            }
            if (still) StillStreams(field) else MovingStreams(field)
            Edges(field)
        }
    }
}

/**
 * True while the system "Remove animations" setting is on (animator duration scale 0), followed live.
 *
 * Night 2 (ACCESSIBILITY.md A12): it was read once, so turning it on mid-session left things moving until the screen
 * was rebuilt. A ContentObserver on the system setting re-reads it the moment it changes.
 * Night 3: public, so every moving part of the app (screen transitions, press scaling, skeleton pulses, toasts)
 * asks the same question the same way. Anything that loops or slides must check it; a plain cross-fade need not.
 */
@Composable
fun rememberAnimationsRemoved(): Boolean {
    val context = LocalContext.current
    var still by remember { mutableStateOf(animationsRemoved(context)) }
    DisposableEffect(context) {
        val resolver = context.contentResolver
        val observer = object : ContentObserver(Handler(Looper.getMainLooper())) {
            override fun onChange(selfChange: Boolean) { still = animationsRemoved(context) }
        }
        resolver.registerContentObserver(Settings.Global.getUriFor(Settings.Global.ANIMATOR_DURATION_SCALE), false, observer)
        still = animationsRemoved(context) // in case it changed between the first read and the registration
        onDispose { resolver.unregisterContentObserver(observer) }
    }
    return still
}

/** The system "Remove animations" setting (animator duration scale 0). */
private fun animationsRemoved(context: Context): Boolean =
    Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f

/** "Remove animations" is on: each stream sits where its phase puts it; no transition, no layer updates. */
@Composable
private fun BoxScope.StillStreams(field: FieldSpec) {
    val span = field.surface
    val vertical = field.vertical
    for (s in field.streams) {
        BasicText(
            text = s.text,
            modifier = Modifier.align(s.align).graphicsLayer {
                if (vertical) translationY = s.phase * (span - size.height).coerceAtLeast(0f)
                else translationX = s.phase * (span - size.width).coerceAtLeast(0f)
            },
            style = field.style,
            softWrap = false,
        )
    }
}

/**
 * The live field. Every stream reads its progress [0, 1] ONLY inside its graphicsLayer block, so the per-frame
 * work is: the transition writes N floats, N layer blocks run, N RenderNode translations change. No composition,
 * layout or draw pass is involved.
 */
@Composable
private fun BoxScope.MovingStreams(field: FieldSpec) {
    val span = field.surface
    val vertical = field.vertical
    val transition = rememberInfiniteTransition(label = "cipher")
    field.streams.forEachIndexed { i, s ->
        key(i) {
            val progress = transition.animateFloat(
                initialValue = 0f,
                targetValue = 1f,
                animationSpec = infiniteRepeatable(
                    animation = tween(durationMillis = s.durationMs, easing = LinearEasing),
                    repeatMode = RepeatMode.Restart,
                    // FastForward: the stream starts mid-pass instead of waiting at the edge.
                    initialStartOffset = StartOffset((s.phase * s.durationMs).roundToInt(), StartOffsetType.FastForward),
                ),
                label = "stream",
            )
            BasicText(
                text = s.text,
                modifier = Modifier.align(s.align).graphicsLayer {
                    // From fully off the start edge (-length) to fully off the end edge (surface).
                    if (vertical) {
                        val len = size.height
                        translationY = progress.value * (span + len) - len
                    } else {
                        val len = size.width
                        translationX = progress.value * (span + len) - len
                    }
                },
                style = field.style,
                softWrap = false,
            )
        }
    }
}

/** Static gradient caps at both ends of the flow, so streams fade in and out instead of popping at the edge. */
@Composable
private fun BoxScope.Edges(field: FieldSpec) {
    if (field.vertical) {
        Box(Modifier.align(Alignment.TopCenter).fillMaxWidth().height(field.edge).background(TopFade))
        Box(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(field.edge).background(BottomFade))
    } else {
        Box(Modifier.align(AbsoluteAlignment.CenterLeft).fillMaxHeight().width(field.edge).background(LeftFade))
        Box(Modifier.align(AbsoluteAlignment.CenterRight).fillMaxHeight().width(field.edge).background(RightFade))
    }
}

// ---- Mini: one static string per bubble ---------------------------------------------------------------

private class MiniSpec(val text: AnnotatedString, val align: BiasAbsoluteAlignment)

/**
 * My bubble's cipher: a single faint 3–4 glyph string at a remembered random spot. It never moves — a chat with
 * thirty Ink bubbles on screen costs nothing per frame — and a bubble that scrolls back in simply picks a new spot.
 */
@Composable
private fun MiniField(modifier: Modifier) {
    val mini = remember {
        val rnd = Random.Default
        MiniSpec(
            text = miniText(rnd, if (rnd.nextBoolean()) 3 else 4),
            align = BiasAbsoluteAlignment((rnd.nextFloat() * 2f - 1f) * 0.85f, (rnd.nextFloat() * 2f - 1f) * 0.85f),
        )
    }
    Box(modifier.clipToBounds()) {
        BasicText(text = mini.text, modifier = Modifier.align(mini.align), style = MiniStyle, softWrap = false)
    }
}
