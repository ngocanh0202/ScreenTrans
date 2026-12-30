package dev.screentrans.core.update

import org.junit.jupiter.api.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class UpdateFlowTest {
    private val info = UpdateInfo("a".repeat(40), "ScreenTrans-android.apk", "https://dl/apk", 100, null)

    @Test
    fun `idle to available to downloading to ready`() {
        val f = UpdateFlow()
        assertEquals("idle", f.phase)
        assertFalse(f.canInstall)
        f.onFound(info)
        assertEquals("available", f.phase)
        assertFalse(f.canInstall)
        f.onProgress(50, 100)
        assertEquals("downloading", f.phase)
        assertEquals(50, f.percent)
        f.onDownloaded()
        assertEquals("ready", f.phase)
        assertTrue(f.canInstall)
    }

    @Test
    fun `each version is asked about once, for the whole process`() {
        val f = UpdateFlow()
        assertNull(f.toAsk(null))
        f.onFound(info)
        assertNull(f.toAsk(info.version))  // "Để sau"
        assertEquals(info, f.toAsk(null))
        f.asked()
        assertNull(f.toAsk(null))
        f.onFound(info)  // found again, by hand
        assertNull(f.toAsk(null))
        f.asked(answered = false)
        assertEquals(info, f.toAsk(null))
        f.asked()
        val newer = info.copy(version = "v9")
        f.onFound(newer)
        assertEquals(newer, f.toAsk(info.version))
        f.onProgress(1, 2)
        assertNull(f.toAsk(null))
    }

    @Test
    fun `download error can be retried and keeps the message`() {
        val f = UpdateFlow()
        f.onFound(info)
        f.onProgress(50, 100)
        f.onError("mất mạng")
        assertEquals("available", f.phase)  // can be tried again
        assertFalse(f.canInstall)
        assertEquals("mất mạng", f.error)
    }

    @Test
    fun `progress without a size is zero`() {
        val f = UpdateFlow()
        f.onProgress(10, 0)
        assertEquals(0, f.percent)
    }

    @Test
    fun `a new found clears the previous error`() {
        val f = UpdateFlow()
        f.onError("x")
        f.onFound(info)
        assertNull(f.error)
    }

    @Test
    fun `a check while it downloads changes nothing`() {
        val f = UpdateFlow()
        f.onFound(info)
        f.onProgress(50, 100)
        f.onFound(info.copy(version = "b".repeat(40)))  // the file on its way is the first one
        assertEquals(Triple("downloading", 50, info), Triple(f.phase, f.percent, f.info))
    }

    @Test
    fun `what is downloaded stays ready until a newer one is out`() {
        val f = UpdateFlow()
        f.onFound(info)
        f.onProgress(100, 100)
        f.onDownloaded()
        f.onFound(info)
        assertTrue(f.canInstall)
        f.onFound(info.copy(version = "b".repeat(40)))
        assertEquals("available", f.phase)
        assertFalse(f.canInstall)
    }
}
