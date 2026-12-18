package co.peacehaven.hey

import org.junit.Assert.assertTrue

/**
 * Where the protocol vectors live, and the one rule that keeps the two runners honest.
 *
 * `app/src/sharedTest/resources/PROTOCOL-vectors.json` is the single copy inside this app. It is registered on the
 * `test` source set as a Java resource and on `androidTest` as both a resource and an asset
 * (app/build.gradle.kts), so each runner reads the same bytes the way its own environment can.
 *
 * The file is byte-identical to `hey-server/PROTOCOL-vectors.json` and
 * `hey-ios/HeyTests/Resources/PROTOCOL-vectors.json`, which is what makes a pass evidence of interop with the
 * server and the iPhone app rather than only of internal consistency. If you regenerate it, regenerate all three.
 */
object ProtocolVectors {

    const val FILE = "PROTOCOL-vectors.json"

    /**
     * Fails when a check in [ProtocolVectorChecks] has no @Test driving it in this runner.
     *
     * The point of the shared class is that every assertion runs on BOTH the JVM and a device. Adding a check and
     * forgetting to wire it into one of the two runners would quietly lose exactly the coverage the split exists
     * to provide — most likely on the instrumented side, which is the side that matters for a native-library
     * upgrade. So each runner asserts that it drives all of them.
     */
    fun assertRunnerCoversEveryCheck(checks: ProtocolVectorChecks, runnerMethodNames: List<String>) {
        val missing = checks.all().map { it.first }.filter { it !in runnerMethodNames }
        assertTrue(
            "these shared protocol checks have no @Test in this runner, so they never run here: $missing",
            missing.isEmpty(),
        )
    }
}
