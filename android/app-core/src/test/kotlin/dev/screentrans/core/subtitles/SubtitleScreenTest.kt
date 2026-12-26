package dev.screentrans.core.subtitles

import org.junit.jupiter.api.Test
import screentrans.text.Kind
import screentrans.text.Paragraph
import kotlin.test.assertEquals
import kotlin.test.assertNull

class SubtitleScreenTest {
    private val index = SubtitleIndex(SubtitleFile("", "", "", listOf(SubtitleEntry(
        "The lighthouse keeper climbed the stairs every night.\n\nHe never missed a single evening, even in the storm.",
        "Người gác hải đăng leo cầu thang mỗi đêm.\n\nÔng chưa từng bỏ lỡ buổi tối nào, kể cả trong bão."))))

    @Test
    fun `prebuilt segments cover the text blocks and keep names`() {
        val paragraphs = listOf(
            Paragraph(Kind.NAME, "Keeper", emptyList(), 10f, 0f, 80f, 20f, 18f),
            Paragraph(Kind.TEXT, "He never missed a single evening,", listOf("He never missed a single evening,"), 10f, 30f, 400f, 50f, 18f),
            Paragraph(Kind.TEXT, "even in the storm.", listOf("even in the storm."), 10f, 55f, 200f, 75f, 18f))
        val segs = prebuiltSegments(index, paragraphs)!!
        assertEquals(listOf(Kind.NAME to null, Kind.TEXT to "Ông chưa từng bỏ lỡ buổi tối nào, kể cả trong bão."),
            segs.map { it.kind to it.translation })
        assertEquals(listOf(10f, 30f, 400f, 75f, 18f), with(segs[1]) { listOf(left, top, right, bottom, lineHeight) })
        assertEquals("He never missed a single evening,\neven in the storm.", segs[1].source)
        val entry = index.file.entries[0]
        assertEquals(listOf(null, entry.en to entry.vi), segs.map { it.passage })
        assertNull(prebuiltSegments(index, paragraphs.take(1)))
        assertNull(prebuiltSegments(null, paragraphs))
    }
}
