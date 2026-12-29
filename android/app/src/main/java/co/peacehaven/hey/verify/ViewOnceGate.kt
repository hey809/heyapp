package co.peacehaven.hey.verify

import kotlin.math.max
import kotlin.math.min

/*
 * 7.3 §A — the strict view-once gate (prod/VERIFY-CONTRACT.md).
 *
 * Three checks on every analysis frame, cheapest first, stopping at the first failure:
 *   1. darkness  — the mean of the Y plane only. No model, no bitmap: a dark frame costs a fraction of a
 *                  millisecond and never reaches inference ([ViewOnceGate.darkFrame] returns runModel = false).
 *   2. face       — from the detector's own face box: found, barely clipped, and big enough.
 *   3. camera     — a phone pointed at the screen.
 * The photo is drawn only while all three pass. Darkness and the face need two bad frames in a row (a passing
 * shadow or a turn of the head must not destroy a photo); a camera closes on the FIRST frame, with no debounce.
 *
 * Plain Kotlin, no Android types, so every rule here is unit-tested (kc/work/PureTest.kt,
 * app/src/test/.../ViewOnce73Test.kt).
 */

/**
 * One detection box as the YOLO model gives it: centre and size, in the model's own square input
 * (`PhoneDetector.SIZE`², i.e. 320×320). Both face rules below are fractions of the frame, and a fraction is
 * unchanged by the squash from the camera's 4:3 frame to that square, so no un-distorting is needed.
 */
data class FaceBox(val cx: Float, val cy: Float, val w: Float, val h: Float) {
    val left: Float get() = cx - w / 2f
    val top: Float get() = cy - h / 2f
    val right: Float get() = cx + w / 2f
    val bottom: Float get() = cy + h / 2f
}

/**
 * Why a view-once photo closed. [message] is what the viewer is told; [flagReason] is what the SENDER is told
 * (null = nothing is sent at all — the owner's decision is that only a camera is ever reported, and it carries
 * no penalty for the viewer).
 */
enum class ViewOnceFail(val message: String, val flagReason: String?) {
    DARK("Move somewhere brighter to view this", null),
    FACE("Show your face to view this", null),
    CAMERA("Camera detected. The photo was destroyed and the sender was told.", "camera"),
}

/**
 * 7.3 §B: why a view-once photo was DESTROYED while it was open — the `flag` a message carries and the `reason`
 * the flag endpoint is given. The contract names these rows word for word and says both apps must show the same
 * ones, so they live here, next to the checks, and are unit-tested against the contract's wording.
 *
 * Android blocks screenshots on the viewer (FLAG_SECURE), so it never SENDS "screenshot" — but it receives the
 * flag from an iPhone viewer, where screenshots cannot be blocked, and must say the right thing about it.
 */
enum class ViewOnceFlag(val wire: String, val senderRow: String, val chatPreview: String) {
    /** A phone or camera was pointed at the screen (the room check). */
    CAMERA("camera", "Camera detected, your photo was closed", "Camera detected on view-once photo"),

    /** The viewer took a screenshot. */
    SCREENSHOT("screenshot", "Screenshot taken, your photo was closed", "Screenshot taken on view-once photo"),
    ;

    companion object {
        fun of(reason: String?): ViewOnceFlag? = entries.firstOrNull { it.wire == reason }

        /**
         * The red row in the sender's chat for whatever a server sent. No reason at all means a camera — the only
         * thing servers before 7.3 ever flagged. A reason this version of Hey does not know still says the photo
         * was closed: it must never claim a camera that was not seen.
         */
        fun senderRow(reason: String?): String {
            val r = reason?.trim().orEmpty()
            if (r.isEmpty()) return CAMERA.senderRow
            return of(r)?.senderRow ?: "Your view-once photo was closed"
        }

        /**
         * The chat list's one line for a flagged view-once message, or null when the photo was not destroyed
         * (then the ordinary "Photo · view once" / "Photo · opened" preview is right).
         */
        fun chatPreview(reason: String?): String? {
            val r = reason?.trim().orEmpty()
            if (r.isEmpty()) return null
            return of(r)?.chatPreview ?: "View-once photo closed"
        }
    }
}

/**
 * Why this phone cannot run the checks at all, so a view-once photo cannot be opened on it. This is NOT a failed
 * check — the viewer never got as far as a frame — so:
 *  • the sender is told nothing ([flagReason] is always null): it is not a camera detection;
 *  • the message is left UNOPENED ([marksOpened] is always false), so the same photo can still be opened on a
 *    phone that works. Covering or refusing a camera therefore gets a viewer nowhere: it cannot be used to deny
 *    delivery, and it cannot be used to open a photo unchecked.
 */
