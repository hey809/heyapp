package co.peacehaven.hey.media

/**
 * Night 2, SECURITY-AUDIT.md N2-M2 + N2-L5 — what a decrypted attachment is cached under, in memory and on disk.
 *
 * It was the server's `attachment_id`: a hostile server could point a new message at the id of a photo or voice note
 * this phone had already shown or sent, and the cache served THAT — no hash ever checked (§2.2's protection is the
 * hash sealed inside the message). The id also went raw into the file path (`File(dir, "$id-$name")`), so an id
 * like `../../shared_prefs/x` wrote decrypted bytes elsewhere in the app's sandbox.
 *
 * Now the key is derived from the SEALED `hash` and `key` of the file together (as iOS E2ee.fileCacheId): the server
 * cannot choose it, a message must know the file's key to hit its cache entry, and it is hex — it cannot leave the
 * cache folder.
 *
 * Plain Kotlin, unit-tested (app/src/test/java/co/peacehaven/hey/MediaKeyTest.kt, in run-unit.sh).
 */
object MediaKey {
    /**
     * The cache key for the attachment whose sealed hash and file key (base64url, from the opened message) are
     * [sealedHash] and [fileKey]; null when either is missing or unreadable (then nothing is cached).
     */
    fun of(sealedHash: String?, fileKey: String?): String? {
        val hash = unb64(sealedHash) ?: return null
        val key = unb64(fileKey) ?: return null
        if (hash.isEmpty() || key.isEmpty()) return null
        val d = java.security.MessageDigest.getInstance("SHA-256").digest(hash + key)
        return "f" + d.take(16).joinToString("") { "%02x".format(it) }
    }

    private fun unb64(s: String?): ByteArray? = s?.let {
        runCatching { java.util.Base64.getUrlDecoder().decode(it.trim().trimEnd('=')) }.getOrNull()
    }

    /** A file name from inside the sealed message, made safe for the cache folder. */
    fun safeName(name: String?): String = name.orEmpty().replace(Regex("[^A-Za-z0-9._ -]"), "_").replace("..", "_").ifBlank { "file" }.take(80)
}
