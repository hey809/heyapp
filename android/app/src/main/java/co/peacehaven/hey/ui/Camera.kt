package co.peacehaven.hey.ui

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.view.WindowManager
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.core.resolutionselector.AspectRatioStrategy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.core.view.WindowCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import co.peacehaven.hey.detect.PhoneDetector
import co.peacehaven.hey.verify.FrameMath
import co.peacehaven.hey.verify.Verdict
import co.peacehaven.hey.verify.ViewOnceGate
import co.peacehaven.hey.verify.lumaOf
import com.google.zxing.BarcodeFormat
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.MultiFormatReader
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.common.HybridBinarizer
import kotlinx.coroutines.delay
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

fun Context.hasCameraPermission(): Boolean =
    ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

fun Context.hasMicPermission(): Boolean =
    ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED

/**
 * Live camera preview (CameraX). Nothing is recorded or saved.
 * [onFrame] (optional) gets every analysed frame on a background thread, for the phone / face detector.
 * [onFrame] runs on a background thread: close the frame when done (the helper does that for you).
 */
@Composable
fun CameraPreview(
    modifier: Modifier = Modifier,
    front: Boolean = true,
    onReady: () -> Unit = {},
    onError: () -> Unit = {},
    onFrame: ((ImageProxy) -> Unit)? = null,
    captureRef: ((ImageCapture) -> Unit)? = null,
    /** Preferred analysis frame size (landscape, e.g. 960×720); null = CameraX's default (640×480). */
    analysisSize: android.util.Size? = null,
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    val frameHandler = rememberUpdatedState(onFrame)
    // Day 4 (the app may rotate now): every camera screen stays portrait while the camera is open. The use cases'
    // rotation, the card window's mapping and the crop of the ID photo are worked out for an upright phone, and the
    // activity handles orientation changes itself, so a turn mid-check would skew all of them.
    LockPortrait()
    val previewView = remember {
        PreviewView(context).apply {
            // TextureView mode so the preview can be clipped to a circle.
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            scaleType = PreviewView.ScaleType.FILL_CENTER
        }
    }

    // The bound use cases, so their rotation can follow the screen if it turns while they are open (the portrait
    // lock above is asked for when this appears; the turn can land after the camera is already bound).
    val bound = remember { ArrayList<androidx.camera.core.UseCase>() }
    // Read so this recomposes (and the SideEffect below runs) when the screen turns.
    @Suppress("UNUSED_VARIABLE") val orientation = LocalConfiguration.current.orientation
    SideEffect {
        val rotation = previewView.display?.rotation ?: return@SideEffect
        bound.forEach { u ->
            when (u) {
                is Preview -> u.targetRotation = rotation
                is ImageAnalysis -> u.targetRotation = rotation
                is ImageCapture -> u.targetRotation = rotation
            }
        }
    }

    DisposableEffect(lifecycleOwner, front) {
        val future = ProcessCameraProvider.getInstance(context)
        var provider: ProcessCameraProvider? = null
        var disposed = false
        val executor: ExecutorService = Executors.newSingleThreadExecutor()
        future.addListener({
            if (disposed) return@addListener
            try {
                val p = future.get()
                provider = p
                // With a still capture (the ID photo) the preview and the still are both 4:3, i.e. the same field of
                // view, so a window drawn over the preview can be cut out of the still (verify/CameraFrames.kt).
                val fourByThree = ResolutionSelector.Builder()
                    .setAspectRatioStrategy(AspectRatioStrategy.RATIO_4_3_FALLBACK_AUTO_STRATEGY)
                    .build()
                val preview = if (captureRef != null) Preview.Builder().setResolutionSelector(fourByThree).build() else Preview.Builder().build()
                preview.setSurfaceProvider(previewView.surfaceProvider)
                val selector = if (front) CameraSelector.DEFAULT_FRONT_CAMERA else CameraSelector.DEFAULT_BACK_CAMERA
                val uses = mutableListOf<androidx.camera.core.UseCase>(preview)
                if (onFrame != null) {
                    val builder = ImageAnalysis.Builder()
                        .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                        .setOutputImageFormat(ImageAnalysis.OUTPUT_IMAGE_FORMAT_YUV_420_888)
                    if (analysisSize != null) {
                        builder.setResolutionSelector(
                            ResolutionSelector.Builder()
                                .setAspectRatioStrategy(AspectRatioStrategy.RATIO_4_3_FALLBACK_AUTO_STRATEGY)
                                .setResolutionStrategy(ResolutionStrategy(analysisSize, ResolutionStrategy.FALLBACK_RULE_CLOSEST_LOWER_THEN_HIGHER))
                                .build(),
                        )
                    }
                    val analysis = builder.build()
                    analysis.setAnalyzer(executor) { image ->
                        try {
                            frameHandler.value?.invoke(image)
                        } finally {
                            image.close()
                        }
                    }
                    uses.add(analysis)
                }
                if (captureRef != null) {
                    val capture = ImageCapture.Builder()
                        .setCaptureMode(ImageCapture.CAPTURE_MODE_MAXIMIZE_QUALITY)
                        .setResolutionSelector(fourByThree) // the largest 4:3 size the sensor gives
                        .build()
                    uses.add(capture)
                    captureRef(capture)
                }
                p.unbindAll()
                previewView.display?.rotation?.let { r ->
                    uses.forEach { u ->
                        when (u) {
                            is Preview -> u.targetRotation = r
                            is ImageAnalysis -> u.targetRotation = r
                            is ImageCapture -> u.targetRotation = r
                        }
                    }
                }
                p.bindToLifecycle(lifecycleOwner, selector, *uses.toTypedArray())
                bound.clear()
                bound.addAll(uses)
                onReady()
            } catch (e: Exception) {
                onError()
            }
        }, ContextCompat.getMainExecutor(context))
        onDispose {
            disposed = true
            bound.clear()
            provider?.unbindAll()
            executor.shutdown()
        }
    }

    AndroidView(factory = { previewView }, modifier = modifier)
}