enum class ViewOnceBlock(val title: String, val message: String) {
    NO_PERMISSION(
        "Camera needed",
        "The sender chose view once. Hey has to see, on this phone, that it is you looking and that no other " +
            "camera is pointed at the screen, so the photo opens only with the camera on.",
    ),
    NO_CAMERA(
        "Camera unavailable",
        "Hey can't use the front camera on this phone, so it can't check the room. The photo stays unopened: " +
            "open it on a phone with a working front camera.",
    ),
    NO_MODEL(
        "Can't check on this phone",
        "The on-device check couldn't start on this phone, so the photo can't be opened here. It stays unopened " +
            "and the sender has not been told anything. Open it on another phone.",
    ),
    ;

    /** Never anything: a phone that can't check is not a camera pointed at the screen. */
    val flagReason: String? get() = null

    /** Never: the photo was not seen, so it is still there to be opened somewhere else. */
    val marksOpened: Boolean get() = false
}

/**
 * What the viewer does with one analysed frame.
 * [show] draw the photo now; [close] destroy it and leave at once; [fail] the words for what went wrong;
 * [runModel] (only from [ViewOnceGate.darkFrame]) the frame is bright enough — run the detector on it.
 */
data class Verdict(
    val show: Boolean = false,
    val close: Boolean = false,
    val fail: ViewOnceFail? = null,
    val runModel: Boolean = false,
)

object ViewOnceChecks {
    /** Below this mean luma (0–255) the room is too dark to show the photo. */
    const val DARK_LUMA = 55.0

    /** A face box must be at least this fraction of the frame's height ("too far away" = not showing your face). */
    const val FACE_MIN_HEIGHT = 0.18f

    /** At most this fraction of the face box's area may be cut off by the edges of the frame (≥ 80 % visible). */
    const val FACE_MAX_CLIPPED = 0.20f

    /** Bad frames in a row before darkness or a missing face closes the photo. A camera never waits. */
    const val BAD_FRAMES = 2

    /** The model's input, and the width asked of the analyser (4:3, so 320×240 comes back). */
    const val ANALYSIS = 320

    /**
     * Scratch for the Y plane, reused every frame: big enough for the 320×240 asked for AND for the 640×480
     * CameraX falls back to on a sensor that won't go smaller, so no frame has to allocate.
     */
    const val LUMA_SCRATCH = 640 * 480

    /** 7.3 §B: the red row the SENDER sees in the chat, word for word ([ViewOnceFlag.CAMERA]). */
    const val SENDER_ROW = "Camera detected, your photo was closed"

    /** Float slack, in box pixels: a limit hit exactly must not fall foul of rounding. */
    private const val SLACK = 0.01f

    /** Check 1. No model, no bitmap: [meanLuma] comes straight off the frame's Y plane ([FrameMath.meanLuma]). */
    fun tooDark(meanLuma: Double): Boolean = meanLuma < DARK_LUMA

    /** How much of [box]'s area falls outside a [frameW]×[frameH] frame, 0 (fully inside) to 1 (fully outside). */
    fun clippedFraction(box: FaceBox, frameW: Int, frameH: Int): Double {
        val total = box.w.toDouble() * box.h.toDouble()
        if (total <= 0.0) return 1.0
        val w = max(0f, min(box.right, frameW.toFloat()) - max(box.left, 0f)).toDouble()
        val h = max(0f, min(box.bottom, frameH.toFloat()) - max(box.top, 0f)).toDouble()
        return (1.0 - (w * h) / total).coerceIn(0.0, 1.0)
    }

    /**
     * Check 2: is at least 80 % of the viewer's face in the frame? (a) a face was found, (b) at most
     * [FACE_MAX_CLIPPED] of its box is cut off by any edge, (c) its height is at least [FACE_MIN_HEIGHT]
     * of the frame's.
     */
    fun faceVisible(box: FaceBox?, frameW: Int = ANALYSIS, frameH: Int = ANALYSIS): Boolean {
        val b = box ?: return false
        if (b.h + SLACK < FACE_MIN_HEIGHT * frameH) return false
        return clippedFraction(b, frameW, frameH) <= FACE_MAX_CLIPPED
    }

    /** Can this phone run the checks at all? Null = yes. Permission first: it is the one the viewer can fix. */
    fun blockedBy(granted: Boolean, cameraFailed: Boolean, modelMissing: Boolean): ViewOnceBlock? = when {
        !granted -> ViewOnceBlock.NO_PERMISSION
        cameraFailed -> ViewOnceBlock.NO_CAMERA
        modelMissing -> ViewOnceBlock.NO_MODEL
        else -> null
    }

