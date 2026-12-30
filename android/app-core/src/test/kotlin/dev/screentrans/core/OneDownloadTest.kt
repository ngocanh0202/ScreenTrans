package dev.screentrans.core

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Test
import java.io.IOException
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

@OptIn(ExperimentalCoroutinesApi::class)
class OneDownloadTest {
    private fun TestScope.downloads() = OneDownload(backgroundScope, StandardTestDispatcher(testScheduler))

    @Test
    fun `it goes on without the screen that started it, and the next one is shown what came of it`() = runTest {
        val all = downloads()
        val screen = TestScope(testScheduler)
        var ended = false
        screen.launch {
            all.start("st", "Đang tải ST", { "Không tải được: $it" }) { progress ->
                progress(1, 4)
                ended = true
                "Đã tải ST."
            }
            screen.cancel()  // turned
        }
        runCurrent()
        assertTrue(ended)
        assertEquals(OneDownload.State("st", false, 25, "Đã tải ST."), all.state.value)
    }

    @Test
    fun `one at a time, and everybody sees how far it is`() = runTest {
        val all = downloads()
        val seen = mutableListOf<OneDownload.State>()
        assertTrue(all.start("st", "Đang tải ST", { it }) { progress ->
            seen += all.state.value
            assertFalse(all.start("other", "Đang tải khác", { it }) { error("not started") })
            progress(1, 3)
            seen += all.state.value
            progress(0, 0)  // no size is known
            seen += all.state.value
            "xong"
        })
        assertTrue(all.state.value.running)  // before anything of it has run: a second tap finds it
        runCurrent()
        assertEquals(listOf("Đang tải ST…", "Đang tải ST: 33%", "Đang tải ST…"), seen.map { it.message })
        assertEquals(listOf(0, 33, 0), seen.map { it.percent })
        assertTrue(all.start("other", "Đang tải khác", { it }) { "xong" })
    }

    @Test
    fun `what failed is remembered until it is tried again`() = runTest {
        val all = downloads()
        all.start("a", "Đang tải A", { "Không tải được: $it" }) { throw IOException("mất mạng") }
        runCurrent()
        assertEquals("Không tải được: mất mạng", all.state.value.message)
        assertFalse(all.state.value.running)
        all.start("b", "Đang tải B", { it }) { "xong" }
        runCurrent()
        assertEquals(setOf("a"), all.state.value.failed)
        all.start("a", "Đang tải A", { it }) { "xong" }
        assertEquals(emptySet(), all.state.value.failed)
        runCurrent()
        assertEquals(emptySet(), all.state.value.failed)
    }

    @Test
    fun `a result is new until a page has shown it, one that goes on is not forgotten`() = runTest {
        val all = downloads()
        all.start("a", "Đang tải A", { it }) { "xong" }
        all.shown()
        assertFalse(all.state.value.shown)  // it is still running
        all.forget()
        assertEquals("Đang tải A…", all.state.value.message)
        runCurrent()
        assertFalse(all.state.value.shown)
        all.shown()
        assertTrue(all.state.value.shown)
        all.forget()
        assertEquals("", all.state.value.message)
    }
}
