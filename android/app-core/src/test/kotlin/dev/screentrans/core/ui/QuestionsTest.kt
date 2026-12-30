package dev.screentrans.core.ui

import org.junit.jupiter.api.Test
import screentrans.text.TermEdit
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertTrue

/** Every question before a deletion says what goes and what stays. */
class QuestionsTest {
    @Test
    fun `history of one game or of all`() {
        val one = Questions.clearHistory("Lantern Road")
        assertEquals("Xóa lịch sử của Lantern Road?", one.title)
        assertEquals("Xóa lịch sử của mọi game?", Questions.clearHistory(null).title)
        for (stays in listOf("Thuật ngữ", "câu bạn đã sửa", "translations.jsonl", "corrections.jsonl")) assertTrue(stays in one.text, stays)
        assertTrue("Không lấy lại được" in one.text)
        assertTrue("bản dịch app nhớ để dùng lại, của mọi game, cũng bị xóa" in one.text)
    }

    @Test
    fun `a model tells which games lose it`() {
        val free = Questions.deleteModel("ST", emptyList(), isDefault = false, listed = true)
        assertEquals("Xóa ST khỏi máy này?", free.title)
        assertFalse("Đang dùng" in free.text)
        assertTrue("tải lại" in free.text)
        val used = Questions.deleteModel("ST", listOf("Lantern Road", "Salt Harbour"), isDefault = true, listed = false)
        assertTrue("Đang dùng cho: Lantern Road, Salt Harbour. Các game này sẽ dùng model đi kèm app." in used.text, used.text)
        assertFalse("sẽ dùng model mặc định" in used.text)  // that is the one that goes
        val other = Questions.deleteModel("ST", listOf("Lantern Road"), isDefault = false, listed = true)
        assertTrue("Các game này sẽ dùng model mặc định." in other.text)
        assertTrue("model đi kèm app" in used.text)
        val named = Questions.deleteModel("Hy", listOf("Lantern Road"), isDefault = false, listed = true, instead = "opus-ja")
        assertTrue("Các game này sẽ dùng model opus-ja." in named.text)
        assertTrue("có thể không tải lại được" in used.text)
    }

    @Test
    fun `keys, subtitles and a restore`() {
        assertTrue("Gemini" in Questions.deleteKey("Gemini").title && "vẫn còn" in Questions.deleteKey("Gemini").text)
        assertTrue("model đã tải" in Questions.deleteToken.text)
        assertEquals("Bỏ phụ đề của Lantern Road?", Questions.removeSubtitles("Lantern Road").title)
        for (part in listOf("lịch sử", "thuật ngữ", "khóa API", "phụ đề", "game không có trong file", "ngay khi bạn chọn file")) {
            assertTrue(part in Questions.restore.text, part)
        }
    }

    @Test
    fun `a term without its English cannot be saved, an empty row is nothing`() {
        fun row(source: String, target: String?) = TermEdit.Row(source, target)
        assertTrue(hasUnfinishedTerm(listOf(row("Mill", "cối xay"), row(" ", "Bến cảng"))))
        assertFalse(hasUnfinishedTerm(listOf(row("Mill", null), row("", ""), row(" ", null))))
    }
}
