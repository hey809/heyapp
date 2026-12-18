package co.peacehaven.hey.net

/**
 * The server address, tidied up. Pure Kotlin so every rule here is unit-tested (Bugs80Test); [Api.cleanAddress] is
 * the name the rest of the app calls and it does nothing but delegate here.
 */
object HeyAddress {

    /**
     * Turns what the person typed into "https://host[:port]" (no path, no query, no trailing slash), or "" when
     * what they typed holds no host at all — a bare scheme ("https://"), a lone slash, or only spaces. Returning
     * "" for those matters: the sign-in screens test `clean(server).isEmpty()` to decide whether to say
     * "Enter the server address shown on the laptop" instead of trying to reach nothing.
     */
    fun clean(input: String): String {
        var s = input.trim().replace(" ", "")
        if (s.isEmpty()) return ""
        if (!s.startsWith("http://") && !s.startsWith("https://")) {
            // Anything else that carries a "://" (a scheme Hey doesn't speak, or "://host") is not an address.
            if (s.contains("://")) return ""
            // Bare IPs / localhost are usually plain http on the laptop; anything else goes through https.
            val host = s.substringBefore('/').substringBefore(':')
            if (host.isEmpty()) return ""
            val local = host == "localhost" || host.matches(Regex("\\d+\\.\\d+\\.\\d+\\.\\d+"))
            s = (if (local) "http://" else "https://") + s
        }
        val scheme = s.substringBefore("://")
        val rest = s.substringAfter("://").substringBefore('/').substringBefore('?')
        if (rest.isEmpty()) return ""
        return "$scheme://$rest"
    }

    /** Would this address be a plain, unencrypted connection? */
    fun isCleartext(address: String): Boolean = address.startsWith("http://", ignoreCase = true)

    /**
     * 8.0: the release build permits no cleartext at all (`res/xml/network_security_config.xml`), so an http://
     * address simply cannot connect there. Said in words, before the attempt, rather than left to surface as an
     * unexplained "Can't reach the server" — which is what the person would otherwise see, with nothing to do
     * about it.
     *
     * [cleartextAllowed] comes from the platform, not from a build flag: the app asks
     * `NetworkSecurityPolicy.getInstance().isCleartextTrafficPermitted`, so this answer always matches the
     * manifest the app was actually built with (debug allows it, release does not).
     *
     * An empty address is not this function's problem — the screens already say "Enter the server address".
     */
    fun cleartextProblem(address: String, cleartextAllowed: Boolean): String? =
        if (!cleartextAllowed && address.isNotEmpty() && isCleartext(address)) {
            "This build of Hey only connects over https. Use the https:// address shown on the laptop."
        } else {
            null
        }
}
