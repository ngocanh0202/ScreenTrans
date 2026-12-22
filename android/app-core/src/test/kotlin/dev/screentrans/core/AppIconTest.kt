package dev.screentrans.core

import org.junit.jupiter.api.Test
import java.io.File
import kotlin.test.assertTrue

/** :app is not built here (no Android SDK): its launcher icon resources are checked as files. */
class AppIconTest {
    private val res = File(System.getProperty("app.dir")).resolve("src/main/res")

    @Test
    fun `the launcher icon is the adaptive app icon`() {
        val manifest = File(System.getProperty("app.dir")).resolve("src/main/AndroidManifest.xml").readText()
        assertTrue("android:icon=\"@mipmap/ic_launcher\"" in manifest)
        assertTrue("android:roundIcon=\"@mipmap/ic_launcher_round\"" in manifest)
        for (name in listOf("ic_launcher", "ic_launcher_round")) {
            val icon = res.resolve("mipmap-anydpi/$name.xml").readText()
            assertTrue("<adaptive-icon" in icon, name)
            assertTrue("@color/ic_launcher_background" in icon, name)
            assertTrue("<foreground android:drawable=\"@drawable/ic_launcher_foreground\"" in icon, name)
            assertTrue("<monochrome android:drawable=\"@drawable/ic_launcher_foreground\"" in icon, name)  // themed icons
        }
        assertTrue("#FF9800" in res.resolve("drawable/ic_launcher_foreground.xml").readText())
        assertTrue("name=\"ic_launcher_background\">#121212<" in res.resolve("values/ic_launcher.xml").readText())
    }
}
