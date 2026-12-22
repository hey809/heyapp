package co.peacehaven.hey.ui.screens

import android.Manifest
import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.Autorenew
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.QrCodeScanner
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import co.peacehaven.hey.HeyViewModel
import co.peacehaven.hey.Screen
import co.peacehaven.hey.ui.AvatarImage
import co.peacehaven.hey.ui.CameraPreview
import co.peacehaven.hey.ui.ConfirmDialog
import co.peacehaven.hey.ui.HeyButton
import co.peacehaven.hey.ui.IconBtn
import co.peacehaven.hey.ui.ScreenTopBar
import co.peacehaven.hey.ui.SealBadge
import co.peacehaven.hey.ui.SectionHeader
import co.peacehaven.hey.ui.SheetAction
import co.peacehaven.hey.ui.StatusBarIcons
import co.peacehaven.hey.ui.SwitchRow
import co.peacehaven.hey.ui.T
import co.peacehaven.hey.ui.Toast
import co.peacehaven.hey.ui.Variant
import co.peacehaven.hey.ui.decodeQr
import co.peacehaven.hey.ui.hasCameraPermission
import co.peacehaven.hey.ui.qrBitmap
import co.peacehaven.hey.ui.theme.HeyColors
import co.peacehaven.hey.ui.theme.HeySpace
import co.peacehaven.hey.ui.theme.HeyType
import co.peacehaven.hey.ui.theme.Mono

private val CardShape = RoundedCornerShape(24.dp)

