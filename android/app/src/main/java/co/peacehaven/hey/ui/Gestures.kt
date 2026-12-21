package co.peacehaven.hey.ui

import android.os.Build
import android.view.HapticFeedbackConstants
import android.view.View
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.semantics

/**
 * A surface whose only action is a long press (a message bubble, a list row with context actions and no tap).
 *
 * Night 2 (ACCESSIBILITY.md A9 / A12): these used `combinedClickable(onClick = {}, onLongClick = …)`. An empty
 * onClick is still an onClick, so TalkBack announced every message bubble as "double tap to activate" and nothing
 * happened — the real action, the message menu, was hidden behind a dead one. This exposes ONLY the long press, by
 * name ("double tap and hold to [label]"), and gives the same haptic tick as combinedClickable did.
 *
 * The surface is one TalkBack item, as before (its children's text is merged into it), and taps still reach anything
 * inside that handles them (links in a message).
 */
fun Modifier.longPressOnly(label: String, onLong: (() -> Unit)?): Modifier =
    if (onLong == null) this
    else composed {
        val haptics = LocalHapticFeedback.current
        val action = rememberUpdatedState(onLong)
        Modifier
            .pointerInput(Unit) {
                detectTapGestures(onLongPress = {
                    haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                    action.value()
                })
            }
            // Merged, as combinedClickable merged: a bubble is still read as one item (text, time, ticks).
            .semantics(mergeDescendants = true) { onLongClick(label) { action.value(); true } }
    }

// ---- haptics -------------------------------------------------------------------------------------------

/**
 * Night 3: the four kinds of touch feedback Hey uses, and nothing else. A tick is information, so it is kept for
 * moments where the hand should feel that something happened without looking:
 *  [Confirm]   an action went through that cannot be seen at once (message sent, request accepted, PIN saved);
 *  [Reject]    the opposite: a wrong PIN, a send that failed, a destructive confirm;
 *  [Toggle]    a switch or a choice chip changed state, a tab was changed;
 *  [LongPress] a long press opened something (already given by [longPressOnly] and combinedClickable).
 * Never on every tap, never on scroll. The system "Touch feedback" setting is honoured by the platform.
 */
enum class HeyHaptic { Confirm, Reject, Toggle, LongPress }

/** Performs [HeyHaptic]s on the current view. Get one with [rememberHaptics]. */
class HeyHaptics internal constructor(private val view: View) {
    fun perform(kind: HeyHaptic) {
        view.performHapticFeedback(hapticConstant(kind))
    }
}

/** `val haptics = rememberHaptics()` … `haptics.perform(HeyHaptic.Confirm)`. */
@Composable
fun rememberHaptics(): HeyHaptics {
    val view = LocalView.current
    return remember(view) { HeyHaptics(view) }
}

/** CONFIRM / REJECT exist from Android 11; older phones get the nearest older tick. */
internal fun hapticConstant(kind: HeyHaptic): Int = when (kind) {
    HeyHaptic.Confirm -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.CONFIRM else HapticFeedbackConstants.VIRTUAL_KEY
    HeyHaptic.Reject -> if (Build.VERSION.SDK_INT >= 30) HapticFeedbackConstants.REJECT else HapticFeedbackConstants.LONG_PRESS
    HeyHaptic.Toggle -> HapticFeedbackConstants.CLOCK_TICK
    HeyHaptic.LongPress -> HapticFeedbackConstants.LONG_PRESS
}
