package dev.screentrans.core.subtitles

import com.google.gson.JsonParser
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.TestFactory
import java.io.File
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class SubtitlesTest {
    private val dir = File(System.getProperty("shared.dir"), "fixtures/subtitles")

    @TestFactory
    fun fileCases(): List<DynamicTest> =
        JsonParser.parseString(File(dir, "file_cases.json").readText()).asJsonObject["cases"].asJsonArray.map { e ->
            val c = e.asJsonObject
            DynamicTest.dynamicTest(c["name"].asString) {
                val text = c["text"].asString
                if (c["error"].asBoolean) {
                    assertFailsWith<SubtitleError> { SubtitleFile.parse(text) }
                } else {
                    val f = SubtitleFile.parse(text)
                    assertEquals(listOf(c["title"].asString, c["exe"].asString, c["version"].asString), listOf(f.title, f.exe, f.version))
                    val want = c["entries"].asJsonArray.map { p -> p.asJsonArray.let { it[0].asString to it[1].asString } }
                    assertEquals(want, f.entries.map { it.en to it.vi })
                }
            }
        }

    @TestFactory
    fun matchCases(): List<DynamicTest> {
        val root = JsonParser.parseString(File(dir, "match_cases.json").readText()).asJsonObject
        val files = root["files"].asJsonObject
        return root["cases"].asJsonArray.map { e ->
            val c = e.asJsonObject
            DynamicTest.dynamicTest(c["name"].asString) {
                val index = SubtitleIndex(SubtitleFile.parse(files[c["file"].asString].toString()))
                val m = index.match(c["visible"].asString)
                val expect = c["expect"]
                if (expect.isJsonNull) {
                    assertNull(m)
                } else {
                    val x = expect.asJsonObject
                    assertNotNull(m)
                    assertEquals(SubtitleMatch(x["entry"].asInt, x["start"].asInt, x["end"].asInt, x["text"].asString), m)
                }
            }
        }
    }

    @Test
    fun `a file written out reads back the same`() {
        val f = SubtitleFile("Game", "game.exe", "1.2", listOf(SubtitleEntry("A\n\nB", "Một\n\nHai")))
        val again = SubtitleFile.parse(f.toJson())
        assertEquals(listOf("Game", "game.exe", "1.2"), listOf(again.title, again.exe, again.version))
        assertEquals(f.entries, again.entries)
    }

    @Test
    fun `very common phrases do not vote`() {
        val entries = (0 until 70).map { SubtitleEntry("I do not know passage number$it here", "Đoạn $it") }
        val index = SubtitleIndex(SubtitleFile("", "", "", entries))
        assertNull(index.match("I do not know what"))
        assertEquals(42, index.match("I do not know passage number42 here")?.entry)
    }

    @Test
    fun `error messages are for the user`() {
        val e = assertFailsWith<SubtitleError> { SubtitleFile.parse("""{"format":"x","version":1,"entries":[]}""") }
        assertTrue("không phải file phụ đề" in e.message!!)
    }
}
