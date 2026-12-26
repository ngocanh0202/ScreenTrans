package dev.screentrans.core

import org.junit.jupiter.api.Test
import screentrans.text.Kind
import screentrans.text.Segment
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals

class CaptureScaleTest {
    @Test
    fun `the longer side becomes 1280 and small frames keep their size`() {
        assertEquals(0.5f, CaptureScale.factor(1080, 2560))
        assertEquals(540 to 1280, CaptureScale.size(1080, 2560))
        assertEquals(1280 to 576, CaptureScale.size(2400, 1080))
        assertEquals(1f, CaptureScale.factor(1280, 720))
        assertEquals(1280 to 720, CaptureScale.size(1280, 720))
        assertEquals(1280 to 1, CaptureScale.size(12800, 2))
    }

    @Test
    fun `segments and regions follow the frame`() {
        val s = Segment(Kind.TEXT, "Hello.", "Chào.", 10f, 20f, 110f, 60f, angle = 12f, lineHeight = 30f, linePitch = 40f,
            sentences = listOf("Hello." to "Chào."))
        assertEquals(s.copy(left = 5f, top = 10f, right = 55f, bottom = 30f, lineHeight = 15f, linePitch = 20f),
            CaptureScale.segment(s, 0.5f))
        assertContentEquals(intArrayOf(5, 10, 51, 100), CaptureScale.region(intArrayOf(10, 20, 101, 200), 0.5f))
    }
}