/** My public invite code as text and QR. A new code stops the old one working at once. */
@Composable
fun MyCodeScreen(vm: HeyViewModel) {
    StatusBarIcons(darkIcons = false, darkNavIcons = true) // Ink top bar, white body
    val context = LocalContext.current
    val clipboard = LocalClipboardManager.current
    val alias = vm.alias
    val me = vm.me
    var confirmRotate by remember { mutableStateOf(false) }
    var typed by remember { mutableStateOf("") }
    LaunchedEffect(Unit) { vm.refreshAlias() }

    // hey://invite/<alias>/<my identity key>: whoever scans it starts with a sealed line (§1.3)
    val qrText = alias?.let { vm.myInviteQr(it.alias) }
    val qr = remember(qrText) {
        qrText?.takeIf { it.isNotBlank() }?.let { runCatching { qrBitmap(it, 640).asImageBitmap() }.getOrNull() }
    }
    val active = alias?.enabled != false

    fun share() {
        val a = alias ?: return
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, "Connect with me on Hey. My invite code is ${a.alias} (or scan my QR in the app).\nServer: ${vm.serverAddress}")
        }
        runCatching { context.startActivity(Intent.createChooser(send, "Share invite code")) }
            .onFailure { vm.showToast("Code: ${a.alias}") }
    }

    fun sendTyped() {
        if (typed.length < 8) vm.showToast("Type the whole code") else vm.joinWithAlias(typed) { typed = "" }
    }

    Box(Modifier.fillMaxSize().background(HeyColors.Ground)) {
        Column(Modifier.fillMaxSize().navigationBarsPadding().imePadding()) {
            ScreenTopBar("Invite code & QR", onBack = { vm.back() })

            Column(
                Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                // ---- the card ----
                Column(
                    Modifier
                        .padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 8.dp)
                        .widthIn(max = 360.dp)
                        .fillMaxWidth()
                        .shadow(8.dp, CardShape, ambientColor = HeyColors.Ink.copy(alpha = 0.18f), spotColor = HeyColors.Ink.copy(alpha = 0.18f))
                        .clip(CardShape)
                        .background(HeyColors.Surface)
                        .padding(horizontal = 24.dp, vertical = 24.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    if (me != null) {
                        AvatarImage(me.id, me.name, me.hasAvatar, { vm.avatar(it) }, 56.dp, version = vm.avatarVersion)
                        Spacer(Modifier.height(10.dp))
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            T(
                                me.name.ifBlank { "You" },
                                Modifier.weight(1f, fill = false),
                                size = HeyType.Headline,
                                weight = FontWeight.SemiBold,
                                color = HeyColors.Ink,
                                maxLines = 1,
                            )
                            if (me.verified) SealBadge(15.dp, Modifier.padding(start = 5.dp))
                        }
                        Spacer(Modifier.height(20.dp))
                    }

                    Box(Modifier.size(240.dp), contentAlignment = Alignment.Center) {
                        if (qr != null) {
                            Image(qr, contentDescription = "Your QR code", modifier = Modifier.fillMaxSize())
                        } else {
                            T("Loading…", size = HeyType.Secondary, color = HeyColors.Slate)
                        }
                        if (alias != null && !active) {
                            Box(
                                Modifier.matchParentSize().background(Color.White.copy(alpha = 0.86f)),
                                contentAlignment = Alignment.Center,
                            ) {
                                Box(
                                    Modifier.clip(RoundedCornerShape(50)).background(HeyColors.Ink).padding(horizontal = 16.dp, vertical = 8.dp),
                                ) { T("Paused", size = HeyType.Secondary, weight = FontWeight.SemiBold, color = Color.White) }
                            }
                        }
                    }

                    Spacer(Modifier.height(16.dp))
                    T(
                        alias?.alias ?: "…",
                        size = 18.sp,
                        family = Mono,
                        weight = FontWeight.Medium,
                        color = if (active) HeyColors.Ink else HeyColors.SlateLight,
                        letterSpacing = 1.5.sp,
                        align = TextAlign.Center,
                        maxLines = 2, // at the largest font one line cut the code to "HEY-MN8V-67U3-F…" (walk 83)
                    )
                    Spacer(Modifier.height(6.dp))
                    T("Scan with Hey to send me a request", size = 13.sp, color = HeyColors.Slate, align = TextAlign.Center)
                    // Night 3: the one sentence on why scanning beats typing — a scan face to face also seals the line
                    // on their phone (a typed or pasted code never does: SECURITY-AUDIT N2-H3).
                    T(
                        "Scanned face to face, it also seals your line on their phone: proof that nobody, not even the server, is in between.",
                        Modifier.padding(top = 10.dp),
                        size = 13.sp, color = HeyColors.Ink, align = TextAlign.Center, lineHeight = 18.sp,
                    )
                }

                // ---- actions ----
                Row(
                    Modifier.padding(horizontal = HeySpace.Gutter, vertical = 12.dp).widthIn(max = 360.dp).fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                ) {
                    SheetAction(Icons.Outlined.Share, "Share", HeyColors.Cobalt, { share() }, Modifier.weight(1f))
                    // Night 3: copy the code to paste it anywhere — it could only be shared through the share sheet.
                    SheetAction(Icons.Outlined.ContentCopy, "Copy", HeyColors.Cobalt, {
                        val a = alias
                        if (a != null) { clipboard.setText(AnnotatedString(a.alias)); vm.showToast("Code copied") }
                    }, Modifier.weight(1f))
                    SheetAction(Icons.Outlined.QrCodeScanner, "Scan", HeyColors.Cobalt, { vm.open(Screen.Scan("alias")) }, Modifier.weight(1f))
                    SheetAction(Icons.Outlined.Autorenew, "New code", HeyColors.Cobalt, { confirmRotate = true }, Modifier.weight(1f))
                }

                SwitchRow(
                    icon = null,
                    title = "Code is active",
                    subtitle = if (active) "People can send you requests with it. Turn off to pause it" else "Paused: nobody can use it until you turn it back on",
                    checked = active,
                    enabled = alias != null,
                ) { vm.setAliasEnabled(it) }

                // ---- someone else's code ----
                Column(Modifier.fillMaxWidth()) {
                    SectionHeader("Have someone's code?")
                    Column(
                        Modifier.fillMaxWidth().padding(start = HeySpace.Gutter, end = HeySpace.Gutter, top = 4.dp, bottom = 24.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        OutlinedTextField(
                            value = typed,
                            onValueChange = { typed = it.uppercase().filter { c -> c.isLetterOrDigit() || c == '-' }.take(24) },
                            placeholder = { T("HEY-XXXX-XXXX-XXXX", size = 16.sp, family = Mono, color = HeyColors.SlateLight) },
                            singleLine = true,
                            textStyle = fieldText.copy(fontFamily = Mono, letterSpacing = 1.sp),
                            shape = RoundedCornerShape(14.dp),
                            colors = heyFieldColors(),
                            keyboardOptions = KeyboardOptions(
                                capitalization = KeyboardCapitalization.Characters,
                                imeAction = ImeAction.Send,
                            ),
                            keyboardActions = KeyboardActions(onSend = { sendTyped() }),
                            modifier = Modifier.fillMaxWidth(),
                        )
                        HeyButton("Send request", onClick = { sendTyped() }, modifier = Modifier.fillMaxWidth(), enabled = typed.isNotBlank())
                    }
                }
            }
        }
        Toast(vm.toast, Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 24.dp))
    }

    if (confirmRotate) {
        ConfirmDialog(
            title = "Get a new code?",
            body = "Your current code and QR stop working immediately. Your connections aren't affected.",
            confirmLabel = "New code",
            onConfirm = { vm.rotateAlias() },
            onDismiss = { confirmRotate = false },
            danger = false,
        )
    }
}

