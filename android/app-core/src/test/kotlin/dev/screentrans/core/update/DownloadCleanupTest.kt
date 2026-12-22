package dev.screentrans.core.update

import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** An update replaces the app: the downloaded APK (hundreds of MB) does not stay once it is installed or stale. */
class DownloadCleanupTest {
    @TempDir lateinit var dir: File

    @Test
    fun `a fresh start removes every earlier download`() {
        val update = File(dir, "update").apply { mkdirs() }
        File(update, "ScreenTrans-android.apk").writeText("installed already")
        File(update, "ScreenTrans-android.apk.part").writeText("cut off")
        cleanupDownloads(update, keep = null)
        assertEquals(emptyList(), update.listFiles()!!.toList())
    }

    @Test
    fun `the apk waiting for the installer stays`() {
        val update = File(dir, "update").apply { mkdirs() }
        val waiting = File(update, "ScreenTrans-android.apk").apply { writeText("verified, not installed yet") }
        val stale = File(update, "old.apk").apply { writeText("x") }
        cleanupDownloads(update, keep = waiting)
        assertTrue(waiting.exists())
        assertFalse(stale.exists())
    }

    @Test
    fun `no download folder is fine`() {
        cleanupDownloads(File(dir, "missing"), keep = null)
    }
}
