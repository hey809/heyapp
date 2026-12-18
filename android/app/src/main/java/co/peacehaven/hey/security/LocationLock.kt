package co.peacehaven.hey.security

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.SharedPreferences
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import androidx.core.content.ContextCompat
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume
import kotlin.math.asin
import kotlin.math.cos
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.sqrt

/**
 * Location lock (FEATURES-5.1 §8): a chat that opens only within [radiusM] metres of a place. Kept on this phone only.
 */
class PlaceLock(val lat: Double, val lng: Double, val radiusM: Int) {
    fun contains(lat2: Double, lng2: Double): Boolean = distanceM(lat, lng, lat2, lng2) <= radiusM

    companion object {
        /** Great-circle distance in metres (haversine). */
        fun distanceM(lat1: Double, lng1: Double, lat2: Double, lng2: Double): Double {
            val r = 6_371_000.0
            val dLat = Math.toRadians(lat2 - lat1)
            val dLng = Math.toRadians(lng2 - lng1)
            val a = sin(dLat / 2) * sin(dLat / 2) + cos(Math.toRadians(lat1)) * cos(Math.toRadians(lat2)) * sin(dLng / 2) * sin(dLng / 2)
            return 2 * r * asin(min(1.0, sqrt(a)))
        }
    }
}

/** The locks, in an EncryptedSharedPreferences file of their own (never sent to the server). Keys: "u:<user>" / "g:<group>". */
class PlaceLocks(context: Context) {
    private val prefs: SharedPreferences = open(context)

    fun all(): Map<String, PlaceLock> = prefs.all.mapNotNull { (k, v) -> (v as? String)?.let { parse(it) }?.let { k to it } }.toMap()

    fun put(key: String, lock: PlaceLock) {
        prefs.edit().putString(key, "${lock.lat},${lock.lng},${lock.radiusM}").apply()
    }

    fun remove(key: String) {
        prefs.edit().remove(key).apply()
    }

    /** Emergency wipe: every lock forgotten. */
    fun wipe() {
        prefs.edit().clear().commit()
    }

    private fun parse(s: String): PlaceLock? {
        val p = s.split(',')
        if (p.size != 3) return null
        val lat = p[0].toDoubleOrNull() ?: return null
        val lng = p[1].toDoubleOrNull() ?: return null
        val r = p[2].toIntOrNull() ?: return null
        return PlaceLock(lat, lng, r)
    }

    companion object {
        private const val FILE = "hey.places"

        private fun create(context: Context): SharedPreferences {
            val master = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
            return EncryptedSharedPreferences.create(
                context, FILE, master,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
        }

        private fun open(context: Context): SharedPreferences = try {
            create(context)
        } catch (e: Exception) {
            context.deleteSharedPreferences(FILE)
            create(context)
        }
    }
}

/** Where the phone is now, from the phone's own GPS / network providers (no Google Play services). */
class Locator(private val context: Context) {

    fun allowed(): Boolean =
        ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    /**
     * A fix no older than [maxAgeMs] (a recent one the phone already has, else a fresh one), or null when location is
     * off, not allowed, or nothing came within [timeoutMs]. Call on the main thread.
     */
    @SuppressLint("MissingPermission")
    suspend fun current(maxAgeMs: Long = 60_000L, timeoutMs: Long = 15_000L): Location? {
        if (!allowed()) return null
        val lm = context.getSystemService(Context.LOCATION_SERVICE) as? LocationManager ?: return null
        val providers = listOf(LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)
            .filter { runCatching { lm.isProviderEnabled(it) }.getOrDefault(false) }
        if (providers.isEmpty()) return null
        val now = System.currentTimeMillis()
        providers.mapNotNull { runCatching { lm.getLastKnownLocation(it) }.getOrNull() }
            .filter { now - it.time in 0..maxAgeMs }
            .minByOrNull { it.accuracy }
            ?.let { return it }
        return withTimeoutOrNull(timeoutMs) {
            suspendCancellableCoroutine<Location?> { cont ->
                val listener = object : LocationListener {
                    override fun onLocationChanged(location: Location) {
                        runCatching { lm.removeUpdates(this) }
                        if (cont.isActive) cont.resume(location)
                    }

                    // Before Android 11 these have no default body: leaving them out crashes when a provider changes.
                    @Deprecated("Deprecated in Android")
                    override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) = Unit
                    override fun onProviderEnabled(provider: String) = Unit
                    override fun onProviderDisabled(provider: String) = Unit
                }
                var asked = 0
                for (p in providers) {
                    if (runCatching { lm.requestLocationUpdates(p, 0L, 0f, listener, Looper.getMainLooper()) }.isSuccess) asked++
                }
                if (asked == 0 && cont.isActive) cont.resume(null)
                cont.invokeOnCancellation { runCatching { lm.removeUpdates(listener) } }
            }
        }
    }
}