    /**
     * May the photo be on screen this instant? Only when this phone can run the checks ([block] null), the last
     * analysed frame passed all three ([passing]), the photo has arrived and Hey is in front.
     *
     * There is deliberately NO "skip", no setting and no switch among these arguments. The SENDER chose view
     * once, so the recipient cannot turn the protection off for a photo they were sent — the 7.2 setting that
     * let them is gone (7.3 §A).
     */
    fun mayShow(block: ViewOnceBlock?, passing: Boolean, photoReady: Boolean, inForeground: Boolean): Boolean =
        block == null && passing && photoReady && inForeground

    /** Night 5 (B4): the longest the newest analysed frame may be old, in milliseconds, for its pass to count. */
    const val STALE_MS = 2_000L

    /**
     * Night 5 (B4, N5-B4-2): are the checks actually running right now? [passing] is only the verdict of the LAST
     * frame, and it used to stand for as long as no new frame arrived: after coming back from Home (the camera had
     * been stopped; the photo was drawn on the old verdict until the camera was up again), and for good when the app
     * beside Hey in split screen took the camera. A pass now counts only while a frame has been analysed
     * ([lastFrameAtMs] > 0; the viewer sets it back to 0 each time Hey returns to the front) no longer than
     * [STALE_MS] ago. Both times are SystemClock.elapsedRealtime(). The screen's own tick ([nowMs]) can be a little
     * older than the newest frame, which is fresh all the same.
     */
    fun checksLive(lastFrameAtMs: Long, nowMs: Long): Boolean =
        lastFrameAtMs > 0L && nowMs - lastFrameAtMs <= STALE_MS

    /** [mayShow], and the pass behind it is fresh ([checksLive]). This is the rule the viewer draws the photo by. */
    fun mayShowNow(
        block: ViewOnceBlock?, passing: Boolean, photoReady: Boolean, inForeground: Boolean,
        lastFrameAtMs: Long, nowMs: Long,
    ): Boolean = mayShow(block, passing, photoReady, inForeground) && checksLive(lastFrameAtMs, nowMs)
}

/**
 * The three checks with their debounce, one frame at a time. Not thread-safe: feed it from the one analysis
 * thread (CameraX's single-thread executor, one frame in flight).
 *
 * Use it in two steps so a dark frame never pays for inference:
 * ```
 * val d = gate.darkFrame(FrameMath.meanLuma(luma))   // ~0.1 ms
 * if (!d.runModel) return d                          // too dark: no bitmap, no model
 * val r = detector.detect(image)                     // the one inference
 * return gate.modelFrame(r.phoneSeen, r.faceBox)
 * ```
 */
class ViewOnceGate(private val badFrames: Int = ViewOnceChecks.BAD_FRAMES) {

    /** Dark frames in a row. */
    var darkRun = 0
        private set

    /** Frames in a row without a face that is visible enough. */
    var faceRun = 0
        private set

    fun reset() {
        darkRun = 0
        faceRun = 0
    }

    /** Check 1, from the Y plane alone. [Verdict.runModel] = bright enough, go on to [modelFrame]. */
    fun darkFrame(meanLuma: Double): Verdict {
        if (!ViewOnceChecks.tooDark(meanLuma)) {
            darkRun = 0
            return Verdict(runModel = true)
        }
        darkRun++
        return Verdict(close = darkRun >= badFrames, fail = ViewOnceFail.DARK)
    }

    /**
     * Checks 2 and 3, from the one inference this frame already paid for. A camera is answered first: both come
     * from the same model run, so there is nothing cheaper about the face, and a camera must never be held back
     * by a frame of debounce it does not have.
     */
    fun modelFrame(
        phoneSeen: Boolean,
        face: FaceBox?,
        frameW: Int = ViewOnceChecks.ANALYSIS,
        frameH: Int = ViewOnceChecks.ANALYSIS,
    ): Verdict {
        if (phoneSeen) return Verdict(close = true, fail = ViewOnceFail.CAMERA)
        if (!ViewOnceChecks.faceVisible(face, frameW, frameH)) {
            faceRun++
            return Verdict(close = faceRun >= badFrames, fail = ViewOnceFail.FACE)
        }
        faceRun = 0
        return Verdict(show = true)
    }

    /** Both steps in one call: for the tests, and for the demo switch when the model isn't on this phone. */
    fun feed(
        meanLuma: Double,
        phoneSeen: Boolean,
        face: FaceBox?,
        frameW: Int = ViewOnceChecks.ANALYSIS,
        frameH: Int = ViewOnceChecks.ANALYSIS,
    ): Verdict {
        val dark = darkFrame(meanLuma)
        return if (!dark.runModel) dark else modelFrame(phoneSeen, face, frameW, frameH)
    }
}
