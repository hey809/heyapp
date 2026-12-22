package co.peacehaven.hey.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.KeyboardArrowDown
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DisplayMode
import androidx.compose.material3.Surface
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.net.Dob
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeyType
import java.time.LocalDate

/**
 * 7.1: the date of birth field (profile step, Edit profile, before the ID check). Tapping it opens the Material date
 * picker (years back to 1900, opens 18 years ago, no future days). Shown as "15 Jun 2005"; [note] sits under it
 * unless there is an [error]. The rules (required, at least 13) are [Dob.problem]; the server checks them again.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun DobField(
    value: LocalDate?,
    onChange: (LocalDate) -> Unit,
    modifier: Modifier = Modifier,
    note: String = "Must match your ID",
    error: String? = null,
    enabled: Boolean = true,
    /**
     * Night 3: raise this to open the picker from outside — the profile step does it from the username field's
     * "Next" key, so the keyboard hands over straight to the date instead of stopping on a field it can't type in.
     */
    openRequests: Int = 0,
) {
    var open by remember { mutableStateOf(false) }
    LaunchedEffect(openRequests) { if (openRequests > 0 && enabled) open = true }

    Box(modifier.fillMaxWidth()) {
        OutlinedTextField(
            value = if (value != null) Dob.display(value) else "",
            onValueChange = {},
            readOnly = true,
            label = { T("Date of birth", size = 14.sp, color = HeyColors.Slate) },
            trailingIcon = { Icon(Icons.Outlined.KeyboardArrowDown, contentDescription = null, tint = HeyColors.Slate) },
            supportingText = {
                T(error ?: note, size = HeyType.Caption, weight = if (error != null) FontWeight.Medium else FontWeight.Normal, color = if (error != null) HeyColors.Danger else HeyColors.Slate)
            },
            isError = error != null,
            singleLine = true,
            textStyle = fieldText,
            shape = RoundedCornerShape(14.dp),
            colors = heyFieldColors(),
            // Hidden from screen readers: the layer above speaks for the whole field (see below).
            modifier = Modifier.fillMaxWidth().clearAndSetSemantics { },
        )
        // The text field would swallow the tap, so a clear layer on top takes it.
        // 8.1 (emulator walk): this layer had a role but no name and covered the field, so "Date of birth" was not in
        // the accessibility tree at all — a TalkBack user could not find a REQUIRED field, and so could not finish
        // signing up. It now announces the field, its value, and the note or error.
        val spoken = value?.let { Dob.display(it) } ?: "Not chosen"
        Box(
            Modifier
                .matchParentSize()
                .clip(RoundedCornerShape(14.dp))
                .clickable(enabled = enabled, onClickLabel = "Choose your date of birth", role = Role.Button) { open = true }
                .semantics {
                    contentDescription = "Date of birth"
                    stateDescription = if (error != null) "$spoken. $error" else "$spoken. $note"
                },
        )
    }

    if (open) {
        val today = remember { LocalDate.now() }
        val years = Dob.FIRST_YEAR..today.year
        val chosen = value?.takeIf { it.year in years } // the picker throws on a date outside its years
        // Night 2 (lead's decision; walk 07-dob-picker.png): Material's date dialog is a fixed 360 dp wide, so on a
        // narrower window (the 320 dp CI phone, small budget phones) the calendar's edges were cut off. Under 360 dp the
        // picker opens as a typed date field, which fits any width, in a dialog sized to the window; the mode toggle
        // stays, so the calendar is still one tap away. 360 dp and wider: the calendar dialog, as before.
        val narrow = LocalConfiguration.current.screenWidthDp < 360
        val state = rememberDatePickerState(
            initialDisplayMode = if (narrow) DisplayMode.Input else DisplayMode.Picker,
            initialSelectedDateMillis = chosen?.let { Dob.toPickerMillis(it) },
            initialDisplayedMonthMillis = Dob.toPickerMillis(chosen ?: Dob.defaultPick(today)),
            yearRange = years,
            selectableDates = remember(today) {
                object : SelectableDates {
                    override fun isSelectableDate(utcTimeMillis: Long): Boolean = Dob.pickable(utcTimeMillis, today)
                    override fun isSelectableYear(year: Int): Boolean = year <= today.year
                }
            },
        )
        val confirm: @Composable () -> Unit = {
            TextButton(
                onClick = {
                    val picked = state.selectedDateMillis
                    if (picked != null) onChange(Dob.fromPickerMillis(picked))
                    open = false
                },
            ) { T("OK", size = 15.sp, weight = FontWeight.SemiBold, color = HeyColors.Cobalt) }
        }
        // Night 3 (CI shot 07-dob-picker): Material's own words were "Select date", "Entered date" and "Date" — at the
        // one moment we ask for something as personal as a birthday, say what it is and show what was picked.
        val title: @Composable () -> Unit = {
            T(
                "Your date of birth", Modifier.padding(start = 24.dp, end = 12.dp, top = 16.dp),
                size = HeyType.Secondary, weight = FontWeight.SemiBold, color = HeyColors.Slate,
            )
        }
        val headline: @Composable () -> Unit = {
            val picked = state.selectedDateMillis?.let { Dob.display(Dob.fromPickerMillis(it)) }
            T(
                picked ?: "Not chosen yet", Modifier.padding(start = 24.dp, end = 12.dp, bottom = 12.dp),
                size = HeyType.Hero, weight = FontWeight.SemiBold, color = if (picked != null) HeyColors.Ink else HeyColors.Slate, maxLines = 1,
            )
        }
        val dismiss: @Composable () -> Unit = {
            TextButton(onClick = { open = false }) { T("Cancel", size = 15.sp, weight = FontWeight.SemiBold, color = HeyColors.Slate) }
        }
        if (!narrow) {
            DatePickerDialog(onDismissRequest = { open = false }, confirmButton = confirm, dismissButton = dismiss) {
                DatePicker(state = state, title = title, headline = headline)
            }
        } else {
            // DatePickerDialog's container is a REQUIRED 360 dp, whatever its properties say, so a window this narrow
            // gets its own dialog: as wide as the window allows, with the same buttons.
            Dialog(onDismissRequest = { open = false }, properties = DialogProperties(usePlatformDefaultWidth = false)) {
                Surface(
                    Modifier.fillMaxWidth().padding(horizontal = 12.dp),
                    shape = RoundedCornerShape(28.dp),
                    color = HeyColors.Surface,
                ) {
                    Column(Modifier.verticalScroll(rememberScrollState())) {
                        DatePicker(state = state, showModeToggle = true, title = title, headline = headline)
                        Row(
                            Modifier.fillMaxWidth().padding(start = 12.dp, end = 12.dp, bottom = 8.dp),
                            horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End),
                        ) {
                            dismiss()
                            confirm()
                        }
                    }
                }
            }
        }
    }
}
