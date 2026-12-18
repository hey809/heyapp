package co.peacehaven.hey.verify

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.BitmapRegionDecoder
import android.graphics.ImageFormat
import android.graphics.Matrix
import android.graphics.Rect
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.core.content.ContextCompat
import java.io.ByteArrayOutputStream
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/*
 * CameraX frame helpers for the verification screens. Photos never touch the disk: they live in memory until they are
 * uploaded, and the server deletes them right after the check.
 */

/** The Y (luma) plane of a YUV_420_888 frame, copied into [reuse] when it is big enough. Analysis thread only. */
fun lumaOf(image: ImageProxy, reuse: ByteArray? = null): Luma {
    val plane = image.planes[0]
    val buffer = plane.buffer
    buffer.rewind()
    val size = buffer.remaining()
    val data = if (reuse != null && reuse.size >= size) reuse else ByteArray(size)
    buffer.get(data, 0, size)
    return Luma(data, image.width, image.height, plane.rowStride, plane.pixelStride)
}

/**
 * The frame as an upright bitmap (rotated by the sensor's rotation), scaled so its longest side is at most [maxSide].
 * Front-camera frames are NOT mirrored: they are what the camera sees, like a photo of you taken by someone else.
 */
fun uprightBitmap(image: ImageProxy, maxSide: Int): Bitmap {
    val raw = image.toBitmap()
    val rotation = image.imageInfo.rotationDegrees
    val scale = FrameMath.scaleToFit(raw.width, raw.height, maxSide)
    if (rotation == 0 && scale >= 1f) return raw
    val m = Matrix().apply {
        postScale(scale, scale)
        postRotate(rotation.toFloat())
    }
    val out = Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, m, true)
    if (out !== raw) raw.recycle()
    return out
}

/** Extra room kept around the on-screen card window when the ID photo is cropped (6 % per side). */
const val CARD_MARGIN = 0.06f

private val cardExecutor: ExecutorService by lazy { Executors.newSingleThreadExecutor() }

/**
 * Takes the ID photo and crops it to the card window the person saw on screen (plus [CARD_MARGIN]). [viewW]×[viewH] is
 * the size of the preview on screen. The result is an upright JPEG, longest side ≤ 2000 px, cut from the full-size
 * still (not from the small analysis frame), or null on failure. [done] runs on the main thread.
 */
fun takeCardPhoto(context: Context, capture: ImageCapture, viewW: Int, viewH: Int, done: (ByteArray?) -> Unit) {
    val main = ContextCompat.getMainExecutor(context)
    capture.takePicture(cardExecutor, object : ImageCapture.OnImageCapturedCallback() {
        override fun onCaptureSuccess(image: ImageProxy) {
            val result = try { cropToCard(image, viewW, viewH) } catch (e: Throwable) { null }
            image.close()
            main.execute { done(result) }
        }

        override fun onError(exception: ImageCaptureException) {
            main.execute { done(null) }
        }
    })
}

/**
 * The card window of a captured still. The preview and the still are both 4:3 (same field of view), and the preview
 * fills the view (FILL_CENTER), so the window is mapped view → upright image → sensor buffer ([FrameMath.cardInSensor]),
 * inside the image's crop rect. Only that region of the JPEG is decoded, then turned upright in pixels.
 */