/**
 * Holds the activity in portrait while this is in the composition. Day 4: delegates to MainActivity's single
 * portrait hold ([co.peacehaven.hey.KeepPortraitWhileShown]) so there is one owner of requestedOrientation; two
 * writers saving and restoring each other's value could leave Hey stuck in portrait after a camera closed.
 */
@Composable
fun LockPortrait(enabled: Boolean = true) {
    if (enabled) co.peacehaven.hey.KeepPortraitWhileShown()
}

/** Kept for the older screens: front camera, preview only. */
@Composable
fun FrontCameraPreview(modifier: Modifier = Modifier, onReady: () -> Unit = {}, onError: () -> Unit = {}) =
    CameraPreview(modifier, front = true, onReady = onReady, onError = onError)

private val photoExecutor: ExecutorService by lazy { Executors.newSingleThreadExecutor() }

/** Takes a still photo with [capture] and returns it as an upright JPEG (at most [max] px), or null on failure. [done] runs on the main thread. */
fun takePhoto(context: Context, capture: ImageCapture, max: Int, done: (ByteArray?) -> Unit) {
    val main = ContextCompat.getMainExecutor(context)
    capture.takePicture(photoExecutor, object : ImageCapture.OnImageCapturedCallback() {
        override fun onCaptureSuccess(image: ImageProxy) {
            // Off the main thread and downsampled: decoding the full 12 MP JPEG to ARGB on the main thread freezes the UI for ~1 s.
            val result = runCatching {
                val rotation = image.imageInfo.rotationDegrees.toFloat()
                co.peacehaven.hey.jpegOf(decodeScaled(image, max), max, rotation, 88)
            }.getOrNull()
            image.close()
            main.execute { done(result) }
        }

        override fun onError(exception: ImageCaptureException) {
            main.execute { done(null) }
        }
    })
}

/** Decodes a captured frame; a JPEG is decoded with an inSampleSize so its long side stays between [max] and 2×[max]. */
private fun decodeScaled(image: ImageProxy, max: Int): Bitmap {
    if (image.format != ImageFormat.JPEG) return image.toBitmap()
    val buffer = image.planes[0].buffer
    buffer.rewind()
    val bytes = ByteArray(buffer.remaining()).also { buffer.get(it) }
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
    var sample = 1
    while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= max) sample *= 2
    return BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
        ?: error("Couldn't decode the photo")
}

/** Runs the phone / face detector on a camera frame. Returns null if the model isn't available. */
fun detectOn(context: Context, image: ImageProxy): PhoneDetector.Result? =
    PhoneDetector.get(context)?.let { runCatching { it.detect(image) }.getOrNull() }

/** Every 4th pixel of every 4th row is plenty for a mean, and 16× cheaper than the whole plane. */
private const val LUMA_STEP = 4

/**
 * One view-once analysis frame (7.3 §A), in the contract's order and at the contract's prices:
 *  1. the mean of the Y plane straight off the [ImageProxy] — no bitmap, no model, a few microseconds — and a
 *     frame that is too dark returns here, before any inference is paid for;
 *  2. and 3. one run of the model, whose single [PhoneDetector.Result] answers both "a camera?" and "enough of a
 *     face?".
 * Returns the gate's verdict for this frame, or null when the model isn't on this phone.
 * Runs on the analyser thread; [reuse] is a scratch buffer for the Y plane, kept across frames by the caller.
 */
