package dev.screentrans.core.live

import dev.screentrans.core.OwnScreens
import org.junit.jupiter.api.Test
import screentrans.text.Kind
import screentrans.text.Paragraph
import screentrans.text.Postprocess
import screentrans.text.Segment
import kotlin.test.assertEquals
import kotlin.test.assertTrue

/** Same cases as windows/tests/test_live_controller.py (4b), without capture (diffs are given directly). */
class LiveSessionTest {
    private class Host : LiveHost {
        var ids = 0
        val ocr = mutableListOf<Pair<Int, Boolean>>()
        val translate = mutableListOf<Pair<Int, List<List<Paragraph>>>>()
        val speakers = mutableListOf<String?>()
        val blocks = LinkedHashMap<String, String>()
        val lineHeights = LinkedHashMap<String, Float>()
        override fun requestOcr(final: Boolean): Int = (++ids).also { ocr.add(it to final) }
        override fun requestTranslate(paragraphs: List<List<Paragraph>>, speaker: String?): Int =
            (++ids).also { translate.add(it to paragraphs); speakers.add(speaker) }
        val angles = LinkedHashMap<String, Float>()
        val boxes = LinkedHashMap<String, FloatArray>()
        var draws = 0
        var newBlockStyle = false
        override fun hasNewBlockStyle(region: Int, key: String, box: FloatArray, kind: Kind, lineHeight: Float, angle: Float) =
            newBlockStyle
        override fun setBlock(region: Int, key: String, text: String, box: FloatArray, kind: Kind, lineHeight: Float, angle: Float, linePitch: Float) {
            draws++
            blocks["$region:$key"] = text
            lineHeights["$region:$key"] = lineHeight
            angles["$region:$key"] = angle
            boxes["$region:$key"] = box.copyOf()
        }
        override fun removeBlock(region: Int, key: String) {
            blocks.remove("$region:$key")
        }
    }

    private val params = LiveParams(partialIntervalMs = 500)
    private fun para(text: String, top: Float = 0f) =
        Paragraph(Kind.TEXT, text, Postprocess.splitSentences(text), 0f, top, 300f, top + 20f)

    private fun session(h: Host, scope: String = "region", regions: Int = 1) = LiveSession(params, scope, regions, host = h)

    private fun drive(s: LiveSession, from: Int, until: Int, diff: (Int) -> Float) {
        var t = from
        while (t <= until) { s.onFrame(t, diff(t)); t += 100 }
    }

    private fun sources(job: Pair<Int, List<List<Paragraph>>>) = job.second.flatten().map { it.text }

    private fun translate(s: LiveSession, job: Pair<Int, List<List<Paragraph>>>) {
        val segs = job.second.map { g -> g.map { Segment(Kind.TEXT, it.text, "VI ${it.text}", it.left, it.top, it.right, it.bottom) } }
        s.onPartial(job.first, segs)
        s.onJobEnded(job.first)
    }

    @Test
    fun `still screen ocrs once at start then never`() {
        val h = Host()
        drive(session(h), 0, 3000) { 0f }
        assertEquals(listOf(1 to true), h.ocr)
    }

