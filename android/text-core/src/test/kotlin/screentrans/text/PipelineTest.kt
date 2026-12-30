package screentrans.text

import org.junit.jupiter.api.Test
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

class PipelineTest {
    private val shared = File(System.getProperty("shared.dir"))
    private val game = File(shared, "glossary/games/reverse1999.json").readText()

    private class FakeTranslator(val fn: (String) -> String) : SentenceTranslator {
        val calls = mutableListOf<List<String>>()
        override fun translate(texts: List<String>): List<String> {
            calls.add(texts)
            return texts.map { if (it.isBlank()) "" else fn(it) }
        }
    }

    private fun pipeline(tr: FakeTranslator, glossary: Glossary = Glossary(emptyList()), tracker: ProperNounTracker? = null) =
        Pipeline(tr, "fake", glossary, TranslationCache(100), tracker)

    private fun text(s: String, top: Float = 0f) = Paragraph(Kind.TEXT, s, Postprocess.splitSentences(s), 0f, top, 10f, top + 10f)
    private val name = Paragraph(Kind.NAME, "Druvis III", emptyList(), 0f, 0f, 10f, 10f)

    @Test
    fun `setLocal switches the cache namespace`() {
        val small = FakeTranslator { "VI:$it" }
        val big = FakeTranslator { "BIG:$it" }
        val p = pipeline(small)
        assertEquals("VI:One.", p.translateParagraphs(listOf(text("One.")))[0].translation)
        p.setLocal(big, "big")
        assertEquals("BIG:One.", p.translateParagraphs(listOf(text("One.")))[0].translation)  // not the other's cache
        assertEquals("big", p.activeModelId)
        p.setLocal(small, "fake")
        assertEquals("VI:One.", p.translateParagraphs(listOf(text("One.")))[0].translation)
        assertEquals(1, small.calls.size)  // its own cache again
    }

    @Test
    fun `name not translated and one batch`() {
        val tr = FakeTranslator { "VI:$it" }
        val segs = pipeline(tr).translateParagraphs(listOf(name, text("One. Two.", 20f), text("Three.", 40f)))
        assertEquals(Kind.NAME, segs[0].kind)
        assertNull(segs[0].translation)
        assertEquals("VI:One. VI:Two.", segs[1].translation)
        assertEquals(listOf(listOf("One.", "Two.", "Three.")), tr.calls)
    }

    @Test
    fun `cache hit on second run`() {
        val tr = FakeTranslator { it.uppercase() }
        val p = pipeline(tr)
        p.translateParagraphs(listOf(text("Hi.")))
        p.translateParagraphs(listOf(text("Hi.")))
        assertEquals(1, tr.calls.size)
    }

    @Test
    fun `broken placeholder falls back and is not cached`() {
        val tr = FakeTranslator { it.replace("[0]", "") + " (vi)" }
        val p = pipeline(tr, Glossary.load(game))
        val seg = p.translateParagraphs(listOf(text("Hello Vertin.")))[0]
        assertEquals("Hello Vertin. (vi)", seg.translation)
        assertEquals(listOf("Hello Vertin."), tr.calls[1])
        p.translateParagraphs(listOf(text("Hello Vertin.")))
        assertEquals(4, tr.calls.size)
    }

    @Test
    fun `glossary terms survive`() {
        val tr = FakeTranslator { it.replace("Good morning", "Chào buổi sáng") }
        val seg = pipeline(tr, Glossary.load(game)).translateParagraphs(listOf(text("Good morning, Timekeeper.")))[0]
        assertEquals("Chào buổi sáng, Timekeeper.", seg.translation)
    }

    @Test
    fun `tracker adds proper noun after three distinct sentences`() {
        val g = Glossary(emptyList())
        val p = pipeline(FakeTranslator { it }, g, ProperNounTracker(emptySet(), 3))
        for (i in 0 until 3) p.translateParagraphs(listOf(text("Hello Sonetto number$i.")))
        assertEquals(listOf("Sonetto"), g.protect("Hi Sonetto.").second)
    }

