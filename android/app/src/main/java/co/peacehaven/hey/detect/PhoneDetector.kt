package co.peacehaven.hey.detect

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Matrix
import android.util.Log
import androidx.camera.core.ImageProxy
import co.peacehaven.hey.verify.FaceBox
import java.nio.FloatBuffer

/**
 * Runs the trained YOLO model (assets/phone_detector.onnx, classes: 0 = phone, 1 = face) on camera frames.
 * One model, one run a frame: the view-once gate (7.3 §A) takes "is a phone pointed at the screen?" AND
 * "is a face there, and enough of it?" out of the same [Result] — there is no second model anywhere in the app.
 *
 * The graph is fixed at 1×3×320×320 in and 1×6×2100 out: rows 0–3 are the box (centre x, centre y, width,
 * height) in those 320 input pixels, row 4 is the phone score and row 5 the face score, for each of 2100
 * candidate boxes (40² + 20² + 10² cells).
 */
class PhoneDetector private constructor(private val env: OrtEnvironment, private val session: OrtSession) {

    /**
     * The best phone and face score in this frame, and the box of the best face ([faceBox], null when nothing
     * reached [FACE_THRESHOLD]). The box is in the model's own 320×320 input, which is what
     * `ViewOnceChecks.faceVisible` expects.
     */
    data class Result(val phone: Float, val face: Float, val faceBox: FaceBox? = null) {
        val phoneSeen: Boolean get() = phone >= PHONE_THRESHOLD
        val faceSeen: Boolean get() = face >= FACE_THRESHOLD
    }

    private val inputName = session.inputNames.iterator().next()
    private val pixels = IntArray(SIZE * SIZE)
    private val input = FloatArray(3 * SIZE * SIZE)

    /** Highest confidence per class in this frame, plus the best face's box. Call from a background thread. */
    @Synchronized
    fun detect(bitmap: Bitmap): Result {
        val scaled = if (bitmap.width == SIZE && bitmap.height == SIZE) bitmap else Bitmap.createScaledBitmap(bitmap, SIZE, SIZE, true)
        scaled.getPixels(pixels, 0, SIZE, 0, 0, SIZE, SIZE)
        if (scaled !== bitmap) scaled.recycle()
        val area = SIZE * SIZE
        for (i in 0 until area) {
            val p = pixels[i]
            input[i] = ((p shr 16) and 0xFF) / 255f
            input[area + i] = ((p shr 8) and 0xFF) / 255f
            input[2 * area + i] = (p and 0xFF) / 255f
        }
        var phone = 0f
        var face = 0f
        var box: FaceBox? = null
        OnnxTensor.createTensor(env, FloatBuffer.wrap(input), longArrayOf(1, 3, SIZE.toLong(), SIZE.toLong())).use { tensor ->
            session.run(mapOf(inputName to tensor)).use { out ->
                @Suppress("UNCHECKED_CAST")
                val rows = (out[0].value as Array<Array<FloatArray>>)[0] // [4 + classes][boxes]
                if (rows.size >= 6) {
                    for (v in rows[4]) if (v > phone) phone = v
                    // The best face AND where it is, in one pass: no second model, no extra inference (7.3 §A).
                    var best = -1
                    val faces = rows[5]
                    for (i in faces.indices) if (faces[i] > face) { face = faces[i]; best = i }
                    if (best >= 0 && face >= FACE_THRESHOLD) {
                        box = FaceBox(rows[0][best], rows[1][best], rows[2][best], rows[3][best])
                    }
                }
            }
        }
        return Result(phone, face, box)
    }

    /**
     * A CameraX frame, turned upright and brought to the model's 320×320 in ONE bitmap operation (rotate and
     * scale in the same matrix): the old path made an extra full-size copy for the rotation, which cost a
     * couple of milliseconds a frame for nothing.
     */
    fun detect(image: ImageProxy): Result {
        val raw = image.toBitmap()
        val rotation = ((image.imageInfo.rotationDegrees % 360) + 360) % 360
        // After rotating by 90/270 the frame's width and height swap, so scale against the upright size.
        val sideways = rotation % 180 != 0
        val uprightW = if (sideways) raw.height else raw.width
        val uprightH = if (sideways) raw.width else raw.height
        val ready = if (rotation == 0 && uprightW == SIZE && uprightH == SIZE) {
            raw
        } else {
            val m = Matrix().apply {
                postRotate(rotation.toFloat())
                postScale(SIZE / uprightW.toFloat(), SIZE / uprightH.toFloat())
            }
            Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, m, true)
        }
        return try {
            detect(ready)
        } finally {
            ready.recycle()
            if (ready !== raw) raw.recycle()
        }
    }

    fun close() {
        runCatching { session.close() }
    }

    companion object {
        const val SIZE = 320
        const val PHONE_THRESHOLD = 0.45f
        const val FACE_THRESHOLD = 0.40f
        private const val TAG = "PhoneDetector"

        @Volatile private var shared: PhoneDetector? = null
        @Volatile private var failed = false

        /** The model, loaded once. Null if it couldn't be loaded on this phone (the app then falls back to the manual demo switch). */
        fun get(context: Context): PhoneDetector? {
            shared?.let { return it }
            if (failed) return null
            synchronized(this) {
                shared?.let { return it }
                return try {
                    val bytes = context.assets.open("phone_detector.onnx").use { it.readBytes() }
                    val env = OrtEnvironment.getEnvironment()
                    val options = OrtSession.SessionOptions().apply {
                        setIntraOpNumThreads(2)
                        setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT)
                    }
                    PhoneDetector(env, env.createSession(bytes, options)).also { shared = it }
                } catch (e: Throwable) {
                    Log.e(TAG, "Model not available: ${e.message}")
                    failed = true
                    null
                }
            }
        }
    }
}
