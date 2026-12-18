package co.peacehaven.hey.voice

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import androidx.core.content.ContextCompat

/**
 * Records a voice note for a voice style (FEATURES-5.1 §2): raw 16 kHz mono PCM kept in memory only, never written to a
 * file. [stop] returns the samples; the caller applies [VoiceFx] and sends the processed WAV. The original is wiped.
 */
class MaskedRecorder(private val context: Context) {
    private var record: AudioRecord? = null
    private var thread: Thread? = null
    @Volatile private var running = false
    private val chunks = ArrayList<ShortArray>()
    private var total = 0
    private var startedAt = 0L

    /** Starts recording. False if the microphone isn't allowed or can't be opened. */
    @SuppressLint("MissingPermission")
    fun start(): Boolean {
        cancel()
        if (ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) return false
        return try {
            val min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            if (min <= 0) return false
            val r = AudioRecord(MediaRecorder.AudioSource.MIC, RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, maxOf(min, RATE / 5 * 2))
            if (r.state != AudioRecord.STATE_INITIALIZED) {
                r.release()
                return false
            }
            r.startRecording()
            record = r
            synchronized(chunks) { chunks.clear(); total = 0 }
            running = true
            startedAt = System.currentTimeMillis()
            thread = Thread({ loop(r) }, "hey-voice-mask").also { it.start() }
            true
        } catch (e: Exception) {
            cancel()
            false
        }
    }

    private fun loop(r: AudioRecord) {
        val buf = ShortArray(RATE / 10)
        while (running) {
            val n = try { r.read(buf, 0, buf.size) } catch (e: Exception) { -1 }
            if (n < 0) break
            if (n == 0) continue
            synchronized(chunks) {
                if (total + n > MAX_SAMPLES) { running = false; return }
                chunks.add(buf.copyOf(n))
                total += n
            }
        }
    }

    fun elapsedMs(): Long = if (record == null) 0 else System.currentTimeMillis() - startedAt

    /** True once the 10-minute cap was reached (recording stopped by itself). */
    val full: Boolean get() = synchronized(chunks) { total >= MAX_SAMPLES - RATE / 10 }

    /** Stops and returns the recording (16-bit mono at [RATE]) and its length in ms, or null if nothing was recorded. */
    fun stop(): Pair<ShortArray, Long>? {
        val r = record ?: return null
        finish(r)
        val pcm = synchronized(chunks) {
            val out = ShortArray(total)
            var o = 0
            for (c in chunks) { c.copyInto(out, o); o += c.size; c.fill(0) }
            chunks.clear()
            total = 0
            out
        }
        if (pcm.isEmpty()) return null
        return pcm to pcm.size * 1000L / RATE
    }

    /** Stops and throws the recording away. */
    fun cancel() {
        val r = record ?: return
        finish(r)
        synchronized(chunks) { chunks.forEach { it.fill(0) }; chunks.clear(); total = 0 }
    }

    private fun finish(r: AudioRecord) {
        running = false
        record = null
        runCatching { r.stop() }
        runCatching { thread?.join(500) }
        thread = null
        runCatching { r.release() }
    }

    companion object {
        const val RATE = 16_000
        /** 10 minutes. */
        const val MAX_SAMPLES = RATE * 600
    }
}
