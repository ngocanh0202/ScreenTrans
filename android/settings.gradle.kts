pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "screentrans"
include(":mt-core")
include(":text-core")
include(":app-core")
// The app and ppocr-sdk modules need the Android SDK; dev machines without it can still run :mt-core tests.
if (System.getenv("ANDROID_HOME") != null || System.getenv("ANDROID_SDK_ROOT") != null || file("local.properties").exists()) {
    include(":app")
    include(":ppocr-sdk")
}
