# Hey — R8 / ProGuard rules for the release build.
#
# These are COMPLETE and ready, but `isMinifyEnabled` is false in app/build.gradle.kts: see the comment there and
# PLAYSTORE.md before turning R8 on. Everything below was written because the library in question is reached by
# reflection or JNI, where R8 cannot see the use and would strip or rename what is needed — and the failure then
# happens when a person uses the app, not when you build it.
#
# Libraries that ship their own consumer rules and therefore need nothing here: kotlinx.serialization (the compiler
# plugin's rules keep every @Serializable class and its generated serializer), OkHttp, AndroidX, Compose,
# androidx.security.crypto / Tink, CameraX.

# ---- libsodium through lazysodium + JNA (crypto/HeyCrypto.kt) ---------------------------------------------------
# Every call into libsodium goes through JNA, which maps Java method names and field layouts onto the native library
# by NAME at run time. Renaming any of it breaks end-to-end encryption, so nothing in these packages may be touched.
-keep class com.goterl.lazysodium.** { *; }
-keep interface com.goterl.lazysodium.** { *; }
-keep class com.sun.jna.** { *; }
-keep interface com.sun.jna.** { *; }
-keep class * implements com.sun.jna.Library { *; }
-keep class * extends com.sun.jna.Structure { *; }
-keep class * extends com.sun.jna.PointerType { *; }
-keepclassmembers class * extends com.sun.jna.Structure {
    public <fields>;
}
-dontwarn java.awt.**
-dontwarn com.sun.jna.**

# ---- ONNX Runtime (detect/PhoneDetector.kt — the view-once camera check) ------------------------------------------
# JNI: the native side looks up these classes and their fields by name.
-keep class ai.onnxruntime.** { *; }
-dontwarn ai.onnxruntime.**

# ---- WebRTC (calls/CallManager.kt) ---------------------------------------------------------------------------------
# The native library calls back into these classes (PeerConnection observers, video sinks) by name.
-keep class org.webrtc.** { *; }
-keep class io.getstream.webrtc.** { *; }
-dontwarn org.webrtc.**

# ---- ZXing (QR codes) -------------------------------------------------------------------------------------------
-dontwarn com.google.zxing.**

# ---- androidx.security.crypto → Tink (crypto/KeyStore.kt, security/LocationLock.kt) ----------------------------
# Tink references compile-time-only annotation classes that are not on the runtime classpath. AGP 8's R8 treats a
# missing class as a BUILD error ("Missing classes detected while running R8"), so without these the first
# `bundleRelease` with minify on stops there. Annotations only: nothing at run time reads them.
-dontwarn com.google.errorprone.annotations.**
-dontwarn javax.annotation.**

# ---- Kotlin / coroutines ----------------------------------------------------------------------------------------
-dontwarn kotlinx.coroutines.**
-keepclassmembers class kotlinx.coroutines.** { volatile <fields>; }

# ---- Hey's own wire models --------------------------------------------------------------------------------------
# The serialization plugin's own rules already cover these; this is belt and braces, because a renamed field would
# silently stop matching the server's JSON rather than fail to build.
-keep,includedescriptorclasses class co.peacehaven.hey.net.** { *; }
-keep,includedescriptorclasses class co.peacehaven.hey.crypto.Envelope { *; }
-keep,includedescriptorclasses class co.peacehaven.hey.crypto.Plain { *; }

# ---- Crash reports worth reading --------------------------------------------------------------------------------
# Line numbers in a Play Console stack trace (mapping.txt is uploaded with the bundle automatically).
-keepattributes SourceFile,LineNumberTable
-renamesourcefileattribute SourceFile
-keepattributes *Annotation*,Signature,InnerClasses,EnclosingMethod

# ---- Night 3 (SEC3): no debug logging in a minified release -------------------------------------------------------
# Hey logs no secrets today (checked: every Log call is a warning with a fixed text or an exception class name), but a
# future Log.d/Log.v of a token or a message would ship. With R8 on, these calls are removed from the release build.
# Warnings and errors stay: they are what a crash report needs.
-assumenosideeffects class android.util.Log {
    public static int v(...);
    public static int d(...);
}
