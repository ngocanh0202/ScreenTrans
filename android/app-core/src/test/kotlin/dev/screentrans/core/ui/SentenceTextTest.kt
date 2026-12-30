package dev.screentrans.core.ui

import dev.screentrans.core.history.HistoryEntry
import kotlin.test.Test
import kotlin.test.assertEquals

class SentenceTextTest {
    private fun entry(edited: Boolean = false, kind: String = "text") =
        HistoryEntry(1.0, "g", "The gate\nis  shut.", " Cổng đã\n đóng. ", edited = edited, kind = kind)

    @Test
    fun `texts are shown on one line`() {
        val shown = SentenceText.of(entry())
        assertEquals("The gate is shut.", shown.source)
        assertEquals("Cổng đã đóng.", shown.translation)
    }

    @Test
    fun `the tag names a subtitle first, then an edited sentence`() {
        assertEquals("", SentenceText.of(entry()).tag)
        assertEquals("Đã sửa", SentenceText.of(entry(edited = true)).tag)
        assertEquals("Phụ đề", SentenceText.of(entry(kind = "subtitle")).tag)
        assertEquals("Phụ đề", SentenceText.of(entry(edited = true, kind = "subtitle")).tag)
    }

    @Test
    fun `a screen reader hears the translation, the source and the tag`() {
        assertEquals("Cổng đã đóng. The gate is shut.", SentenceText.of(entry()).spoken)
        assertEquals("Cổng đã đóng. The gate is shut. Đã sửa", SentenceText.of(entry(edited = true)).spoken)
    }
}
