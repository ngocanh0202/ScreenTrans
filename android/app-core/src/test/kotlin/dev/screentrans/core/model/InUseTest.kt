package dev.screentrans.core.model

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class InUseTest {
    private fun item(state: String, label: String = "opus-mt-en-ja") =
        CatalogItem("local", "opus-mt-en-ja", "offline", label, state, "")

    @Test
    fun `a ready choice is used as chosen`() {
        assertEquals("opus-mt-en-ja" to null, InUse.resolve(item("installed"), "opus-mt-en-ja", "opus-mt"))
    }

    @Test
    fun `a model not downloaded yet falls back to the default and says why`() {
        assertEquals("opus-mt" to "opus-mt-en-ja chưa tải xong", InUse.resolve(item("missing"), "opus-mt-en-ja", "opus-mt"))
        assertEquals("opus-mt" to "opus-mt-en-ja chưa tải xong", InUse.resolve(item("downloading"), "opus-mt-en-ja", "opus-mt"))
        assertEquals("opus-mt" to "opus-mt-en-ja chưa tải xong", InUse.resolve(item("failed"), "opus-mt-en-ja", "opus-mt"))
    }

    @Test
    fun `a cloud translator without key or server falls back`() {
        val gemini = CatalogItem("gemini", "", "online", "Gemini", "no_key", "")
        assertEquals("opus-mt" to "Chưa có khóa API", InUse.resolve(gemini, "Gemini", "opus-mt"))
        val server = CatalogItem("kaggle", "", "online", "Custom server", "no_url", "")
        assertEquals("opus-mt" to "Chưa có địa chỉ server", InUse.resolve(server, "Custom server", "opus-mt"))
    }

    @Test
    fun `a translator this phone lacks falls back`() {
        assertEquals("opus-mt" to "Chỉ có trên Windows", InUse.resolve(null, "hy-mt", "opus-mt"))
    }

    @Test
    fun `reported reason only when the engine used something else`() {
        val fell = mapOf("Gemini" to ("opus-mt-en-vi" to "Chưa có khóa API"))
        assertEquals("Chưa có khóa API", InUse.reason("Gemini", "opus-mt-en-vi", fell))
        assertNull(InUse.reason("Gemini", "Gemini", fell))           // the key was added since
        assertNull(InUse.reason("opus-mt-en-vi", "opus-mt-en-vi", fell))  // chose the default itself
        assertNull(InUse.reason("Gemini", "opus-mt-en-ja", fell))    // an older fallback to another model
    }

    @Test
    fun `line text`() {
        assertEquals("Đang dùng: ML Kit", InUse.line("ML Kit", null))
        assertEquals("Đang dùng: ML Kit — PaddleOCR lỗi", InUse.line("ML Kit", "PaddleOCR lỗi"))
    }
}
