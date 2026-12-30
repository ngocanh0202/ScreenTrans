plugins {
    id("com.android.application")
    kotlin("android")
}

apply(from = rootProject.file("gradle/llama.gradle.kts"))  // fetchLlama; not in this folder: lint crashes on a second script

val ortVersion = "1.32.0" // keep equal to mt-core and models/requirements.txt

android {
    namespace = "dev.screentrans"
    compileSdk = 36

    defaultConfig {
        applicationId = "dev.screentrans"
        minSdk = 29
        targetSdk = 36
        // CI (build-android.yml) passes -PversionCode=<run_number> -PversionName=nightly-<sha7>
        versionCode = providers.gradleProperty("versionCode").orElse("1").get().toInt()
        versionName = providers.gradleProperty("versionName").orElse("0.1.0").get()
    }

    signingConfigs {
        create("release") {
            val path = System.getenv("ANDROID_KEYSTORE_PATH")
            if (path != null) {
                storeFile = file(path)
                storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
                keyAlias = System.getenv("ANDROID_KEY_ALIAS")
                keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            // Without the keystore secrets the release build is signed with the debug key.
            signingConfig = if (System.getenv("ANDROID_KEYSTORE_PATH") != null) signingConfigs.getByName("release")
            else signingConfigs.getByName("debug")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    packaging {
        // OpenCV (PaddleOCR) and other native AARs may each ship the C++ runtime
        jniLibs.pickFirsts += listOf("**/libc++_shared.so")
        // Hy-MT3's server is a program: it can only be started as a file, not from inside the APK
        jniLibs.useLegacyPackaging = true
        jniLibs.keepDebugSymbols += listOf("**/libllama*.so", "**/libggml*.so", "**/libmtmd.so")  // stripped already
    }

    androidResources {
        noCompress += listOf("onnx", "json", "txt", "yml")
    }

    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("generated/sharedAssets"))
    sourceSets["main"].jniLibs.srcDir(layout.buildDirectory.dir("generated/llamaLibs"))
}

kotlin {
    jvmToolchain(17)
}

// shared/glossary -> assets/glossary (the same files the Windows app uses)
val copySharedGlossary by tasks.registering(Copy::class) {
    from(rootProject.projectDir.parentFile.resolve("shared/glossary")) {
        include("*.json", "*.txt", "games/*.json")
    }
    into(layout.buildDirectory.dir("generated/sharedAssets/glossary"))
}
tasks.named("preBuild") { dependsOn(copySharedGlossary, "fetchLlama") }

dependencies {
    implementation(project(":mt-core"))
    implementation(project(":app-core"))
    // PaddleOCR SDK (exclude transitive ORT — we use our own ortVersion)
    implementation(project(":ppocr-sdk")) {
        exclude(group = "com.microsoft.onnxruntime")
    }
    implementation("com.microsoft.onnxruntime:onnxruntime-android:$ortVersion")
    implementation("com.google.code.gson:gson:2.11.0")
    implementation("com.google.mlkit:text-recognition:16.0.1")
    implementation("androidx.core:core:1.13.1")  // FileProvider: share the training JSONL files
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
}