    @Test
    fun `pair logger gets fresh local pairs once, with game and model`() {
        val tr = FakeTranslator { "VI:$it" }
        val logged = mutableListOf<List<String>>()
        val p = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100), null,
            pairLogger = { game, model, source, translation -> logged.add(listOf(game, model, source, translation)) })
        p.setGame(Glossary(emptyList()), emptyMap(), "com.example.game")
        p.translateParagraphs(listOf(text("One. Two.")))
        assertEquals(listOf(
            listOf("com.example.game", "fake", "One.", "VI:One."),
            listOf("com.example.game", "fake", "Two.", "VI:Two.")), logged)
        p.translateParagraphs(listOf(text("One. Two.")))  // cache hits: nothing new is logged
        assertEquals(2, logged.size)
    }

    @Test
    fun `pair logger skips the user's own fixes`() {
        val tr = FakeTranslator { "VI:$it" }
        val logged = mutableListOf<List<String>>()
        val p = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100), null,
            pairLogger = { _, _, s, t -> logged.add(listOf(s, t)) })
        p.correct("One.", "Tự sửa")
        p.translateParagraphs(listOf(text("One. Two.")))
        assertEquals(listOf(listOf("Two.", "VI:Two.")), logged)
    }

    @Test
    fun `iter segments translates paragraph by paragraph`() {
        val tr = FakeTranslator { it.uppercase() }
        val it = pipeline(tr).iterSegments(listOf(name, text("One. Two.", 20f), text("Three.", 40f))).iterator()
        assertEquals(Kind.NAME, it.next().kind)
        assertTrue(tr.calls.isEmpty())
        assertEquals("ONE. TWO.", it.next().translation)
        assertEquals(listOf(listOf("One.", "Two.")), tr.calls)
        assertEquals("THREE.", it.next().translation)
        assertEquals(2, tr.calls.size)
    }

    @Test
    fun `split long keeps short text and cuts at punctuation then words`() {
        val words = { s: String -> s.split(" ").size }
        assertEquals(listOf("Hello there."), splitLong("Hello there.", words, 5))
        val text = "a b c, d e f, g h i j k l m n"
        val parts = splitLong(text, words, 4)
        assertEquals(text, parts.joinToString(" "))
        assertTrue(parts.all { it.split(" ").size <= 4 })
        assertEquals("a b c,", parts[0])
    }

    @Test
    fun `iterSentences yields after each sentence with an ellipsis for the rest`() {
        val tr = FakeTranslator { "VI:$it" }
        val steps = pipeline(tr).iterSentences(listOf(name, text("One. Two.", 20f))).toList()
        assertEquals(2, steps.size)
        assertEquals("VI:One. …", steps[0][1].translation)
        assertEquals("VI:One. VI:Two.", steps[1][1].translation)
        assertNull(steps[1][0].translation)
        assertEquals(listOf(listOf("One."), listOf("Two.")), tr.calls)
    }

    @Test
    fun `iterSentences yields once for no text`() {
        val steps = pipeline(FakeTranslator { it }).iterSentences(listOf(name)).toList()
        assertEquals(1, steps.size)
    }

    @Test
    fun `override wins over cache and model whatever the whitespace`() {
        val tr = FakeTranslator { "VI:$it" }
        val p = Pipeline(tr, "fake", Glossary(emptyList()), TranslationCache(100), overrides = mutableMapOf("Hello there." to "Chào cậu."))
        val segs = p.translateParagraphs(listOf(text("Hello  there.")))
        assertEquals("Chào cậu.", segs[0].translation)
        assertTrue(tr.calls.isEmpty())
    }

    @Test
    fun `correct is used next time and set game switches overrides`() {
        val tr = FakeTranslator { "VI:$it" }
        val p = pipeline(tr)
        assertEquals("VI:Run.", p.translateParagraphs(listOf(text("Run.")))[0].translation)
        p.correct("Run.", "Chạy đi!")
        assertEquals("Chạy đi!", p.translateParagraphs(listOf(text("Run.")))[0].translation)
        p.setGame(Glossary(emptyList()), mapOf("Go." to "Đi."))
        assertEquals("VI:Run.", p.translateParagraphs(listOf(text("Run.")))[0].translation)
        assertEquals("Đi.", p.translateParagraphs(listOf(text("Go.")))[0].translation)
    }

    @Test
    fun `cache namespace follows glossary edits and model version, not auto keep`() {
        val g = Glossary(emptyList())
        val p = Pipeline(FakeTranslator { it }, "fake", g, TranslationCache(100), versionOf = { "2" })
        val ns = p.cacheNs
        assertTrue(ns.startsWith("fake@2#"))
        g.addKeep("Vertin")
        assertEquals(ns, p.cacheNs)
        g.addEntry("Arcanist", null)
        assertTrue(ns != p.cacheNs)
    }

    @Test
    fun `a looping translation is collapsed`() {
        assertEquals("Sự may ...", collapseRepeats("Sự may may may may may may may may may may ..."))
        assertEquals("Từ từ dần dần thôi.", collapseRepeats("Từ từ dần dần thôi."))
        val p = pipeline(FakeTranslator { "Sự may may may may may" })
        assertEquals("Sự may", p.translateParagraphs(listOf(text("Stealio.")))[0].translation)
    }

    @Test
    fun `junk marks the model added are removed`() {
        assertEquals("Một người khách", cleanOutput("A Determined Visitor", "# Một người khách #"))
        assertEquals("# 1 người hâm mộ", cleanOutput("#1 fan", "# 1 người hâm mộ"))
        assertEquals("Chào.", cleanOutput("Hi.", "**Chào.**"))
        assertEquals("Chuyển lên", pipeline(FakeTranslator { "# Chuyển lên #" }).translateParagraphs(listOf(text("She jumps up.")))[0].translation)
    }

    @Test
    fun `segments keep the angle of tilted paragraphs`() {
        val p = Paragraph(Kind.TEXT, "Hi.", listOf("Hi."), 0f, 0f, 10f, 10f, 0f, -12f)
        assertEquals(-12f, pipeline(FakeTranslator { it }).translateParagraphs(listOf(p))[0].angle)
        assertEquals(-12f, pipeline(FakeTranslator { it }).iterSentences(listOf(p)).last()[0].angle)
    }

    @Test
    fun `correcting one sentence of a paragraph is used next time`() {
        val p = pipeline(FakeTranslator { "VI:$it" })
        val para = text("Hello there. Go north.")
        val first = p.translateParagraphs(listOf(para))
        val second = sentenceSegments(first)[1]
        assertEquals("Go north." to "VI:Go north.", second.source to second.translation)
        assertEquals(first[0].bottom, second.bottom)
        assertEquals(listOf("Go north." to "VI:Go north."), second.sentences)
        p.correct(second.source, "Đi về phía bắc.")
        assertEquals("VI:Hello there. Đi về phía bắc.", p.translateParagraphs(listOf(para))[0].translation)
    }

    @Test
    fun `sentence segments drop names and subtitles and keep live ones`() {
        val name = Segment(Kind.NAME, "Keeper", null, 0f, 0f, 10f, 10f)
        val subtitle = Segment(Kind.TEXT, "A. B.", "Một. Hai.", 0f, 0f, 10f, 10f, passage = "A. B. C." to "Một. Hai. Ba.")
        val live = Segment(Kind.TEXT, "Hi.", "Chào.", 0f, 0f, 10f, 10f)
        assertEquals(listOf(live), sentenceSegments(listOf(name, subtitle, live)))
    }

    @Test
    fun `untranslated sentences are not listed`() {
        val p = pipeline(FakeTranslator { "VI:$it" })
        val para = text("Hello there. Go north.")
        val first = p.iterSentences(listOf(para)).first()[0]
        assertEquals("VI:Hello there. …", first.translation)
        assertEquals(listOf("Hello there." to "VI:Hello there."), first.sentences)
        val both = listOf("Hello there." to "VI:Hello there.", "Go north." to "VI:Go north.")
        assertEquals(both, p.translateParagraphs(listOf(para))[0].sentences)
        assertEquals(both, p.iterSegments(listOf(para)).single().sentences)
    }

    @Test
    fun `replacing one sentence rebuilds the paragraph`() {
        val box = floatArrayOf(0f, 0f, 10f, 10f)
        val shown = Segment(Kind.TEXT, "Hello there. Go north.", "Xin chào. Đi bắc.", box[0], box[1], box[2], box[3],
            sentences = listOf("Hello there." to "Xin chào.", "Go north." to "Đi bắc."))
        val fixed = replaceTranslation(shown, mapOf("Go north." to "Đi về phía bắc."))
        assertEquals("Xin chào. Đi về phía bắc.", fixed.translation)
        assertEquals(listOf("Hello there." to "Xin chào.", "Go north." to "Đi về phía bắc."), fixed.sentences)
        assertEquals(shown, replaceTranslation(shown, mapOf("Other." to "Khác.")))
        val live = Segment(Kind.TEXT, "Hi.", "Chào.", 0f, 0f, 10f, 10f)
        val subtitle = live.copy(passage = "Hi." to "Chào.")
        assertEquals(subtitle, replaceTranslation(subtitle, mapOf("Hi." to "Chào cậu.")))  // drawn before any correction
        assertEquals("Chào cậu.", replaceTranslation(live, mapOf("Hi." to "Chào cậu.")).translation)
    }
}
