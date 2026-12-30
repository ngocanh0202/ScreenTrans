package dev.screentrans.core.model

import dev.screentrans.core.ui.Questions
import org.junit.jupiter.api.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class HyMtTest {
    private val arm = listOf("arm64-v8a", "armeabi-v7a")

    @Test
    fun `which phone can run it`() {
        assertEquals("", HyMt.unsupported(arm, 5_200_000_000, hasRuntime = true))
        assertEquals("Máy này cần ít nhất 6 GB RAM", HyMt.unsupported(arm, 5_199_999_999, hasRuntime = true))
        assertEquals("Máy này không chạy được Hy-MT3", HyMt.unsupported(listOf("x86_64"), 16_000_000_000, hasRuntime = true))
        assertEquals("Máy này không chạy được Hy-MT3", HyMt.unsupported(arm, 16_000_000_000, hasRuntime = false))
    }

    @Test
    fun `the published file`() {
        val file = HyMt.model.files.single()
        assertEquals(1_348_432_160, file.size)
        assertEquals("bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942", file.sha256)
        assertEquals("https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/main/Hy-MT3-1.8B-Q4_K_M.gguf", file.url)
        assertEquals("Tencent Hy-MT3-1.8B", providerName(HyMt.PROVIDER))
    }

    @Test
    fun `Live says which model it uses`() =
        assertEquals("Live dùng opus-vi, vì Hy-MT3 chưa đủ nhanh cho Live trên điện thoại.", HyMt.liveNote("opus-vi"))

    @Test
    fun `the download is asked for with what it costs`() {
        val text = Questions.downloadHyMt(metered = false).text
        for (part in listOf("1,35 GB", "1,5 GB RAM", "chậm hơn")) assertTrue(part in text, part)
        assertFalse("mạng di động" in text)
        assertTrue("mạng di động" in Questions.downloadHyMt(metered = true).text)
    }

    @Test
    fun `a phone that cannot run it sees why, in the list`() {
        val row = TranslatorCatalog.build(emptyList(), listOf(OfflineProvider("hy-mt3", "Hy", false, 5, "Máy này cần ít nhất 6 GB RAM")),
            emptyList(), emptyMap(), emptySet(), null).single()
        assertEquals("unsupported" to "Máy này cần ít nhất 6 GB RAM", row.state to row.status)
        assertFalse(row.ready)
    }
}
