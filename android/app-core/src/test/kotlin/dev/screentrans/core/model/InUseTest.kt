package dev.screentrans.core.model

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

class InUseTest {
    @Test
    fun `reported reason only when the engine used something else`() {
        val fell = mapOf("PaddleOCR" to ("ML Kit" to "PaddleOCR lỗi"))
        assertEquals("PaddleOCR lỗi", InUse.reason("PaddleOCR", "ML Kit", fell))
        assertNull(InUse.reason("PaddleOCR", "PaddleOCR", fell))  // it works again
        assertNull(InUse.reason("ML Kit", "ML Kit", fell))        // chose that one itself
        assertNull(InUse.reason("PaddleOCR", "Tesseract", fell))  // an older fallback to another engine
    }

    @Test
    fun `line text`() {
        assertEquals("Đang dùng: ML Kit", InUse.line("ML Kit", null))
        assertEquals("Đang dùng: ML Kit — PaddleOCR lỗi", InUse.line("ML Kit", "PaddleOCR lỗi"))
    }
}
