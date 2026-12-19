import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

/*
 * Release signing (PLAYSTORE.md). Put a `keystore.properties` NEXT TO settings.gradle.kts — never in git:
 *
 *   storeFile=C:/Users/you/hey-release.jks
 *   storePassword=…
 *   keyAlias=hey
 *   keyPassword=…
 *
 * With that file present, `./gradlew bundleRelease` produces an upload-signed .aab. Without it the release build
 * still runs but comes out UNSIGNED — which is the point: 7.3 signed release builds with the DEBUG key, and a
 * debug-signed artifact is rejected by Play (and, worse, is a build that looks shippable and isn't).
 */
val keystoreFile = rootProject.file("keystore.properties")
val keystoreProps = Properties().apply {
    if (keystoreFile.exists()) keystoreFile.inputStream().use { load(it) }
}
val hasReleaseKey = keystoreFile.exists() && keystoreProps.getProperty("storeFile") != null

/*
 * Push (FCM, 8.0 wave 3 — PLAYSTORE.md, "Push notifications (Firebase)"). NO google-services.json and NO
 * google-services plugin: four values, read from `local.properties` (git-ignored) or from a Gradle property — the
 * USER-level ~/.gradle/gradle.properties, or -P on the command line (CI). NOT this repo's gradle.properties: that
 * file is tracked and the repository is public. They become BuildConfig strings that notify/HeyPush.kt hands to Firebase:
 *
 *   hey.firebase.projectId=…
 *   hey.firebase.appId=1:…:android:…
 *   hey.firebase.apiKey=…
 *   hey.firebase.senderId=…
 *
 * Any missing → the fields are empty strings, the build is the same, and push is simply off in the app.
 */
val localProps = Properties().apply {
    val f = rootProject.file("local.properties")
    if (f.exists()) f.inputStream().use { load(it) }
}
fun firebaseValue(key: String): String =
    (localProps.getProperty(key) ?: providers.gradleProperty(key).orNull ?: "").trim()
fun buildConfigString(value: String): String = "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

