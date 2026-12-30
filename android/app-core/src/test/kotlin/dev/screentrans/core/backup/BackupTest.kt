package dev.screentrans.core.backup

import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

private const val PREFS = "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n" +
    "    <boolean name=\"save_history\" value=\"false\" />\n    <float name=\"dim\" value=\"0.5\" />\n</map>\n"

class BackupTest {
    @TempDir
    lateinit var tmp: File
    private val filesDir by lazy { File(tmp, "files").apply { mkdirs() } }
    private val prefs by lazy { File(tmp, "shared_prefs/screentrans.xml") }
    private var applied: Map<String, Any>? = null
    private val backup by lazy { Backup(filesDir, prefs) { applied = it } }

    private fun fakeData() {
        File(filesDir, "profiles/game.json").apply { parentFile.mkdirs(); writeText("{\"id\":\"game\"}") }
        File(filesDir, "glossary/game.json").apply { parentFile.mkdirs(); writeText("[]") }
        File(filesDir, "llm/usage.json").apply { parentFile.mkdirs(); writeText("{}") }
        File(filesDir, "history/a.jsonl").apply { parentFile.mkdirs(); writeText("{\"ts\":1}\n") }
        File(filesDir, "history/a.jsonl.tmp").writeText("half written")
        File(filesDir, "translations.jsonl").writeText("{\"en\":\"a\"}\n")
        File(filesDir, "corrections.jsonl").writeText("{\"en\":\"b\"}\n")
        File(filesDir, "models/big/model.bin").apply { parentFile.mkdirs(); writeText("not backed up") }
        File(filesDir, "update/app.apk").apply { parentFile.mkdirs(); writeText("not backed up") }
        prefs.parentFile.mkdirs()
        prefs.writeText(PREFS)
    }

    private fun zipOf(entries: Map<String, String>): ByteArrayInputStream {
        val out = ByteArrayOutputStream()
        ZipOutputStream(out).use { zip ->
            for ((name, body) in entries) {
                zip.putNextEntry(ZipEntry(name))
                zip.write(body.toByteArray())
                zip.closeEntry()
            }
        }
        return ByteArrayInputStream(out.toByteArray())
    }

    @Test
    fun `round trip restores every user file and skips models`() {
        fakeData()
        val out = ByteArrayOutputStream()
        backup.writeZip(out)
        val bytes = out.toByteArray()
        val names = mutableListOf<String>()
        java.util.zip.ZipInputStream(ByteArrayInputStream(bytes)).use { zip ->
            var e = zip.nextEntry
            while (e != null) { names += e.name; e = zip.nextEntry }
        }
        assertTrue("profiles/game.json" in names && "glossary/game.json" in names && "llm/usage.json" in names)
        assertTrue("translations.jsonl" in names && "corrections.jsonl" in names && "shared_prefs/screentrans.xml" in names)
        assertTrue("history/a.jsonl" in names)
        assertFalse(names.any { it.endsWith(".tmp") })
        assertFalse(names.any { it.startsWith("models/") || it.startsWith("update/") })

        filesDir.deleteRecursively()
        prefs.delete()
        backup.restore(ByteArrayInputStream(bytes))
        assertEquals("{\"id\":\"game\"}", File(filesDir, "profiles/game.json").readText())
        assertEquals("[]", File(filesDir, "glossary/game.json").readText())
        assertEquals("{}", File(filesDir, "llm/usage.json").readText())
        assertEquals("{\"ts\":1}\n", File(filesDir, "history/a.jsonl").readText())
        assertEquals("{\"en\":\"a\"}\n", File(filesDir, "translations.jsonl").readText())
        assertEquals("{\"en\":\"b\"}\n", File(filesDir, "corrections.jsonl").readText())
        assertEquals(mapOf("save_history" to false, "dim" to 0.5f), applied)
        // Android writes the whole file from memory at the next change: only what the app applies itself lasts
        assertFalse(prefs.exists())
    }

    @Test
    fun `only the app's own settings are read, never another file of the folder`() {
        val result = backup.restore(zipOf(mapOf("profiles/a.json" to "{}", "shared_prefs/llm_keys.xml" to "<map/>")))
        assertNull(result)
        assertNull(applied)
        assertFalse(File(tmp, "shared_prefs").exists())
        assertFalse(File(filesDir, "shared_prefs").exists())
    }

    @Test
    fun `settings that cannot be read stop the restore before the first file`() {
        for (bad in listOf("<map>", "", "<!DOCTYPE map []><map/>", "<map><int name=\"a\" value=\"private\"/></map>")) {
            val e = assertFailsWith<BackupError>(bad) {
                backup.restore(zipOf(mapOf("profiles/a.json" to "{}", "shared_prefs/screentrans.xml" to bad)))
            }
            assertFalse("private" in e.message!!)
            assertFalse(File(filesDir, "profiles/a.json").exists(), bad)
            assertNull(applied)
        }
    }

    @Test
    fun `zip slip entries are rejected and nothing escapes`() {
        val evil = File(tmp, "evil.txt")
        for (name in listOf("../evil.txt", "/abs/evil.txt", "profiles/../../evil.txt")) {
            assertFailsWith<IOException> { backup.restore(zipOf(mapOf(name to "x", "profiles/a.json" to "{}"))) }
            assertFalse(evil.exists(), name)
            assertFalse(File(filesDir, "profiles/a.json").exists(), "partial restore for $name")
        }
    }

    @Test
    fun `a zip without the backup structure is rejected`() {
        assertFailsWith<IOException> { backup.restore(zipOf(emptyMap())) }
        assertFailsWith<IOException> { backup.restore(zipOf(mapOf("random.txt" to "x"))) }
        assertFailsWith<IOException> { backup.restore(ByteArrayInputStream("not a zip".toByteArray())) }
    }

    @Test
    fun `profiles alone is a valid backup`() {
        backup.restore(zipOf(mapOf("profiles/game.json" to "{}")))
        assertEquals("{}", File(filesDir, "profiles/game.json").readText())
    }
}
