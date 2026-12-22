package screentrans.text

import org.junit.jupiter.api.Test
import kotlin.test.assertEquals

/** The source rows a translation is drawn on (same as windows/tests/test_postprocess.py). */
class LinePitchTest {
    private val lines = listOf(
        Line("We have to leave this place", 100f, 200f, 620f, 22f),
        Line("before night falls, or they", 100f, 232f, 600f, 22f),
        Line("will find us here.", 100f, 264f, 460f, 22f),
    )

    @Test
    fun `a paragraph keeps the source line pitch`() {
        assertEquals(32f, Postprocess.run(lines).single().linePitch)
        assertEquals(0f, Postprocess.run(lines.take(1)).single().linePitch)
    }
}
