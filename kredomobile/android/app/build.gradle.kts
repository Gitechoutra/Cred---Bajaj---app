plugins {
    id("com.android.application")
    // The Flutter Gradle Plugin must be applied after the Android and Kotlin Gradle plugins.
    id("dev.flutter.flutter-gradle-plugin")
}

android {
    namespace = "com.kredo.app"
    compileSdk = flutter.compileSdkVersion
    ndkVersion = flutter.ndkVersion

    buildFeatures { buildConfig = true }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    defaultConfig {
        applicationId = "com.kredo.app"
        minSdk = flutter.minSdkVersion
        targetSdk = flutter.targetSdkVersion
        versionCode = flutter.versionCode
        versionName = flutter.versionName
        // Lets testers send screenshots. Must be "false" in the published app.
        buildConfigField("boolean", "ALLOW_SCREENSHOTS", "true")
    }

    // Android's lint crashes on a plugin's comments under JDK 17 (List.removeLast needs 21). With JDK 21, remove this.
    lint { checkReleaseBuilds = false }

    // Phones only (ARM). The QR reader also ships PC-type libraries, which alone would make an emulator pick the wrong set.
    packaging { jniLibs.excludes += setOf("lib/x86/**", "lib/x86_64/**") }

    buildTypes {
        release {
            // Test builds use the public debug key. Sign with your own key before publishing.
            signingConfig = signingConfigs.getByName("debug")
            // Razorpay's checkout talks to its own page by name, so its code must not be renamed or removed.
            proguardFiles("proguard-rules.pro")
        }
    }
}

kotlin {
    compilerOptions {
        jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17
    }
}

dependencies {
    implementation("androidx.biometric:biometric:1.1.0")
}

flutter {
    source = "../.."
}