fun viewOnceFrame(context: Context, image: ImageProxy, gate: ViewOnceGate, reuse: ByteArray? = null): Verdict? {
    val dark = gate.darkFrame(FrameMath.meanLuma(lumaOf(image, reuse), step = LUMA_STEP))
    if (!dark.runModel) return dark
    val seen = detectOn(context, image) ?: return null
    return gate.modelFrame(seen.phoneSeen, seen.faceBox)
}

/** Looks for a QR code in a camera frame. Returns its text, or null. */
fun decodeQr(image: ImageProxy): String? {
    val plane = image.planes.firstOrNull() ?: return null
    val width = image.width
    val height = image.height
    val buffer = plane.buffer
    val rowStride = plane.rowStride
    val data = ByteArray(width * height)
    if (rowStride == width) {
        buffer.rewind()
        buffer.get(data, 0, minOf(data.size, buffer.remaining()))
    } else {
        val row = ByteArray(rowStride)
        for (y in 0 until height) {
            buffer.position(y * rowStride)
            val n = minOf(rowStride, buffer.remaining())
            buffer.get(row, 0, n)
            System.arraycopy(row, 0, data, y * width, minOf(width, n))
        }
    }
    val source = PlanarYUVLuminanceSource(data, width, height, 0, 0, width, height, false)
    val reader = MultiFormatReader().apply {
        setHints(mapOf(DecodeHintType.POSSIBLE_FORMATS to listOf(BarcodeFormat.QR_CODE), DecodeHintType.TRY_HARDER to true))
    }
    // decodeWithState keeps the hints above (decode(BinaryBitmap) resets them to null and scans every 1D/2D format).
    // No rotated retry: PlanarYUVLuminanceSource can't rotate (throws UnsupportedOperationException) and QR detection is orientation-independent anyway.
    return runCatching { reader.decodeWithState(BinaryBitmap(HybridBinarizer(source))).text }.getOrNull()
}

/** Makes a QR code bitmap for [text]. */
fun qrBitmap(text: String, size: Int): Bitmap {
    val matrix = com.google.zxing.qrcode.QRCodeWriter().encode(
        text, BarcodeFormat.QR_CODE, size, size,
        mapOf(com.google.zxing.EncodeHintType.MARGIN to 1, com.google.zxing.EncodeHintType.ERROR_CORRECTION to com.google.zxing.qrcode.decoder.ErrorCorrectionLevel.M),
    )
    val pixels = IntArray(size * size)
    for (y in 0 until size) for (x in 0 until size) pixels[y * size + x] = if (matrix.get(x, y)) 0xFF0B1F4B.toInt() else 0xFFFFFFFF.toInt()
    return Bitmap.createBitmap(pixels, size, size, Bitmap.Config.ARGB_8888)
}

/**
 * Blocks screenshots and screen recording while [enabled] (FLAG_SECURE).
 * Turning on is immediate; turning off waits until the leaving screen has finished animating out,
 * so a fading chat or view-once photo is never capturable. (Switching back on cancels the wait.)
 */
@Composable
fun SecureWindow(enabled: Boolean) {
    val activity = LocalContext.current.findActivity()
    LaunchedEffect(enabled) {
        val window = activity?.window ?: return@LaunchedEffect
        if (enabled) {
            window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        } else {
            delay(450L)
            window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
        }
    }
}

/**
 * Light or dark status-bar icons for the current screen; [darkNavIcons] does the same for the system navigation bar
 * and follows [darkIcons] unless told otherwise (an Ink top bar over a white body wants `false, true`).
 */
@Composable
fun StatusBarIcons(darkIcons: Boolean, darkNavIcons: Boolean = darkIcons) {
    val view = LocalView.current
    val activity = LocalContext.current.findActivity()
    LaunchedEffect(darkIcons, darkNavIcons) {
        val window = activity?.window ?: return@LaunchedEffect
        val controller = WindowCompat.getInsetsController(window, view)
        controller.isAppearanceLightStatusBars = darkIcons
        controller.isAppearanceLightNavigationBars = darkNavIcons
    }
}

@Suppress("unused")
private fun rotate(bitmap: Bitmap, degrees: Float): Bitmap =
    if (degrees == 0f) bitmap else Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, Matrix().apply { postRotate(degrees) }, true)
