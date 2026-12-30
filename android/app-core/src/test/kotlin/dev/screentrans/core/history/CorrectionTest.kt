package dev.screentrans.core.history

import dev.screentrans.core.profile.Profile
import dev.screentrans.core.profile.ProfileFiles
import org.junit.jupiter.api.AfterEach
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import screentrans.text.Kind
import screentrans.text.Segment
import java.io.File
import java.io.IOException
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class CorrectionTest {
    @TempDir
    lateinit var tmp: File
    private var locked = ""
    private val files by lazy {
        ProfileFiles(tmp, readText = { if (it.parentFile.name == locked) throw IOException("in use") else it.readText() })
    }
    private val history = lazy { HistoryStore(File(tmp, "history")) }
    private val store by history
    private val saver by lazy { CorrectionSaver(files) { store } }
    private val entry = HistoryEntry(1.0, "other.game", "The gate is shut.", "Cổng đã đóng.", "opus", "live")

    @AfterEach
    fun close() {
        if (history.isInitialized()) store.close()
    }

    private fun save(text: String = "Cánh cổng đóng rồi.", terms: List<Pair<String, String?>> = emptyList(), entry: HistoryEntry = this.entry) =
        saver.save(entry.game, "Lantern Road", entry, text, terms)

    // ---- the profile ---------------------------------------------------------------------------------------------
    @Test
    fun `the correction is the newest override, found by the normalized sentence`() {
        val p = Profile("g", overrides = linkedMapOf("The gate is shut." to "cũ", "Go north." to "Đi về phía bắc."), llmNotes = "NOTES")
        val now = applyCorrection(p, entry.copy(source = " The  gate is\nshut. "), "  Cánh cổng\nđóng rồi. ")
        assertEquals(listOf("Go north." to "Đi về phía bắc.", "The gate is shut." to "Cánh cổng đóng rồi."), now.overrides.toList())
        assertEquals(p.copy(overrides = now.overrides), now)
    }

    @Test
    fun `what is no correction leaves the profile as it is`() {
        val p = Profile("g", overrides = mapOf("a" to "b"))
        for (text in listOf("", "  ", "…", "Cổng đã đóng.", " Cổng  đã đóng.\n")) assertEquals(p, applyCorrection(p, entry, text))
        assertEquals(p, applyCorrection(p, entry.copy(kind = "subtitle"), "Khác."))  // subtitles are drawn before any correction
    }

    // ---- saving --------------------------------------------------------------------------------------------------
    @Test
    fun `it is saved for the game of the sentence, whichever is current`() {
        files.change("current.game", "Khác") { it }
        store.add("current.game", entry.source, "Bản khác.", "opus", "live")
        store.add("other.game", entry.source, entry.translation, "opus", "live")
        val saved = save(terms = listOf("gate" to "cổng"))
        assertTrue(saved.all)
        assertEquals(mapOf("The gate is shut." to "Cánh cổng đóng rồi."), files.read("other.game")!!.overrides)
        assertEquals("Lantern Road", files.read("other.game")!!.name)
        assertEquals(listOf("gate"), files.terms("other.game").map { it.source })
        assertEquals("Cánh cổng đóng rồi." to true, store.entries("other.game").single().let { it.translation to it.edited })
        assertEquals(emptyMap(), files.read("current.game")!!.overrides)
        assertEquals(emptyList(), files.terms("current.game"))
        assertEquals("Bản khác.", store.entries("current.game").single().translation)
    }

    @Test
    fun `a profile that cannot be read fails the text, not the terms, and the history stays`() {
        files.change("other.game", "") { it.copy(llmNotes = "NOTES") }
        store.add("other.game", entry.source, entry.translation, "opus", "live")
        locked = "profiles"
        val saved = save(terms = listOf("gate" to null))
        assertFalse(saved.text)
        assertTrue(saved.terms)
        assertFalse(saved.all)
        assertFalse(store.entries("other.game").single().edited)
        locked = ""
        assertEquals("NOTES" to emptyMap(), files.read("other.game")!!.let { it.llmNotes to it.overrides })
    }

    @Test
    fun `a glossary that cannot be read fails the terms, not the text`() {
        files.addTerms("other.game", listOf("mill" to null))
        locked = "glossary"
        val saved = save(terms = listOf("gate" to null))
        assertTrue(saved.text)
        assertFalse(saved.terms)
        locked = ""
        assertEquals(listOf("mill"), files.terms("other.game").map { it.source })
    }

    @Test
    fun `terms alone change no translation`() {
        store.add("other.game", entry.source, entry.translation, "opus", "live")
        assertTrue(save(text = "", terms = listOf("gate" to null)).all)
        assertNull(files.read("other.game"))
        assertFalse(store.entries("other.game").single().edited)
    }

    // ---- what is listed for correcting --------------------------------------------------------------------------
    @Test
    fun `of a repeated sentence the first is listed`() {
        fun seg(source: String, text: String?, kind: Kind = Kind.TEXT) = Segment(kind, source, text, 0f, 0f, 9f, 9f)
        val paragraph = seg("Go. Go north.", "Đi. Đi bắc.").copy(sentences = listOf("Go." to "Đi.", "Go north." to "Đi bắc."))
        val shown = listOf(seg("Mira", null, Kind.NAME), seg("Wait.", ""), paragraph, seg("Go  north.", "Lên bắc."), seg("Go.", "Đi thôi."))
        assertEquals(listOf("Go." to "Đi.", "Go north." to "Đi bắc."), correctable(shown).map { it.source to it.translation })
    }

    @Test
    fun `over the game only real corrections count`() {
        val shown = listOf("Go." to "Đi.", "Wait." to "Đợi đã.", "Stop." to "Dừng.", "Run." to "Chạy.", "Hide." to "Trốn.")
            .map { (source, text) -> Segment(Kind.TEXT, source, text, 0f, 0f, 9f, 9f) }
        assertEquals(listOf(Fix("Hide.", "Trốn.", "Nấp đi.")),
            fixes(shown, listOf("…", " Đợi  đã.\n", "", "Chạy.", " Nấp  đi. ")))
    }

    @Test
    fun `what was not saved is named`() {
        fun told(text: Boolean, terms: Boolean, texts: Boolean = true, added: Boolean = true) = Saved(text, terms).failed(texts, added)
        assertEquals(null, told(text = true, terms = true))
        assertEquals("Đã lưu bản dịch. Chưa lưu được thuật ngữ, hãy thử lại.", told(text = true, terms = false))
        assertEquals("Đã lưu thuật ngữ. Chưa lưu được bản dịch, hãy thử lại.", told(text = false, terms = true))
        for (nothing in listOf(told(text = false, terms = false), told(text = false, terms = true, added = false),
            told(text = true, terms = false, texts = false))) assertEquals(NOT_SAVED, nothing)
    }

    // ---- the text being typed -----------------------------------------------------------------------------------
    @Test
    fun `an untouched box follows a new translation`() {
        val draft = CorrectionDraft(entry)
        assertEquals("Cửa đóng.", draft.follow(entry.copy(translation = "Cửa đóng."), box = "Cổng đã đóng.", composing = false))
        assertEquals("Cửa đóng.", draft.entry.translation)
        assertNull(draft.follow(entry.copy(translation = "Cửa đóng."), box = "Cửa đóng.", composing = false))
    }

    @Test
    fun `typed text is never replaced`() {
        val next = entry.copy(translation = "Cửa đóng.")
        for (box in listOf("", "Cổng đã đóng. ", "Cổng đã đón")) {  // cleared, a space, a letter less
            val draft = CorrectionDraft(entry)
            assertNull(draft.follow(next, box, composing = false), "[$box]")
            assertNull(draft.follow(next, box, composing = false), "[$box] again")
        }
        val composing = CorrectionDraft(entry)
        assertNull(composing.follow(next, "Cổng đã đóng.", composing = true))
        assertEquals("Cửa đóng.", composing.follow(next, "Cổng đã đóng.", composing = false))  // the next time
        assertNull(CorrectionDraft(entry).follow(null, "Cổng đã đóng.", composing = false))  // gone from the history
    }

    @Test
    fun `unsaved until it is saved, and what is typed meanwhile is unsaved again`() {
        val draft = CorrectionDraft(entry)
        assertEquals("", draft.correction("Cổng đã đóng.\n"))
        assertTrue(draft.changed("Cổng đã đóng.\n"))
        assertTrue(draft.changed(""))
        assertEquals("", draft.correction(""))
        assertEquals("Cánh cổng đóng.", draft.correction(" Cánh cổng  đóng. "))
        draft.saved("Cánh cổng đóng.", box = "Cánh cổng đóng. ")
        assertTrue(draft.entry.edited)
        assertEquals("", draft.correction("Cánh cổng đóng. "))
        assertFalse(draft.changed("Cánh cổng đóng. "))
        // the history says the same: the box stays as it is, with the space the user may go on after
        assertNull(draft.follow(draft.entry, "Cánh cổng đóng. ", composing = false))
        assertEquals("Cánh cổng đóng. Rồi.", draft.correction("Cánh cổng đóng. Rồi."))
    }

    @Test
    fun `starting over takes the newest translation, not the one the page began with`() {
        val draft = CorrectionDraft(entry)
        draft.follow(entry.copy(translation = "Cửa đóng."), "Cánh cổng", composing = false)
        assertEquals("Cửa đóng.", draft.startOver())
        assertFalse(draft.changed("Cửa đóng."))
    }

    @Test
    fun `a draft made again remembers what the box was given`() {
        val again = CorrectionDraft(entry, given = "Bản trước.")
        assertTrue(again.changed("Cổng"))
        assertEquals("Cổng đã đóng.", again.follow(entry, "Bản trước.", composing = false))
    }

    @Test
    fun `a subtitle is only read`() {
        val draft = CorrectionDraft(entry.copy(kind = "subtitle"))
        assertTrue(draft.readOnly)
        assertEquals("", draft.correction("Khác."))
    }
}
