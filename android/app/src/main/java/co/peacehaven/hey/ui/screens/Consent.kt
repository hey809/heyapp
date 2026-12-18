package co.peacehaven.hey.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.net.Terms
import co.peacehaven.hey.ui.CipherField
import co.peacehaven.hey.ui.CipherPreset
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.Logo
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.theme.Body
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeyType

/*
 * 8.0 §A (prod/VERIFY-CONTRACT.md) — explicit consent.
 *
 * One UNTICKED checkbox, which blocks Continue until it is ticked, with "Terms" and "Privacy Policy" as tappable
 * links to the server's own pages. It is never pre-ticked and never remembered across a sign-out. The rules live in
 * [Terms] (plain Kotlin, unit-tested); this file is only how they look.
 */

/**
 * The consent row: `[ ] I agree to the Terms and Privacy Policy`.
 *
 * The whole row toggles the box (one 48 dp target, announced as a checkbox), and the two names in the sentence are
 * links of their own that open the server's pages in the phone's browser. They are inline text links, which is what
 * every store's own consent screen uses and what WCAG 2.5.8 exempts from the 48 dp rule — they are not buttons.
 */
@Composable
fun TermsConsent(vm: HeyViewModel, modifier: Modifier = Modifier, onDark: Boolean = false) {
    val accepted = vm.termsAccepted
    val uri = LocalUriHandler.current
    val labelColor = if (onDark) HeyColors.OnDarkMuted else HeyColors.Slate
    val linkColor = if (onDark) HeyColors.Blue400 else HeyColors.Cobalt

    fun open(url: String?, what: String) {
        if (url == null) {
            vm.showToast("Enter the server address first — the $what page lives on your Hey server.")
            return
        }
        if (runCatching { uri.openUri(url) }.isFailure) vm.showToast("No app on this phone can open $url")
    }

    Column(modifier.fillMaxWidth()) {
        Row(
            Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .toggleable(
                    value = accepted,
                    role = Role.Checkbox,
                    onValueChange = { vm.setTermsAccepted(it) },
                )
                .heightIn(min = 48.dp)
                .padding(end = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Checkbox(
                checked = accepted,
                onCheckedChange = null, // the row owns the toggle, so the box is not a second target
                colors = CheckboxDefaults.colors(
                    checkedColor = HeyColors.Cobalt,
                    // The empty box is the one control a new user must find to continue, so its outline needs 3:1
                    // (WCAG 1.4.11). LineStrong was 1.52:1 on white; Slate is 5.95:1 — the token fields and switches use.
                    uncheckedColor = if (onDark) HeyColors.OnDarkMuted else HeyColors.Slate,
                    checkmarkColor = Color.White,
                ),
            )
            ConsentSentence(labelColor = labelColor, linkColor = linkColor, onTerms = { open(vm.termsUrl(), "Terms") }, onPrivacy = { open(vm.privacyUrl(), "Privacy Policy") })
        }
    }
}

/** "I agree to the Terms and Privacy Policy", wrapping onto as many lines as it needs, with two live links. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ConsentSentence(labelColor: Color, linkColor: Color, onTerms: () -> Unit, onPrivacy: () -> Unit) {
    FlowRow(Modifier.fillMaxWidth()) {
        T("I agree to the ", size = HeyType.Secondary, color = labelColor, lineHeight = 22.sp)
        InlineLink(Terms.TERMS_LINK, linkColor, onTerms)
        T(" and ", size = HeyType.Secondary, color = labelColor, lineHeight = 22.sp)
        InlineLink(Terms.PRIVACY_LINK, linkColor, onPrivacy)
    }
}

/** One underlined word inside the sentence that opens a page. */
@Composable
private fun InlineLink(label: String, color: Color, onClick: () -> Unit) {
    Text(
        text = label,
        modifier = Modifier
            .clip(RoundedCornerShape(6.dp))
            .clickable(onClickLabel = "Open $label", role = Role.Button, onClick = onClick)
            .padding(horizontal = 2.dp, vertical = 6.dp)
            .semantics { contentDescription = "$label, opens in your browser" },
        color = color,
        fontSize = HeyType.Secondary,
        fontWeight = FontWeight.SemiBold,
        fontFamily = Body,
        lineHeight = 22.sp,
        textDecoration = TextDecoration.Underline,
    )
}

/**
 * 8.0 §A: "We've updated our Terms" — one screen, the same checkbox, in front of everything else until the person
 * agrees. Shown when the server says the version this account accepted is not the current one
 * ([HeyViewModel.needsTermsReconsent]). Nothing in the account changes and nothing is deleted; there is no way past
 * it except agreeing or signing out, which is what both stores ask for on a material change.
 */
@Composable
fun TermsUpdatedScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false)
    val busy = vm.busy
    val version = vm.legalVersion?.terms

    Column(Modifier.fillMaxSize().background(HeyColors.Surface)) {
        Box(Modifier.fillMaxWidth().background(HeyColors.Ink)) {
            CipherField(Modifier.matchParentSize(), preset = CipherPreset.Strip)
            Column(
                Modifier.fillMaxWidth().statusBarsPadding().padding(start = 24.dp, end = 24.dp, top = 24.dp, bottom = 28.dp),
            ) {
                Logo(44.dp, light = true)
                Spacer(Modifier.height(16.dp))
                OnbHero(Terms.UPDATED_TITLE, color = HeyColors.White)
            }
        }

        Column(
            Modifier
                .weight(1f)
                .fillMaxWidth()
                .verticalScroll(rememberScrollState())
                .padding(start = 24.dp, end = 24.dp, top = 24.dp, bottom = 8.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            T(Terms.UPDATED_BODY, size = HeyType.Body, color = HeyColors.Slate, lineHeight = 23.sp)
            if (!version.isNullOrBlank()) {
                Row(
                    Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(12.dp))
                        .background(HeyColors.Ground)
                        .padding(horizontal = 14.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Icon(Icons.Outlined.Lock, contentDescription = null, tint = HeyColors.Slate, modifier = Modifier.size(16.dp))
                    T("Version $version", size = HeyType.Caption, color = HeyColors.Slate, maxLines = 1)
                }
            }
            FieldError(vm.error)
        }

        Column(
            Modifier.fillMaxWidth().navigationBarsPadding().padding(start = 24.dp, end = 24.dp, top = 4.dp, bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            TermsConsent(vm)
            val reason = Terms.blockedReason(accepted = vm.termsAccepted, ready = true)
            if (reason != null) {
                T(
                    reason,
                    Modifier.fillMaxWidth().semantics { liveRegion = LiveRegionMode.Polite },
                    size = HeyType.Caption, color = HeyColors.Slate, align = TextAlign.Center, lineHeight = 16.sp,
                )
            }
            Toast(vm.toast)
            HeyButton(
                if (busy) "Saving…" else "Agree and continue",
                onClick = { vm.acceptUpdatedTerms() },
                enabled = Terms.canContinue(accepted = vm.termsAccepted, busy = busy, ready = true),
                modifier = Modifier.fillMaxWidth(),
            )
            HeyButton(
                "Sign out",
                onClick = { vm.signOut() },
                variant = Variant.GHOST,
                enabled = !busy,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}
