package co.peacehaven.hey

import co.peacehaven.hey.security.LockEdit
import co.peacehaven.hey.security.LockStore
import co.peacehaven.hey.security.PinVault
import co.peacehaven.hey.security.SessionVault
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Night 3 (SEC3): the app-lock PIN's hash and miss counter move into the Keystore-backed store, an existing PIN is
 * moved over, and a store that can no longer be read keeps Hey LOCKED (security/PinVault.kt). The session token moves
 * into an encrypted store of its own (security/SessionVault.kt).
 */
class PinVaultTest {

    /** A SharedPreferences stand-in. [failWrites]: every commit fails (a full disk, a Keystore error). */
    class MemStore(var failWrites: Boolean = false) : LockStore {
        val map = HashMap<String, Any>()
        override fun getString(key: String) = map[key] as? String
        override fun getInt(key: String, default: Int) = map[key] as? Int ?: default
        override fun getLong(key: String, default: Long) = map[key] as? Long ?: default
        override fun getBoolean(key: String, default: Boolean) = map[key] as? Boolean ?: default
        override fun contains(key: String) = key in map
        override fun edit(block: LockEdit.() -> Unit): Boolean {
            val copy = HashMap(map)
            val e = object : LockEdit {
                override fun putString(key: String, value: String) { copy[key] = value }
                override fun putInt(key: String, value: Int) { copy[key] = value }
                override fun putLong(key: String, value: Long) { copy[key] = value }
                override fun putBoolean(key: String, value: Boolean) { copy[key] = value }
                override fun remove(key: String) { copy.remove(key) }
            }
            e.block()
            if (failWrites) return false
            map.clear(); map.putAll(copy)
            return true
        }
    }

    private var seed = 1
    private val random: (Int) -> ByteArray = { n -> ByteArray(n) { (seed++ and 0xff).toByte() } }
    private val t = 1_700_000_000_000L
    private val e = 50_000L

    /** What an earlier version left in the plain "hey.lock" file for PIN [pin], with [failed] misses. */
    private fun legacyPlain(pin: String, failed: Int = 0): MemStore {
        val salt = ByteArray(16) { 7 }
        return MemStore().apply {
            map["salt"] = PinVault.hex(salt)
            map["hash"] = PinVault.hex(PinVault.hash(pin, salt))
            map["failed"] = failed
            if (failed > 0) { map["failedAt"] = t; map["failedAtElapsed"] = e }
            map["biometrics"] = true
            map["lockAfter"] = 60
        }
    }

    @Test
    fun `a new PIN goes into the encrypted store - the plain file keeps only a marker`() {
        val secure = MemStore(); val plain = MemStore()
        val v = PinVault(secure, plain, random)
        assertFalse(v.hasPin)
        assertTrue(v.setPin("2468"))
        assertTrue(v.hasPin)
        assertTrue(secure.contains("hash")); assertTrue(secure.contains("salt"))
        for (k in PinVault.LEGACY_KEYS) assertFalse("plain must not hold $k", plain.contains(k))
        assertEquals(true, plain.map[PinVault.PIN_SET])
        assertTrue(v.checkPin("2468", t, e))
        assertFalse(v.checkPin("1357", t, e))
    }

    @Test
    fun `an existing PIN is moved over on first start and erased from the plain file`() {
        val secure = MemStore(); val plain = legacyPlain("8642", failed = 4)
        val v = PinVault(secure, plain, random)
        for (k in PinVault.LEGACY_KEYS) assertFalse("plain still holds $k", plain.contains(k))
        assertEquals(true, plain.map["biometrics"]) // the settings that are not secret stay where they were
        assertEquals(60, plain.map["lockAfter"])
        assertEquals(4, v.failedAttempts) // the miss count and its pause come along: no free reset by upgrading
        assertTrue(v.cooldownRemainingMs(t + 1_000, e + 1_000) > 0)
        assertTrue(v.checkPin("8642", t + 10_000, e + 10_000))
        assertFalse(v.storeLost)
    }

    @Test
    fun `a failed write to the encrypted store keeps the old PIN where it was`() {
        val secure = MemStore(failWrites = true); val plain = legacyPlain("1111")
        val v = PinVault(secure, plain, random)
        assertTrue(plain.contains("hash"))
        assertTrue(v.checkPin("1111", t, e))
    }