/**
 * Full-screen QR scanner (back camera).
 * mode "alias": someone's invite QR → sends them a request (and records their key as verified if the QR carries it).
 * mode "link": the web app's QR → links that device and certifies it.
 * mode "verify": [target]'s verify QR on their line page → seals the line on this phone if the key matches.
 * mode "confirm": the QR of an already-linked browser (device id [target]) → certifies it (Night 3, SEC3/SEC2 S2: a
 * browser is confirmed only by reading its screen, never by a button in the list).
 */
@Composable
fun ScanScreen(vm: HeyViewModel, mode: String = "alias", target: String? = null) {
    val linking = mode == "link"
    val verifying = mode == "verify"
    val confirming = mode == "confirm"
    StatusBarIcons(darkIcons = false)
    val context = LocalContext.current
    var granted by remember { mutableStateOf(context.hasCameraPermission()) }
    var cameraFailed by remember { mutableStateOf(false) }
    var asked by remember { mutableStateOf(false) }
    var found by remember { mutableStateOf<String?>(null) }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        granted = ok
        asked = true
    }

    // Ask once on open; the button below covers a later retry.
    LaunchedEffect(Unit) {
        if (!granted) permission.launch(Manifest.permission.CAMERA)
    }

    LaunchedEffect(found) {
        val code = found ?: return@LaunchedEffect
        when {
            linking -> vm.approveLink(code)
            confirming -> {
                val d = vm.devices.firstOrNull { it.id == target }
                if (d != null) vm.confirmDeviceScanned(d, code) else vm.showToast("That browser isn't linked any more")
            }
            // N2-V3: read by the camera, face to face, so the line is sealed — the whole point of a verify scan.
            verifying && target != null -> vm.verifyScanned(target, code, scannedInPerson = true)
            // Read by the camera, so the two phones were face to face: the line is sealed, as on iPhone.
            // A typed or pasted code (above) stays unsealed.
            else -> vm.joinWithAlias(code, scannedInPerson = true) { }
        }
        vm.back()
    }

    val code = found
    val cameraOn = granted && !cameraFailed

    Box(Modifier.fillMaxSize().background(HeyColors.Stage)) {
        if (cameraOn) {
            CameraPreview(
                modifier = Modifier.fillMaxSize(),
                front = false,
                onError = { cameraFailed = true },
                onFrame = { image ->
                    if (found == null) {
                        val text = decodeQr(image)
                        val wanted = when {
                            text == null -> false
                            linking || confirming -> text.startsWith("hey://link/")
                            verifying -> text.startsWith("hey://verify/")
                            else -> text.startsWith("hey://invite/") || text.uppercase().startsWith("HEY-")
                        }
                        if (wanted) found = text
                    }
                },
            )
            Viewfinder(Modifier.align(Alignment.Center).fillMaxWidth(0.68f).aspectRatio(1f))
        } else {
            Column(
                Modifier.align(Alignment.Center).padding(horizontal = 32.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Icon(
                    Icons.Outlined.QrCodeScanner,
                    contentDescription = null,
                    tint = HeyColors.OnDarkMuted,
                    modifier = Modifier.size(48.dp),
                )
                T(
                    when {
                        cameraFailed -> "The camera isn't available."
                        asked -> "Hey needs the camera to scan a QR code."
                        else -> "Allow the camera to scan a QR code."
                    },
                    size = HeyType.Body,
                    color = Color.White,
                    align = TextAlign.Center,
                )
                Spacer(Modifier.height(4.dp))
                if (!cameraFailed) {
                    HeyButton("Allow camera", onClick = { permission.launch(Manifest.permission.CAMERA) }, variant = Variant.WHITE)
                } else if (!linking && !verifying && !confirming) {
                    HeyButton("Type a code", onClick = {
                        vm.back()
                        if (vm.top != Screen.MyCode) vm.open(Screen.MyCode)
                    }, variant = Variant.WHITE)
                }
            }
        }

        // Top bar over the camera.
        Row(
            Modifier
                .fillMaxWidth()
                .background(Brush.verticalGradient(listOf(Color.Black.copy(alpha = 0.55f), Color.Transparent)))
                .statusBarsPadding()
                .heightIn(min = 64.dp) // grows with the font size instead of clipping the title (ACCESSIBILITY.md A1)
                .padding(horizontal = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconBtn(Icons.AutoMirrored.Outlined.ArrowBack, "Back", { vm.back() }, tint = Color.White)
            T(
                when {
                    linking -> "Link a device"
                    confirming -> "Confirm a browser"
                    verifying -> "Scan their code"
                    else -> "Scan a QR code"
                },
                Modifier.padding(start = 4.dp),
                size = 19.sp,
                weight = FontWeight.SemiBold,
                color = Color.White,
                maxLines = 1,
            )
        }

        // Helper pill at the bottom.
        if (cameraOn || code != null) {
            Box(
                Modifier
                    .align(Alignment.BottomCenter)
                    .navigationBarsPadding()
                    .padding(start = 24.dp, end = 24.dp, bottom = 40.dp)
                    .clip(RoundedCornerShape(50))
                    .background(Color.Black.copy(alpha = 0.6f))
                    .padding(horizontal = 18.dp, vertical = 10.dp),
            ) {
                T(
                    when {
                        code != null && linking -> "Code found. Linking…"
                        code != null && confirming -> "Code found. Checking…"
                        code != null && verifying -> "Code found. Comparing…"
                        code != null -> "Code found. Sending request…"
                        linking || confirming -> "Point at the QR code on the web app"
                        verifying -> "Point at the code on their line page"
                        else -> "Point at someone's Hey QR code"
                    },
                    size = HeyType.Secondary,
                    weight = FontWeight.Medium,
                    color = Color.White,
                    align = TextAlign.Center,
                )
            }
        }
    }
}

/** Four white corner brackets (rounded), no full border. */
@Composable
private fun Viewfinder(modifier: Modifier = Modifier) {
    Canvas(modifier) {
        val stroke = 4.dp.toPx()
        val arm = 28.dp.toPx()
        val radius = 14.dp.toPx()
        val s = stroke / 2f
        val k = 0.448f // control-point offset for a quarter circle
        val corner = Path().apply {
            moveTo(s, s + arm)
            lineTo(s, s + radius)
            cubicTo(s, s + radius * k, s + radius * k, s, s + radius, s)
            lineTo(s + arm, s)
        }
        val style = Stroke(width = stroke, cap = StrokeCap.Round, join = StrokeJoin.Round)
        for ((sx, sy) in listOf(1f to 1f, -1f to 1f, 1f to -1f, -1f to -1f)) {
            scale(sx, sy) { drawPath(corner, Color.White, style = style) }
        }
    }
}