fun cropToCard(image: ImageProxy, viewW: Int, viewH: Int): ByteArray {
    val rotation = image.imageInfo.rotationDegrees
    val crop = image.cropRect
    val cw = crop.width().takeIf { it > 0 } ?: image.width
    val ch = crop.height().takeIf { it > 0 } ?: image.height
    val box = if (viewW > 0 && viewH > 0) FrameMath.cardInSensor(viewW, viewH, cw, ch, rotation, CARD_MARGIN) else LumaBox(0, 0, cw, ch)
    val region = Rect(crop.left + box.left, crop.top + box.top, crop.left + box.right, crop.top + box.bottom)
    val cut: Bitmap = if (image.format == ImageFormat.JPEG) {
        val buffer = image.planes[0].buffer
        buffer.rewind()
        val bytes = ByteArray(buffer.remaining()).also { buffer.get(it) }
        var sample = 1
        while (maxOf(region.width(), region.height()) / (sample * 2) >= Jpeg.ID_MAX_SIDE) sample *= 2
        @Suppress("DEPRECATION")
        val decoder = BitmapRegionDecoder.newInstance(bytes, 0, bytes.size, false) ?: error("Couldn't read the photo")
        try {
            decoder.decodeRegion(region, BitmapFactory.Options().apply { inSampleSize = sample }) ?: error("Couldn't read the photo")
        } finally {
            decoder.recycle()
        }
    } else {
        val full = image.toBitmap()
        Bitmap.createBitmap(full, region.left, region.top, region.width(), region.height()).also { if (it !== full) full.recycle() }
    }
    val upright = if (rotation != 0) {
        Bitmap.createBitmap(cut, 0, 0, cut.width, cut.height, Matrix().apply { postRotate(rotation.toFloat()) }, true).also { if (it !== cut) cut.recycle() }
    } else cut
    return Jpeg.encode(upright, Jpeg.ID_MAX_SIDE, Jpeg.ID_MAX_BYTES, Jpeg.ID_QUALITY).also { upright.recycle() }
}

object Jpeg {
    /** Face frames: longest side ≤ 720 px, quality ~85, ≤ 600 KB (prod/VERIFY-CONTRACT.md). */
    const val FACE_MAX_SIDE = 720
    const val FACE_MAX_BYTES = 600 * 1024
    const val FACE_QUALITY = 85

    /** Live pose frames (6.0.1, POST /api/verify/face/pose): longest side ≤ 320 px, ≤ 60 KB. */
    const val POSE_MAX_SIDE = 320
    const val POSE_MAX_BYTES = 60 * 1024
    const val POSE_QUALITY = 75

    /** ID photos: ≤ 2000 px, ≤ 3 MB. */
    const val ID_MAX_SIDE = 2000
    const val ID_MAX_BYTES = 3 * 1024 * 1024
    const val ID_QUALITY = 90

    /** Encodes [bmp] (scaled to [maxSide]) at [quality], stepping the quality down until it fits [maxBytes]. */
    fun encode(bmp: Bitmap, maxSide: Int, maxBytes: Int, quality: Int): ByteArray {
        val scale = FrameMath.scaleToFit(bmp.width, bmp.height, maxSide)
        val sized = if (scale < 1f) {
            Bitmap.createScaledBitmap(bmp, (bmp.width * scale).toInt().coerceAtLeast(1), (bmp.height * scale).toInt().coerceAtLeast(1), true)
        } else bmp
        var out = ByteArray(0)
        for (q in FrameMath.qualitySteps(quality)) {
            val stream = ByteArrayOutputStream()
            sized.compress(Bitmap.CompressFormat.JPEG, q, stream)
            out = stream.toByteArray()
            if (out.size <= maxBytes) break
        }
        if (sized !== bmp) sized.recycle()
        return out
    }

    /** A JPEG that's already upright: re-encoded only if it is bigger than [maxSide] or [maxBytes]. */
    fun fit(jpeg: ByteArray, maxSide: Int, maxBytes: Int, quality: Int): ByteArray {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size, bounds)
        if (bounds.outWidth <= 0) return jpeg
        if (jpeg.size <= maxBytes && maxOf(bounds.outWidth, bounds.outHeight) <= maxSide) return jpeg
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= maxSide) sample *= 2
        val bmp = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.size, BitmapFactory.Options().apply { inSampleSize = sample }) ?: return jpeg
        return encode(bmp, maxSide, maxBytes, quality).also { bmp.recycle() }
    }
}
