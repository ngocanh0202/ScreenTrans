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
        for (part in listOf("1,35 GB", "1,5 GB RAM", "chậm hơn", "giữ app mở")) assertTrue(part in text, part)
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

    private val ready = TranslatorSetup(installed = setOf("opus", "opus-ja"), defaultModel = "opus",
        last = mapOf(LastTranslators.MARIAN to ("local" to "opus-ja")), helpers = mapOf(HyMt.PROVIDER to ""))

    @Test
    fun `the picker says what Live uses only while the game uses it`() {
        fun note(s: TranslatorSetup, choice: Pair<String, String>) = s.picker("g", TranslatorCatalog.build(emptyList(), emptyList(),
            listOf(OnlineProvider("gemini", "Gemini", false, false, false)), emptyMap(), emptySet(), choice), choice).note
        assertEquals(HyMt.liveNote("opus-ja"), note(ready, HyMt.PROVIDER to ""))
        assertEquals("", note(ready, "local" to ""))
        // Marian translates everything then, and the status says so
        assertEquals("", note(ready.copy(helpers = mapOf(HyMt.PROVIDER to NOT_DOWNLOADED)), HyMt.PROVIDER to ""))
    }

    @Test
    fun `its row can be downloaded, deleted when something of it is here`() {
        fun row(installed: Boolean, started: Boolean) = HyMt.row(installed, started).run { Triple(status, download, deletable) }
        assertEquals(Triple("missing", 1_348_432_160L, false), row(false, false))
        assertEquals(Triple("missing", 1_348_432_160L, true), row(false, true))
        assertEquals(Triple("installed", 0L, true), row(true, false))
    }

    @Test
    fun `why it cannot be used now`() {
        assertEquals("", HyMt.unusable("", installed = true))
        assertEquals(NOT_DOWNLOADED, HyMt.unusable("", installed = false))
        assertEquals("Máy này cần ít nhất 6 GB RAM", HyMt.unusable("Máy này cần ít nhất 6 GB RAM", installed = true))
    }

    @Test
    fun `a download is known by the key of its row`() {
        assertEquals("hy-mt3/", TranslatorCatalog.downloadKey(HyMt.PROVIDER))
        assertEquals("local/opus-ja", TranslatorCatalog.downloadKey("opus-ja"))
    }
}