    @Test
    fun `sentences appear while the text is typing`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(emptyList()))
        drive(s, 100, 600) { t -> if (t <= 1500 && t % 200 == 100) 255f else if (t <= 1500) 255f else 0f }
        val partial = h.ocr.last()
        assertEquals(false, partial.second)
        s.onOcrDone(partial.first, listOf(listOf(para("Where are you going? The"))))
        assertEquals(listOf("Where are you going?"), sources(h.translate.last()))
        translate(s, h.translate.last())
        assertEquals(listOf("VI Where are you going?"), h.blocks.values.toList())
        drive(s, 700, 2500) { t -> if (t <= 1500) 255f else 0f }
        val final = h.ocr.last()
        assertEquals(true, final.second)
        s.onOcrDone(final.first, listOf(listOf(para("Where are you going? The station is closed today."))))
        assertEquals(listOf("The station is closed today."), sources(h.translate.last()))
        translate(s, h.translate.last())
        assertEquals(listOf("VI Where are you going? VI The station is closed today."), h.blocks.values.toList())
    }

    @Test
    fun `unchanged block is not translated again and gone block is removed`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello."))))
        translate(s, h.translate.last())
        s.debugExpectOcr(99, final = true)
        s.onOcrDone(99, listOf(listOf(para("Hello."))))
        assertEquals(1, h.translate.size)
        s.debugExpectOcr(100, final = true)
        s.onOcrDone(100, listOf(emptyList()))
        assertTrue(h.blocks.isEmpty())
    }

    @Test
    fun `unchanged translation redraws when the host has new colors`() {
        val h = Host()
        val s = session(h)
        val paragraphs = listOf(listOf(para("Hello.")))
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, paragraphs)
        translate(s, h.translate.last())
        assertEquals(1, h.draws)

        h.newBlockStyle = true
        s.debugExpectOcr(99, final = true)
        s.onOcrDone(99, paragraphs)

        assertEquals(2, h.draws)
        assertEquals(1, h.translate.size)
    }

    @Test
    fun `superseded translation is requested again`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello."))))
        val lost = h.translate.last().first
        s.onJobFailed(lost)
        s.debugExpectOcr(99, final = true)
        s.onOcrDone(99, listOf(listOf(para("Hello."))))
        assertEquals(2, h.translate.size)
        assertEquals(listOf("Hello."), sources(h.translate.last()))
    }

    @Test
    fun `screen scope rate limits ocr`() {
        val h = Host()
        drive(session(h, scope = "screen"), 0, 4000) { 255f }
        assertTrue(h.ocr.size in 1..5, "ocr ${h.ocr.size}")
    }

    @Test
    fun `stop ignores late results`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hi."))))
        val job = h.translate.last()
        s.stop()
        translate(s, job)
        assertTrue(h.blocks.isEmpty())
    }

    @Test
    fun `name line is shown untranslated`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(Paragraph(Kind.NAME, "Druvis III", emptyList(), 0f, 0f, 100f, 20f), para("Hello.", 30f))))
        assertEquals(listOf("Hello."), sources(h.translate.last()))
        assertTrue("Druvis III" in h.blocks.values)
    }

    @Test
    fun `own redraw is ignored only when overlays are captured`() {
        val h = Host()
        val s = session(h)
        s.overlaysInCapture = true
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hi."))))
        translate(s, h.translate.last())
        s.onFrame(100, 255f)  // the frame showing our own block
        assertEquals(false, s.machine.changing)
        val h2 = Host()
        val s2 = session(h2)  // single-app capture: our overlay is not in the frames
        s2.onFrame(0, 0f)
        s2.onOcrDone(h2.ocr.last().first, listOf(listOf(para("Hi."))))
        translate(s2, h2.translate.last())
        s2.onFrame(100, 255f)
        assertEquals(true, s2.machine.changing)
    }

    @Test
    fun `shown segments and apply correction`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello. Bye."))))
        translate(s, h.translate.last())
        assertEquals(listOf("Hello." to "VI Hello.", "Bye." to "VI Bye."), s.shownSegments().map { it.source to it.translation })
        s.applyCorrection("Hello.", "Chào.")
        assertEquals(listOf("Chào. VI Bye."), h.blocks.values.toList())
    }

    @Test
    fun `c1 typing that stops just before max wait still gets a final read`() {
        val h = Host()
        val s = session(h)
        var t = 0
        while (t < 4000) {
            s.onFrame(t, if (t < 2000) 255f else 0f)
            if (s.ocrJob != -1) s.onOcrDone(s.ocrJob, listOf(emptyList()))
            t += 100
        }
        assertTrue(h.ocr.drop(1).any { it.second }, "ocr ${h.ocr}")
    }

    @Test
    fun `c1 a lost final ocr is requested again`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onJobFailed(h.ocr.last().first)
        s.onFrame(300, 0f)
        assertEquals(2, h.ocr.size)
    }

    @Test
    fun `c2 a block read twice the same is finished even while the screen animates`() {
        val h = Host()
        val s = session(h, scope = "screen")
        val line = para("Press the button to continue")
        s.debugExpectOcr(90, final = false)
        s.onOcrDone(90, listOf(listOf(line)), nowMs = 0)
        assertTrue(h.translate.isEmpty())
        s.debugExpectOcr(91, final = false)
        s.onOcrDone(91, listOf(listOf(line)), nowMs = 1000)  // same text, but maybe still fading in
        assertTrue(h.translate.isEmpty())
        s.debugExpectOcr(92, final = false)
        s.onOcrDone(92, listOf(listOf(line)), nowMs = 1600)  // unchanged for 1.6 s: it has stopped
        assertEquals(listOf("Press the button to continue"), sources(h.translate.last()))
    }

    @Test
    fun `i6 misread last glyph keeps the translation and moved blocks carry theirs`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Where are you going? The sta"))))
        translate(s, h.translate.last())
        s.debugExpectOcr(99, final = false)
        s.onOcrDone(99, listOf(listOf(para("Where are you going? The sla"))))
        assertEquals(listOf("VI Where are you going?"), h.blocks.values.toList())
        val n = h.translate.size
        s.debugExpectOcr(100, final = true)
        s.onOcrDone(100, listOf(listOf(para("Where are you going?", 200f))))
        assertEquals(n, h.translate.size)
        assertEquals(listOf("VI Where are you going?"), h.blocks.values.toList())
    }

    @Test
    fun `blocks carry the source line height`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hi.").copy(lineHeight = 30f))))
        translate(s, h.translate.last())
        assertEquals(30f, h.lineHeights.values.single())
    }

    @Test
    fun `ocr noise and ui labels are not translated`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        val noise = Paragraph(Kind.TEXT, "St3loo 3,", listOf("St3loo 3,"), 0f, 0f, 200f, 40f, 40f)
        val label = Paragraph(Kind.TEXT, "AUTO", listOf("AUTO"), 300f, 0f, 390f, 40f, 40f)
        val line = Paragraph(Kind.TEXT, "Where are you going?", listOf("Where are you going?"), 0f, 100f, 380f, 140f, 40f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(noise, label, line)))
        assertEquals(listOf("Where are you going?"), sources(h.translate.last()))
    }

    @Test
    fun `a superseded translation is requested again at once even if the screen stays still`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello."))))
        val lost = h.translate.last().first
        s.onJobFailed(lost, superseded = true)
        assertEquals(2, h.translate.size)
        assertEquals(listOf("Hello."), sources(h.translate.last()))
        translate(s, h.translate.last())
        assertEquals(listOf("VI Hello."), h.blocks.values.toList())
        val n = h.translate.size
        s.debugExpectOcr(50, final = true)
        s.onOcrDone(50, listOf(listOf(para("Bye."))))
        s.onJobFailed(h.translate.last().first, superseded = false)  // a real error: wait for the next OCR
        assertEquals(n + 1, h.translate.size)
    }

    @Test
    fun `tilted blocks keep their angle`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello there friend.").copy(angle = -10f))))
        translate(s, h.translate.last())
        assertEquals(-10f, h.angles.values.single())
    }

    @Test
    fun `m7 a late translation does not overwrite the users fix`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello."))))
        val late = h.translate.last()
        s.applyCorrection("Hello.", "Chào cậu.")
        translate(s, late)
        assertEquals(listOf("Chào cậu."), h.blocks.values.toList())
    }

    @Test
    fun `m8 a kept block that moved is redrawn at its new place`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello."))))
        translate(s, h.translate.last())
        val before = h.draws
        s.debugExpectOcr(99, final = true)
        s.onOcrDone(99, listOf(listOf(Paragraph(Kind.TEXT, "Hello.", listOf("Hello."), 8f, 6f, 308f, 26f))))
        assertEquals(before + 1, h.draws)
    }

    /** The screen changes at [t], settles, and the final OCR reads [paras]. */
    private fun read(s: LiveSession, h: Host, t: Int, vararg paras: Paragraph) {
        val before = h.ocr.size
        drive(s, t, t + 1000) { tt -> if (tt == t) 255f else 0f }
        assertTrue(h.ocr.size > before, "no OCR after the change at $t")
        s.onOcrDone(h.ocr.last().first, listOf(paras.toList()))
    }

    @Test
    fun `a sentence translated before is shown at once without a new request`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello there."))))
        translate(s, h.translate.last())
        read(s, h, 100, para("Something else."))
        translate(s, h.translate.last())
        val n = h.translate.size
        read(s, h, 2000, para("Hello there."))  // the first line again (a new block)
        assertEquals(n, h.translate.size)
        assertEquals(listOf("VI Hello there."), h.blocks.values.toList())
    }

    @Test
    fun `remembered translations follow the users fix`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello there."))))
        translate(s, h.translate.last())
        s.applyCorrection("Hello there.", "Chào bạn.")
        read(s, h, 100)
        read(s, h, 2000, para("Hello there."))
        assertEquals(listOf("Chào bạn."), h.blocks.values.toList())
    }

    // ---- Live review fixes ------------------------------------------------------------------------------------
    /** Like TranslationEngine.submit: one waiting live-translate slot, the older one fails "superseded" at once. */
    private class SupersedingHost : LiveHost {
        lateinit var s: LiveSession
        var ids = 0
        val ocr = mutableListOf<Pair<Int, Boolean>>()
        var waiting: Pair<Int, List<List<Paragraph>>>? = null
        var depth = 0
        var maxDepth = 0
        val blocks = LinkedHashMap<String, String>()
        override fun requestOcr(final: Boolean): Int = (++ids).also { ocr.add(it to final) }
        override fun requestTranslate(paragraphs: List<List<Paragraph>>, speaker: String?): Int {
            val id = ++ids
            val old = waiting
            waiting = id to paragraphs
            if (old != null) {
                depth++; maxDepth = maxOf(maxDepth, depth)
                s.onJobFailed(old.first, superseded = true)
                depth--
            }
            return id
        }
        override fun setBlock(region: Int, key: String, text: String, box: FloatArray, kind: Kind, lineHeight: Float, angle: Float, linePitch: Float) {
            blocks["$region:$key"] = text
        }
        override fun removeBlock(region: Int, key: String) { blocks.remove("$region:$key") }
    }

    @Test
    fun `superseded translations do not ping-pong and nothing is lost`() {
        val h = SupersedingHost()
        val s = LiveSession(params, "region", 2, host = h).also { h.s = it }
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello there.")), emptyList()))
        s.debugExpectOcr(900, true)
        s.onOcrDone(900, listOf(listOf(para("Hello there."), para("Where to?", 40f)), listOf(para("Good morning."))))
        assertTrue(h.maxDepth <= 3, "depth ${h.maxDepth}")
        assertEquals(listOf("Good morning.", "Hello there.", "Where to?"), h.waiting!!.second.flatten().map { it.text }.sorted())
    }

    @Test
    fun `a resent job over several regions draws each translation in its own region`() {
        val h = Host()
        val s = LiveSession(params, "region", 2, host = h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(emptyList(), listOf(para("Good morning."))))
        val j1 = h.translate.last()
        s.debugExpectOcr(900, true)
        s.onOcrDone(900, listOf(listOf(para("Where is the key?")), listOf(para("Good morning."))))
        s.onJobFailed(j1.first, superseded = true)
        translate(s, h.translate.last())
        assertEquals("VI Where is the key?", h.blocks.entries.single { it.key.startsWith("0:") }.value)
        assertEquals("VI Good morning.", h.blocks.entries.single { it.key.startsWith("1:") }.value)
    }

    @Test
    fun `live translate jobs carry the speaker of the dialogue box`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        val name = Paragraph(Kind.NAME, "Vertin", listOf("Vertin"), 0f, 0f, 80f, 18f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(name, para("Where are you going?", 30f))))
        assertEquals("Vertin", h.speakers.last())
    }

    @Test
    fun `clearing blocks takes every translation off the screen, the same line comes back at once`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Hello there."))))
        translate(s, h.translate.last())
        assertEquals(listOf("VI Hello there."), h.blocks.values.toList())
        s.clearBlocks()  // a fade to black: nothing of the old scene stays on screen
        assertTrue(h.blocks.isEmpty())
        val n = h.translate.size
        s.debugExpectOcr(900, true)
        s.onOcrDone(900, listOf(listOf(para("Hello there."))))
        assertEquals(listOf("VI Hello there."), h.blocks.values.toList())
        assertEquals(n, h.translate.size)  // remembered: no new translation job
    }

    @Test
    fun `the translation box and text size stay put across jittery reads`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        val reads = listOf(floatArrayOf(100f, 130f, 300f, 30f), floatArrayOf(103f, 132f, 296f, 32f),
            floatArrayOf(98f, 129f, 310f, 28.5f), floatArrayOf(101f, 131f, 305f, 31f))
        reads.forEachIndexed { n, (top, bottom, right, lh) ->
            s.debugExpectOcr(700 + n, true)
            s.onOcrDone(700 + n, listOf(listOf(Paragraph(Kind.TEXT, "Hello there.", listOf("Hello there."), 10f, top, right, bottom, lineHeight = lh))))
            h.translate.lastOrNull()?.let { if (n == 0) translate(s, it) }
        }
        val key = h.boxes.keys.single()
        assertEquals(listOf(10f, 100f, 310f, 132f), h.boxes.getValue(key).toList())  // top-left kept, only grows
        assertEquals(30f, h.lineHeights.getValue(key))  // the size of the first read
    }

    @Test
    fun `a block that really moved follows it`() {
        val h = Host()
        val s = session(h)
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(Paragraph(Kind.TEXT, "Hello there.", listOf("Hello there."), 10f, 100f, 300f, 130f, lineHeight = 30f))))
        translate(s, h.translate.last())
        s.debugExpectOcr(800, true)
        s.onOcrDone(800, listOf(listOf(Paragraph(Kind.TEXT, "Hello there.", listOf("Hello there."), 10f, 118f, 300f, 148f, lineHeight = 30f))))
        assertEquals(118f, h.boxes.values.single()[1])
    }

    // ---- phụ đề dịch sẵn (docs/superpowers/specs/2026-12-22-prebuilt-subtitles-design.md) -----------------------
    private fun subs() = dev.screentrans.core.subtitles.SubtitleIndex(dev.screentrans.core.subtitles.SubtitleFile(
        "Story", "story.exe", "1", listOf(dev.screentrans.core.subtitles.SubtitleEntry(
            "The lighthouse keeper climbed the stairs every night.\n\nHe never missed a single evening, even in the storm.",
            "Người gác hải đăng leo cầu thang mỗi đêm.\n\nÔng chưa từng bỏ lỡ buổi tối nào, kể cả trong bão."))))

    @Test
    fun `a passage from the subtitles is drawn without a translation job`() {
        val h = Host()
        val s = session(h)
        s.subtitles = subs()
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("The lighthouse keeper climbed", 0f), para("the stairs every night.", 30f))))
        assertTrue(h.translate.isEmpty())
        assertEquals(listOf("Người gác hải đăng leo cầu thang mỗi đêm."), h.blocks.values.toList())
        assertEquals(listOf(0f, 0f, 300f, 50f), h.boxes.getValue("0:subs").toList())
    }

    @Test
    fun `the subtitle follows the text box when it scrolls`() {
        val h = Host()
        val s = session(h)
        s.subtitles = subs()
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("The lighthouse keeper climbed the stairs every night."))))
        read(s, h, 100, para("He never missed a single evening, even in the storm."))
        assertEquals(listOf("Ông chưa từng bỏ lỡ buổi tối nào, kể cả trong bão."), h.blocks.values.toList())
        assertTrue(h.translate.isEmpty())
    }

    @Test
    fun `text not in the subtitles is translated as before and the subtitle goes`() {
        val h = Host()
        val s = session(h)
        s.subtitles = subs()
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("He never missed a single evening, even in the storm."))))
        read(s, h, 100, para("Where are you going?"))
        assertTrue("0:subs" !in h.blocks)
        assertEquals(listOf("Where are you going?"), sources(h.translate.last()))
        translate(s, h.translate.last())
        assertEquals(listOf("VI Where are you going?"), h.blocks.values.toList())
        read(s, h, 2000, para("Where are you going?"))  // nothing to send again: the subtitle block is not "missing"
        assertEquals(1, h.translate.size)
    }

    @Test
    fun `machine translations of the region go when the subtitle takes over`() {
        val h = Host()
        val s = session(h)
        s.subtitles = subs()
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Where are you going?"))))
        translate(s, h.translate.last())
        read(s, h, 100, para("He never missed a single evening, even in the storm."))
        assertEquals(listOf("0:subs"), h.blocks.keys.toList())
        s.onJobFailed(999, superseded = true)
        assertEquals(1, h.translate.size)  // the subtitle block is never sent to the translator
    }

    @Test
    fun `a resend after another region turned to subtitles does not crash`() {
        val h = Host()
        val s = session(h, regions = 2)
        s.subtitles = subs()
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("Where are you going?")), emptyList()))
        val first = h.translate.last().first  // region 0
        s.debugExpectOcr(800, true)
        s.onOcrDone(800, listOf(listOf(para("Where are you going?")), listOf(para("Who is there?"))))
        assertEquals(listOf("Who is there?"), sources(h.translate.last()))  // region 1, the newest job
        s.debugExpectOcr(801, true)
        s.onOcrDone(801, listOf(listOf(para("Where are you going?")),
            listOf(para("He never missed a single evening, even in the storm."))))  // region 1 shows the subtitles
        s.onJobFailed(first, superseded = true)  // region 0's sentence is resent without region 1's dropped block
        assertEquals(listOf("Where are you going?"), sources(h.translate.last()))
    }

    @Test
    fun `the subtitle box fits the next passage`() {
        val h = Host()
        val s = session(h)
        s.subtitles = dev.screentrans.core.subtitles.SubtitleIndex(dev.screentrans.core.subtitles.SubtitleFile("", "", "", listOf(
            dev.screentrans.core.subtitles.SubtitleEntry("The lighthouse keeper climbed the stairs every night.", "Người gác hải đăng leo cầu thang mỗi đêm."),
            dev.screentrans.core.subtitles.SubtitleEntry("He never missed a single evening.", "Ông chưa từng bỏ lỡ buổi tối nào."))))
        s.onFrame(0, 0f)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("The lighthouse keeper climbed", 0f), para("the stairs every", 25f), para("night.", 50f))))
        assertEquals(listOf(0f, 0f, 300f, 70f), h.boxes.getValue("0:subs").toList())
        read(s, h, 100, para("He never missed a single evening."))  // a shorter passage in the same place
        assertEquals(listOf(0f, 0f, 300f, 20f), h.boxes.getValue("0:subs").toList())
    }

    // ---- history: every finished sentence that is shown is reported once ---------------------------------------
    /** A running session, `read(paragraphs)` for one OCR result, and the reported sentences. */
    private inner class Reporting(regions: Int = 1) {
        val h = Host()
        val told = mutableListOf<Triple<String, String, String>>()
        val makers = mutableListOf<String>()
        val screens = OwnScreens()
        var own = false
            set(on) {
                field = on
                if (on) screens.started() else screens.stopped()
            }
        val s = LiveSession(params, "region", regions, host = h, onSentence = { a, b, c, d -> told += Triple(a, b, c); makers += d }, own = screens)
        private var ids = 900
        /** The first read of a session is asked for by its first frame; answer it so that Live is at rest. */
        fun settle() {
            s.onFrame(0, 0f)
            s.onOcrDone(h.ocr.last().first, listOf(emptyList()))
        }

        fun read(vararg paras: Paragraph, final: Boolean = true) {
            s.debugExpectOcr(++ids, final)
            s.onOcrDone(ids, listOf(paras.toList()))
        }

        fun translateLast() = translate(s, h.translate.last())
        val sources get() = told.map { it.first }
    }

    @Test
    fun `while no game is in front nothing is read, translated or told`() = with(Reporting()) {
        settle()
        read(para("Hello there."))
        translateLast()
        read(para("The old mill."))  // still being translated when the home screen comes
        val asked = h.translate.size
        val reads = h.ocr.size
        s.debugExpectOcr(700, true)
        s.away = true
        assertTrue(s.shownSegments().isEmpty())
        assertTrue(h.blocks.isEmpty())
        s.onOcrDone(700, listOf(listOf(para("Clock and weather."))))
        translateLast()
        for (t in 1..20) s.onFrame(1000 + t * 300, if (t % 2 == 0) 40f else 0f)
        assertEquals(asked, h.translate.size)
        assertEquals(reads, h.ocr.size)
        assertEquals(listOf("Hello there."), sources)

        s.away = false  // the game is back: what it shows is read at once
        s.onFrame(9000, 0f)
        assertEquals(reads + 1, h.ocr.size)
        s.onOcrDone(h.ocr.last().first, listOf(listOf(para("The old mill."))), 9000)
        translateLast()
        assertEquals(listOf("Hello there.", "The old mill."), sources)
    }

    private fun name(text: String) = Paragraph(Kind.NAME, text, listOf(text), 0f, 0f, 300f, 20f)

    @Test
    fun `shown sentences are reported once in reading order`() = with(Reporting()) {
        read(para("Hello there. Go north."), para("Mind the gap.", 40f))
        assertTrue(told.isEmpty())  // nothing is shown yet
        translateLast()
        assertEquals(listOf(Triple("Hello there.", "VI Hello there.", "text"), Triple("Go north.", "VI Go north.", "text"),
            Triple("Mind the gap.", "VI Mind the gap.", "text")), told)
        repeat(5) { read(para("Hello there. Go north."), para("Mind the gap.", 40f)) }
        assertEquals(3, told.size)
    }

    @Test
    fun `each sentence is reported with what translated it, also when it is shown again`() = with(Reporting()) {
        settle()
        read(para("Hello there. Go north."))
        val (id, groups) = h.translate.last()
        val segs = groups.map { g -> g.map { Segment(Kind.TEXT, it.text, "VI ${it.text}", it.left, it.top, it.right, it.bottom) } }
        s.onPartial(id, segs.map { g -> g.take(1) }, "Gemini")
        s.onPartial(id, segs, "opus")  // repeats the first one
        assertEquals(listOf("Gemini", "opus"), makers)
        s.clearBlocks()
        read(para("Hello there. Go north."))
        assertEquals(listOf("Gemini", "opus", "Gemini", "opus"), makers)
    }

    @Test
    fun `a sentence still typing is not reported`() = with(Reporting()) {
        read(para("Hello there. Go nor"), final = false)
        translateLast()
        assertEquals(listOf("Hello there."), sources)
        read(para("Hello there. Go north."))
        translateLast()
        assertEquals(listOf("Hello there.", "Go north."), sources)
    }

    @Test
    fun `a translation that arrives while its sentence is unfinished again waits`() = with(Reporting()) {
        read(para("Hello there. Go north"))
        val first = h.translate.last()
        read(para("Hello there. Go north"), final = false)  // the last sentence counts as typing again
        translate(s, first)
        assertEquals(listOf("VI Hello there."), h.blocks.values.toList())
        assertEquals(listOf("Hello there."), sources)
        read(para("Hello there. Go north"))
        assertEquals(listOf("Hello there.", "Go north"), sources)
    }

    @Test
    fun `a sentence known from before is reported too`() = with(Reporting()) {
        read(para("Hello there."))
        translateLast()
        read(para("Mind the gap."))
        translateLast()
        val sent = h.translate.size
        read(para("Hello there."))  // the line is back: shown from memory, no job
        assertEquals(sent, h.translate.size)
        assertEquals(listOf("Hello there.", "Mind the gap.", "Hello there."), sources)
    }

    @Test
    fun `a block that moved is not reported again`() = with(Reporting()) {
        read(para("Hello there. Go north."))
        translateLast()
        read(para("Hello there. Go north.", 200f))  // too far for the tracker: the same text under a new key
        assertEquals(listOf("VI Hello there. VI Go north."), h.blocks.values.toList())
        assertEquals(2, told.size)
    }

    @Test
    fun `a sentence that returns in a new block is reported again`() = with(Reporting()) {
        for (text in listOf("Hello there. Go north.", "Hello there. Go south.")) {  // one block, its last word changes
            read(para(text))
            translateLast()
        }
        assertEquals(1, h.blocks.size)
        assertEquals(3, told.size)
        read(para("Go north."))  // the block goes; what it showed two reads ago is back under a new key
        assertEquals(listOf("VI Go north."), h.blocks.values.toList())
        assertEquals(listOf("Go north."), sources.drop(3))
    }

    @Test
    fun `the memory of reported sentences stays bounded`() = with(Reporting()) {
        for (i in 0 until 2 * TOLD_MAX + 50) {  // one block whose last sentence keeps changing
            read(para("Hello there my good old friend. Step ${i}x."))
            translateLast()
        }
        assertEquals(1, h.blocks.size)
        assertEquals(2 * TOLD_MAX + 51, told.size)
        assertEquals(told.toSet().size, told.size)
        assertTrue(s.toldMax() in 1..TOLD_MAX, "told ${s.toldMax()}")
    }

    @Test
    fun `names are not reported, also when first read as text`() = with(Reporting()) {
        read(para("Old Keeper"))  // alone on screen it looks like a line of dialogue
        val first = h.translate.last()
        read(name("Old Keeper"), para("Hello there.", 30f))
        translate(s, first)  // late: the block is a name by now
        translateLast()
        assertEquals(listOf("Hello there."), sources)
    }

    @Test
    fun `a correction is not a new sentence`() = with(Reporting()) {
        read(para("Hello there."))
        translateLast()
        s.applyCorrection("Hello there.", "Chào bạn.")
        read(para("Hello there."))
        assertEquals(1, told.size)
    }

    @Test
    fun `a late translation is reported with the users fix`() = with(Reporting()) {
        read(para("Hello there."))
        s.applyCorrection("Hello there.", "Chào bạn.")
        translateLast()
        assertEquals(listOf(Triple("Hello there.", "Chào bạn.", "text")), told)
    }

    @Test
    fun `nothing is reported after Live stopped`() = with(Reporting()) {
        read(para("Hello there."))
        val late = h.translate.last()
        s.stop()
        translate(s, late)
        assertTrue(told.isEmpty())
    }

    @Test
    fun `a subtitle passage is reported whole and once while it scrolls`() = with(Reporting()) {
        s.subtitles = subs()
        val entry = s.subtitles!!.file.entries.single()
        read(para("The lighthouse keeper climbed the stairs every night."))
        read(para("He never missed a single evening, even in the storm."))  // scrolled
        read(para("The lighthouse keeper climbed the stairs every night."))
        assertEquals(listOf(Triple(entry.en, entry.vi, "subtitle")), told)
        assertTrue(h.translate.isEmpty())
        // the user attached another file: its first passage is another text
        s.subtitles = dev.screentrans.core.subtitles.SubtitleIndex(dev.screentrans.core.subtitles.SubtitleFile("", "", "", listOf(
            dev.screentrans.core.subtitles.SubtitleEntry("Nobody walked along the quiet harbour today.", "Hôm nay bến cảng vắng."))))
        read(para("Nobody walked along the quiet harbour today."))
        assertEquals(listOf(Triple("Nobody walked along the quiet harbour today.", "Hôm nay bến cảng vắng.", "subtitle")), told.drop(1))
    }

    @Test
    fun `a translation that arrives under our own screen is reported when a later read finds it still there`() = with(Reporting()) {
        settle()
        read(para("Hello there. Go north."))
        own = true  // the game stays as it is (single-app capture: no new frame, so no new read either)
        translateLast()
        drive(s, 100, 3000) { 0f }
        assertTrue(told.isEmpty())
        assertEquals(false, s.showsGame)
        own = false
        drive(s, 3100, 9000) { 0f }
        assertTrue(told.isEmpty())  // a still screen proves nothing: Live may have missed the change
        repeat(2) { read(para("Hello there. Go north.")) }
        assertEquals(listOf("Hello there.", "Go north."), sources)
        assertEquals(true, s.showsGame)
    }

    @Test
    fun `what our own screen says is never reported and the game is read again`() = with(Reporting()) {
        settle()
        read(para("Hello there."))
        translateLast()
        own = true
        drive(s, 100, 400) { 0f }
        read(para("Choose a source to start."))  // whole-screen capture: Live reads our labels
        translateLast()
        drive(s, 500, 3000) { 0f }
        own = false
        drive(s, 3100, 3600) { if (it == 3100) 255f else 0f }  // the game is back: a change, then a read
        val game = h.ocr.last()
        assertEquals(listOf("Hello there."), sources)
        s.onOcrDone(game.first, listOf(listOf(para("Mind the gap."))))
        translateLast()
        drive(s, 3700, 9000) { 0f }
        assertEquals(listOf("Hello there.", "Mind the gap."), sources)
    }

    @Test
    fun `a read begun under our own screen does not count, the next one does`() = with(Reporting()) {
        settle()
        own = true
        s.debugExpectOcr(700, true)
        own = false
        s.onOcrDone(700, listOf(listOf(para("Choose a source to start."))))
        translateLast()
        assertTrue(told.isEmpty())
        s.debugExpectOcr(701, true)
        own = true
        s.onFrame(100, 0f)  // opened and closed while the read ran
        own = false
        s.onOcrDone(701, listOf(listOf(para("Choose a source to start."))))
        assertTrue(told.isEmpty())
        read(para("Hello there."))
        translateLast()
        assertEquals(listOf("Hello there."), sources)
    }

    @Test
    fun `our own screen is noticed even when it came and went between two frames`() = with(Reporting()) {
        settle()
        read(para("Hello there."))
        s.debugExpectOcr(700, true)
        own = true
        own = false
        s.onOcrDone(700, listOf(listOf(para("Choose a source to start."))))
        translateLast()
        assertTrue(told.isEmpty(), "$told")
        read(para("Mind the gap."))
        own = true
        own = false
        translateLast()  // what is drawn may stand on our own screen's text
        assertTrue(told.isEmpty(), "$told")
        assertEquals(false, s.showsGame)
        read(para("Mind the gap."))
        assertEquals(listOf("Mind the gap."), sources)
    }

    @Test
    fun `our labels still being translated when the game is back are not reported`() = with(Reporting()) {
        settle()
        s.overlaysInCapture = true
        own = true
        val labels = List(3) { para("Choose the source number ${it}x.", 40f * it) }
        read(*labels.toTypedArray())
        own = false
        val job = h.translate.last()
        var t = 100
        for (n in 1..3) {  // each label drawn makes Live take the next frame, the changed one, for its own redraw
            s.onPartial(job.first, listOf(job.second.flatten().mapIndexed { k, p ->
                Segment(Kind.TEXT, p.text, if (k < n) "VI ${p.text}" else null, p.left, p.top, p.right, p.bottom)
            }))
            s.onFrame(t, 255f)
            t += 100
        }
        s.onJobEnded(job.first)
        drive(s, t, t + 5000) { 0f }
        assertEquals(3, h.blocks.size)
        assertTrue(told.isEmpty(), "$told")
        assertEquals(false, s.showsGame)
    }

    @Test
    fun `our labels are not reported when Live was paused while the game came back`() = with(Reporting()) {
        settle()
        own = true
        read(para("Choose a source to start."))
        translateLast()
        own = false  // the bubble menu is open: no frames; closing it starts from a new reference
        s.overlayChanged()
        drive(s, 100, 5000) { 0f }
        assertTrue(told.isEmpty(), "$told")
        assertEquals(false, s.showsGame)
    }

    @Test
    fun `a subtitle passage under our own screen is reported once the game is back`() = with(Reporting()) {
        settle()
        s.subtitles = subs()
        own = true
        read(para("The lighthouse keeper climbed the stairs every night."))
        assertTrue(told.isEmpty())
        own = false
        read(para("The lighthouse keeper climbed the stairs every night."))
        read(para("He never missed a single evening, even in the storm."))
        assertEquals(listOf("subtitle"), told.map { it.third })
    }

    @Test
    fun `drawn segments are one per block with their place, names untranslated`() = with(Reporting()) {
        read(name("Keeper"), para("Hello there. Go north.", 30f).copy(lineHeight = 18f, angle = 5f))
        assertEquals(listOf("Keeper" to null), s.drawnSegments().map { it.source to it.translation })  // not translated yet
        translateLast()
        val text = s.drawnSegments().single { it.kind == Kind.TEXT }
        assertEquals(Segment(Kind.TEXT, "Hello there. Go north.", "VI Hello there. VI Go north.", 0f, 30f, 300f, 50f, 5f, 18f, 0f,
            listOf("Hello there." to "VI Hello there.", "Go north." to "VI Go north.")), text)
        s.subtitles = subs()
        read(para("He never missed a single evening, even in the storm."))
        val sub = s.drawnSegments().single()
        assertEquals("Ông chưa từng bỏ lỡ buổi tối nào, kể cả trong bão.", sub.translation)
        assertEquals(s.subtitles!!.file.entries.single().let { it.en to it.vi }, sub.passage)
        s.clearBlocks()
        assertTrue(s.drawnSegments().isEmpty())
    }
}
