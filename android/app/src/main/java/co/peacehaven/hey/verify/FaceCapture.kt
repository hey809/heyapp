package co.peacehaven.hey.verify

import androidx.camera.core.ImageProxy
import kotlinx.coroutines.CompletableDeferred
import java.util.concurrent.atomic.AtomicReference

/**
 * Hands out camera frames for the guided face challenge (6.0.1). The phone decides nothing and runs no timers: each
 * frame goes to the server (POST /api/verify/face/pose), which says whether the pose is right, how far the step is and
 * what to tell the person.
 *
 * One [Shot] = the same instant twice: a small JPEG (≤ 320 px, ≤ 60 KB) for the live pose call and the full one
 * (≤ 720 px) that is kept when the server answers `ok` and uploaded at the end. Both are upright and NOT mirrored in
 * their pixels (rotated by the sensor rotation before encoding; no EXIF is involved).
 */
class FaceCapture {

    class Shot(val small: ByteArray, val full: ByteArray)

    private val pending = AtomicReference<CompletableDeferred<Shot>?>(null)

    /** The next camera frame (suspends until the analysis thread delivers one). One caller at a time. */
    suspend fun next(): Shot {
        val d = CompletableDeferred<Shot>()
        pending.set(d)
        try {
            return d.await()
        } finally {
            pending.compareAndSet(d, null)
        }
    }

    /** Every camera frame (analysis thread). Does nothing unless somebody is waiting in [next]. */
    fun analyze(image: ImageProxy) {
        val d = pending.get() ?: return
        val bmp = try { uprightBitmap(image, Jpeg.FACE_MAX_SIDE) } catch (e: Throwable) { return }
        try {
            val full = Jpeg.encode(bmp, Jpeg.FACE_MAX_SIDE, Jpeg.FACE_MAX_BYTES, Jpeg.FACE_QUALITY)
            val small = Jpeg.encode(bmp, Jpeg.POSE_MAX_SIDE, Jpeg.POSE_MAX_BYTES, Jpeg.POSE_QUALITY)
            if (full.isNotEmpty() && small.isNotEmpty() && pending.compareAndSet(d, null)) d.complete(Shot(small, full))
        } catch (e: Throwable) {
            // skip this frame; the next one is tried
        } finally {
            bmp.recycle()
        }
    }
}