    @Test
    fun `an unreadable encrypted store keeps Hey locked - fail closed`() {
        // A PIN was chosen with the Keystore working; on a later start the encrypted store can't be opened (null).
        val plain = MemStore()
        PinVault(MemStore(), plain, random).setPin("2468")
        val v = PinVault(null, plain, random)
        assertTrue("still a PIN-locked phone", v.hasPin)
        assertTrue(v.storeLost)
        assertFalse(v.checkPin("2468", t, e))
        assertFalse(v.checkPin("0000", t, e))
    }

    @Test
    fun `deleting the encrypted file does not remove the lock`() {
        val secure = MemStore(); val plain = MemStore()
        PinVault(secure, plain, random).setPin("2468")
        secure.map.clear() // the file deleted, or a Keystore that silently made a new key and reads nothing
        val v = PinVault(secure, plain, random)
        assertTrue(v.hasPin)
        assertTrue(v.storeLost)
        assertFalse(v.checkPin("2468", t, e))
    }

    @Test
    fun `no Keystore on this phone at all - the PIN still works, from the plain store`() {
        val plain = MemStore()
        val v = PinVault(null, plain, random)
        assertTrue(v.setPin("97531"))
        assertTrue(v.hasPin)
        assertFalse(v.storeLost)
        assertTrue(v.checkPin("97531", t, e))
    }

    @Test
    fun `the miss count lives in the encrypted store and survives a restart`() {
        val secure = MemStore(); val plain = MemStore()
        PinVault(secure, plain, random).setPin("2468")
        val v1 = PinVault(secure, plain, random)
        repeat(3) { v1.checkPin("0000", t, e) }
        assertFalse(plain.contains("failed"))
        assertEquals(3, secure.map["failed"])
        val v2 = PinVault(secure, plain, random) // the app was killed and opened again
        assertEquals(3, v2.failedAttempts)
        assertFalse("refused during the pause", v2.checkPin("2468", t + 1_000, e + 1_000))
        assertTrue(v2.checkPin("2468", t + 3_000, e + 3_000))
        assertEquals(0, v2.failedAttempts)
    }

    @Test
    fun `changing the PIN clears the misses and the old PIN stops working`() {
        val secure = MemStore(); val plain = MemStore()
        val v = PinVault(secure, plain, random)
        v.setPin("2468"); v.checkPin("0000", t, e)
        v.setPin("1357")
        assertEquals(0, v.failedAttempts)
        assertFalse(v.checkPin("2468", t, e))
        assertTrue(v.checkPin("1357", t, e))
    }

    @Test
    fun `a damaged hash is a wrong PIN, not a crash`() {
        val secure = MemStore(); val plain = MemStore()
        PinVault(secure, plain, random).setPin("2468")
        secure.map["hash"] = "zz"
        assertFalse(PinVault(secure, plain, random).checkPin("2468", t, e))
        assertNull(PinVault.unhex("abc"))
    }

    // ---- the session token (security/SessionVault.kt) ---------------------------------------------------------------

    @Test
    fun `an existing token is moved out of the plain file on first read`() {
        val secure = MemStore(); val plain = MemStore().apply { map["token"] = "hey.token.abc"; map["server"] = "https://x" }
        assertEquals("hey.token.abc", SessionVault(secure, plain).read())
        assertFalse("the plain file must not keep the token", plain.contains("token"))
        assertEquals("https://x", plain.map["server"])
        assertEquals("hey.token.abc", SessionVault(secure, plain).read()) // next start: from the encrypted store
    }

    @Test
    fun `a new token goes only into the encrypted store, and sign-out clears both`() {
        val secure = MemStore(); val plain = MemStore()
        val v = SessionVault(secure, plain)
        v.write("t1")
        assertFalse(plain.contains("token"))
        assertEquals("t1", v.read())
        v.clear()
        assertNull(v.read())
        assertFalse(secure.contains("token"))
    }

    @Test
    fun `no Keystore - the token still works from the plain file`() {
        val plain = MemStore()
        val v = SessionVault(null, plain)
        v.write("t2")
        assertEquals("t2", plain.map["token"])
        assertEquals("t2", v.read())
        val failing = SessionVault(MemStore(failWrites = true), plain)
        failing.write("t3")
        assertEquals("a failed encrypted write keeps the token where it can be read", "t3", failing.read())
    }

    @Test
    fun `an unreadable encrypted store means signed out, not a crash`() {
        val v = SessionVault(MemStore(), MemStore())
        assertNull(v.read())
    }
}
