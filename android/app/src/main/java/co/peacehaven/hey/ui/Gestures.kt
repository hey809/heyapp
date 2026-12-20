package co.peacehaven.hey.ui

import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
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
