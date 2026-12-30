package dev.screentrans.core.profile

import org.junit.jupiter.api.Test
import org.junit.jupiter.api.assertThrows
import org.junit.jupiter.api.io.TempDir
import screentrans.text.TermEdit
import java.io.File
import java.io.IOException
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

/** What is on the disk is the user's: whatever cannot be read is never written over. */
class ProfileFilesTest {
    @TempDir
    lateinit var tmp: File
    private var locked: File? = null
    private var replacing = false
    private val said = mutableListOf<String>()
    private val files by lazy {
        ProfileFiles(tmp, { replacing }, { said += it.path }) { if (it == locked) throw IOException("in use") else it.readText() }
    }
    private val profile by lazy { File(tmp, "profiles/other.game.json") }
    private val terms by lazy { File(tmp, "glossary/other.game.json") }

    private fun put(file: File, text: String) = file.apply { parentFile.mkdirs(); writeText(text) }

    @Test
    fun `a change keeps everything else of the profile`() {
        put(profile, Profile("other.game", "Lantern Road", llmNotes = "NOTES").serialize())
        files.change("other.game", "x") { it.copy(scope = "screen") }
        assertEquals(Profile.parse(profile.readText()), Profile("other.game", "Lantern Road", llmNotes = "NOTES", scope = "screen",
            oneShotOcr = "auto"))
        assertEquals(listOf("other.game.json"), profile.parentFile.list()!!.toList())  // no temporary file
    }

    @Test
    fun `a game without a profile gets one with its name`() {
        files.change("new.game", "Lantern Road") { it.copy(scope = "screen") }
        assertEquals("Lantern Road" to "screen", files.read("new.game")!!.let { it.name to it.scope })
    }

    @Test
    fun `a profile that cannot be read now is not replaced`() {
        val before = Profile("other.game", "Lantern Road").serialize()
        put(profile, before)
        locked = profile
        assertThrows<IOException> { files.change("other.game", "") { it.copy(scope = "screen") } }
        assertThrows<IOException> { files.read("other.game") }
        assertEquals(before, profile.readText())
    }

    @Test
    fun `a broken profile is kept beside the new one, and so is the next broken one`() {
        for (broken in listOf("{first", "{second")) {
            put(profile, broken)
            files.change("other.game", "") { it.copy(scope = "screen") }
            assertEquals("screen", files.read("other.game")?.scope)
        }
        assertEquals(listOf(profile.path + ".bad", profile.path + ".bad2"), said)
        assertEquals(setOf("{first", "{second"), profile.parentFile.listFiles()!!.filter { ".bad" in it.name }.map { it.readText() }.toSet())
    }

    @Test
    fun `a profile that did not change is read once, whichever screen asks`() {
        put(profile, Profile("other.game", scope = "screen").serialize()).setLastModified(1_700_000_000_000)
        var reads = 0
        fun another() = ProfileFiles(tmp, { replacing }) { reads++; it.readText() }
        repeat(3) { assertEquals("screen", another().read("other.game")?.scope) }
        assertEquals(1, reads)
        another().change("other.game", "") { it.copy(scope = "region") }
        assertEquals("region", another().read("other.game")?.scope)
        profile.setLastModified(1_700_000_000_000)
        another().read("other.game")
        reads = 0
        replacing = true  // the files change under us: only what is there now counts
        another().read("other.game")
        assertEquals(1, reads)
    }

    @Test
    fun `while a restore replaces the files nothing is changed or moved`() {
        replacing = true
        put(profile, "{half writ")
        put(terms, "{half")
        assertThrows<IOException> { files.read("other.game") }
        assertThrows<IOException> { files.change("other.game", "") { it } }
        assertThrows<IOException> { files.addTerms("other.game", listOf("Mill" to null)) }
        assertEquals("{half writ", profile.readText())
        assertEquals("{half", terms.readText())
    }

    @Test
    fun `new terms join those of the file, the same term again replaces its entry`() {
        put(terms, """{"note": "mine", "entries": [{"source": "Mill", "type": "keep"}, {"source": "Gate", "type": "map", "target": "Cổng"}]}""")
        files.addTerms("other.game", listOf("mill" to "cối xay", "Harbour" to null))
        files.addTerms("other.game", listOf("mill" to "cối xay"))
        assertEquals(listOf(TermEdit.Row("Gate", "Cổng"), TermEdit.Row("Harbour", null), TermEdit.Row("mill", "cối xay")),
            files.terms("other.game"))
        assertTrue("\"mine\"" in terms.readText())
    }