android {
    namespace = "co.peacehaven.hey"
    compileSdk = 36

    defaultConfig {
        applicationId = "co.peacehaven.hey"
        minSdk = 26
        targetSdk = 36
        versionCode = 18
        versionName = "8.0"
        vectorDrawables.useSupportLibrary = true
        // Runs app/src/androidTest — `./gradlew connectedAndroidTest`, or the green arrow in Android Studio.
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        // Push: empty unless the owner provided the values (see the note above `android {`).
        buildConfigField("String", "FIREBASE_PROJECT_ID", buildConfigString(firebaseValue("hey.firebase.projectId")))
        buildConfigField("String", "FIREBASE_APP_ID", buildConfigString(firebaseValue("hey.firebase.appId")))
        buildConfigField("String", "FIREBASE_API_KEY", buildConfigString(firebaseValue("hey.firebase.apiKey")))
        buildConfigField("String", "FIREBASE_SENDER_ID", buildConfigString(firebaseValue("hey.firebase.senderId")))
        // 8.1: the Hey server this build talks to, as iOS does with HEY_SERVER_URL. Set `hey.serverUrl=https://…` in
        // local.properties, or pass -Phey.serverUrl=… (CI passes the HEY_SERVER_URL secret). With it set, a new user
        // never sees a "Server address" box — nobody installing a messenger from Play knows what one is. Empty
        // (the default) keeps the old behaviour: the address is typed on the welcome screen.
        buildConfigField("String", "SERVER_URL", buildConfigString(firebaseValue("hey.serverUrl")))
    }

    signingConfigs {
        // Created only when the key is actually there, so a checkout without keystore.properties has no
        // half-filled signing config for Gradle to complain about.
        if (hasReleaseKey) {
            create("release") {
                storeFile = file(keystoreProps.getProperty("storeFile"))
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias")
                keyPassword = keystoreProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            // R8 is OFF on purpose. app/proguard-rules.pro is complete and ready (JNA, libsodium, ONNX Runtime,
            // WebRTC, OkHttp, kotlinx.serialization), but this app loads native code through JNA by reflection and
            // an R8 mistake there fails at RUN time, not build time. Turn it on only with a device in your hand:
            // set both flags true, `./gradlew bundleRelease`, install the .aab through Play internal testing, then
            // sign in, send a photo, make a call and open a view-once photo before you promote it (PLAYSTORE.md).
            isMinifyEnabled = false
            isShrinkResources = false
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            isDebuggable = false
            if (hasReleaseKey) signingConfig = signingConfigs.getByName("release")
        }
    }

    /*
     * src/sharedTest holds the protocol-vector assertions (ProtocolVectorChecks) and the vectors file, compiled
     * into BOTH test source sets. The JVM test runs them against lazysodium-java; the instrumented test runs the
     * same assertions against the libsodium.so that ships in the APK. One copy, so the two can never drift.
     * The vectors are a Java resource for the JVM run and additionally an asset for the device run.
     */
    sourceSets {
        getByName("test") {
            java.srcDir("src/sharedTest/java")
            resources.srcDir("src/sharedTest/resources")
        }
        getByName("androidTest") {
            java.srcDir("src/sharedTest/java")
            resources.srcDir("src/sharedTest/resources")
            assets.srcDir("src/sharedTest/resources")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    buildFeatures {
        compose = true
        // BuildConfig is off by default in AGP 8: HeyViewModel's debug-only crypto self-check reads BuildConfig.DEBUG.
        buildConfig = true
    }
    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
        /*
         * 16 KB page size (PLAYSTORE.md). The .so files must go into the APK UNCOMPRESSED and page-aligned, or
         * the alignment the upgraded libraries provide is undone at packaging time and Play's check fails anyway.
         * false is already the AGP 8 default for a release bundle; it is pinned here because it is load-bearing
         * and silently reversible by a stray `true`.
         */
        jniLibs { useLegacyPackaging = false }
    }
    // The phone-detection model is read as-is from assets (no compression), so loading it is fast.
    androidResources { noCompress += "onnx" }
}

// The unit tests run on the computer's JVM: they get lazysodium-java instead of the Android build (both declare the
// same com.goterl.lazysodium classes, so only one of them may be on a test classpath).
/*
 * The JVM unit tests get lazysodium-JAVA; the app and the instrumented tests get lazysodium-ANDROID. Both declare
 * the same `com.goterl.lazysodium` classes, so only one of them may be on any one classpath.
 *
 * 8.0 made this load-bearing rather than tidy: lazysodium-android 5.2.0 is compiled to **Java 21 bytecode**
 * (class major 65, where 5.1.0 was 52). On the app's own classpath that is fine — AGP 8.9's D8 reads class 65 and
 * the owner's Gradle JDK is 21 — but a JVM unit test running on anything older would fail to load the class with
 * an UnsupportedClassVersionError. Keeping it off the unit-test classpath entirely means `./gradlew test` neither
 * knows nor cares what bytecode version the Android artifact is built to.
 *
 * Only *UnitTest* configurations are filtered. `androidTest` configurations must KEEP lazysodium-android — testing
 * the shipped .so is the entire purpose of HeyProtocolAndroidTest ("AndroidTest" does not contain "UnitTest", so
 * the match below leaves them alone; do not loosen it to `contains("Test")`).
 */
configurations.configureEach {
    if (name.contains("UnitTest")) exclude(group = "com.goterl", module = "lazysodium-android")
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.viewmodel.compose)
    implementation(libs.androidx.activity.compose)
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.material.icons)
    implementation(libs.androidx.camera.core)
    implementation(libs.androidx.camera.camera2)
    implementation(libs.androidx.camera.lifecycle)
    implementation(libs.androidx.camera.view)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.okhttp)
    implementation(libs.androidx.biometric)
    implementation(libs.androidx.fragment)
    implementation(libs.androidx.exifinterface)
    implementation(libs.zxing.core)
    implementation(libs.stream.webrtc)
    implementation(libs.onnxruntime.android)
    // End-to-end encryption: libsodium (Android build: the aar + JNA's aar, as lazysodium-android documents)
    implementation(variantOf(libs.lazysodium.android) { artifactType("aar") })
    implementation(variantOf(libs.jna) { artifactType("aar") })
    implementation(libs.androidx.security.crypto)
    // Push (FCM): the messaging library only, through the Firebase BoM. No google-services plugin (see above).
    implementation(platform(libs.firebase.bom))
    implementation(libs.firebase.messaging)
    // ./gradlew test: HeyProtocolTest drives ProtocolVectorChecks with the DESKTOP libsodium build
    testImplementation(libs.junit)
    testImplementation(libs.lazysodium.java)
    testImplementation(libs.jna)
    // ./gradlew connectedAndroidTest: HeyProtocolAndroidTest drives the SAME checks against the libsodium.so that
    // ships in the APK — the only test that can see a broken lazysodium-android or JNA upgrade (PLAYSTORE.md).
    androidTestImplementation(libs.junit)
    androidTestImplementation(libs.androidx.test.runner)
    androidTestImplementation(libs.androidx.test.ext.junit)
    debugImplementation(libs.androidx.compose.ui.tooling)
}
