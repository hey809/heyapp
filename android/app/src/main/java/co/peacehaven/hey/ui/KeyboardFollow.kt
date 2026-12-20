package co.peacehaven.hey.ui

import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.platform.LocalDensity

/**
 * Night 2: opening the keyboard hid a chat's newest messages (1:1 and group).
 *
 * The chat column is imePadding'd, so the message list gets shorter by the keyboard's height. A LazyColumn (not
 * reverseLayout) keeps its FIRST visible item where it was, so what disappears is the bottom — the last messages,
 * the ones being answered — and nothing scrolled them back: the chat only scrolls to the end when a message arrives.
 *
 * Now, if the end of the list was on screen when the keyboard started to open, the list follows the end while it
 * opens. Someone reading further up is left where they were. The keyboard height is read in snapshotFlow, not in
 * composition, so its animation recomposes nothing.
 */
@Composable
fun FollowEndWhileKeyboardOpens(listState: LazyListState) {
    val ime = WindowInsets.ime
    val density = LocalDensity.current
    LaunchedEffect(listState, ime, density) {
        var before = ime.getBottom(density)
        var followEnd = false
        snapshotFlow { ime.getBottom(density) }.collect { h ->
            if (before == 0 && h > 0) {
                // the layout seen here is the one from before the list started to shrink
                val info = listState.layoutInfo
                followEnd = info.totalItemsCount > 0 && (info.visibleItemsInfo.lastOrNull()?.index ?: -1) >= info.totalItemsCount - 2
            }
            if (h == 0) followEnd = false
            before = h
            val n = listState.layoutInfo.totalItemsCount
            if (followEnd && h > 0 && n > 0) listState.scrollToItem(n - 1)
        }
    }
}