    @Test
    fun `terms that cannot be read are not replaced`() {
        put(terms, """{"entries": [{"source": "Mill", "type": "keep"}]}""")
        locked = terms
        assertThrows<IOException> { files.addTerms("other.game", listOf("Gate" to null)) }
        assertThrows<IOException> { files.terms("other.game") }
        assertTrue("Mill" in terms.readText())
    }

    @Test
    fun `a broken glossary is kept beside the new one`() {
        put(terms, "{broken")
        assertEquals(emptyList(), files.terms("other.game"))
        assertEquals(listOf(terms.path + ".bad"), said)
        assertFalse(terms.exists())
        put(terms, """{"entries": 3}""")
        files.addTerms("other.game", listOf("Gate" to null))
        assertEquals(listOf(TermEdit.Row("Gate", null)), files.terms("other.game"))
        assertEquals(listOf(terms.path + ".bad", terms.path + ".bad2"), said)
        assertEquals("{broken", File(terms.path + ".bad").readText())
        assertEquals("""{"entries": 3}""", File(terms.path + ".bad2").readText())
    }

    @Test
    fun `a write that fails leaves the old file`() {
        val before = Profile("other.game", "Lantern Road").serialize()
        put(profile, before)
        File(profile.path + ".tmp").mkdirs()  // nothing can be written there
        assertThrows<IOException> { files.change("other.game", "") { it.copy(scope = "screen") } }
        assertEquals(before, profile.readText())
    }

    @Test
    fun `nothing is removed before the new file takes its place`() {
        terms.mkdirs()  // a move in two steps removes an empty folder first, one in a single step refuses
        assertThrows<IOException> { files.saveTerms("other.game", emptyList(), listOf(TermEdit.Row("Gate", null))) }
        assertTrue(terms.isDirectory)
        assertEquals(listOf(terms.name), terms.parentFile.list()!!.toList())  // no temporary file
    }

    @Test
    fun `an id cannot lead out of the folders`() {
        assertEquals(File(tmp, "glossary"), files.glossary("../../evil").parentFile)
        assertNull(files.read("../../evil"))
        assertEquals(File(tmp, "glossary/_default.json"), files.glossary(Profile.DEFAULT_ID))
    }

    @Test
    fun `terms added elsewhere since the page read them survive its save`() {
        val gate = TermEdit.Row("Gate", null)
        val bell = TermEdit.Row("bell", "chuông")
        assertEquals(listOf(gate), files.saveTerms("other.game", emptyList(), listOf(gate)))
        files.addTerms("other.game", listOf("Harbour" to "Bến"))
        val held = listOf(gate, bell, TermEdit.Row("Harbour", "Bến"))
        assertEquals(held, files.saveTerms("other.game", listOf(gate), listOf(gate, bell)))
        assertEquals(held, files.terms("other.game"))
    }

    @Test
    fun `terms whose file is gone or broken are saved whole`() {
        val gate = TermEdit.Row("Gate", null)
        val bell = TermEdit.Row("bell", "chuông")
        files.saveTerms("other.game", listOf(gate), listOf(gate, bell))
        assertEquals(listOf(gate, bell), files.terms("other.game"))
        put(terms, "{half")
        files.saveTerms("other.game", listOf(gate), listOf(gate, bell))
        assertEquals(listOf(gate, bell), files.terms("other.game"))
        assertEquals(1, said.size)  // the broken one is kept
    }

    @Test
    fun `terms that cannot be read now are not saved over`() {
        put(terms, """{"entries": []}""")
        locked = terms
        assertThrows<IOException> { files.saveTerms("other.game", emptyList(), listOf(TermEdit.Row("Gate", null))) }
        assertEquals("""{"entries": []}""", terms.readText())
    }

    @Test
    fun `nothing is written for a game without an id`() {
        for (id in listOf("", " ")) {
            assertThrows<IOException> { files.change(id, "x") { it.copy(scope = "screen") } }
            assertThrows<IOException> { files.addTerms(id, listOf("Gate" to null)) }
            assertThrows<IOException> { files.saveTerms(id, emptyList(), listOf(TermEdit.Row("Gate", null))) }
        }
        assertEquals(emptyList(), tmp.walk().filter { it.isFile }.toList())
    }
}
