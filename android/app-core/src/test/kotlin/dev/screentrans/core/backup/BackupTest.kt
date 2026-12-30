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
        backup.restore(zipOf(mapOf("profiles/a.json" to "{}", "shared_prefs/llm_keys.xml" to "<map/>")))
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
    fun `only what a backup holds is restored, the rest of a zip is left out`() {
        val model = File(filesDir, "models/big/1/model.bin").apply { parentFile.mkdirs(); writeText("mine") }
        val others = listOf("models/big/1/model.bin", "models/big/1/.complete", "model/VERSION", "subtitles/a.json", "update/app.apk",
            "restore/moving", "settings.json", "Profiles/a.json", "profiles", "profilesx/a.json", "history.jsonl", "translations.jsonl/a",
            "translations.jsonl.tmp", "shared_prefs/other.xml", "SHARED_PREFS/screentrans.xml", "profiles\u200b/a.json")
        val zip = zipOf(others.associateWith { "theirs" } + ("profiles/a.json" to "{}"))
        backup.restore(zip)
        assertEquals("mine", model.readText())
        assertNull(applied)
        assertEquals(setOf("profiles/a.json", "models/big/1/model.bin"),
            filesDir.walk().filter { it.isFile }.map { it.relativeTo(filesDir).invariantSeparatorsPath }.toSet())
    }

    @Test
    fun `a backup made by v0_8_2 is restored whole`() {
        // Backup.writeZip of v0.8.2: every file of three folders (also a leftover .tmp), two files, the settings
        val old = mapOf("profiles/com.example.game.json" to "{\"id\":\"com.example.game\"}", "profiles/default.json" to "{}",
            "glossary/com.example.game.json" to "{}", "llm/usage.json" to "{}", "llm/usage.json.tmp" to "{",
            "llm/llm_context/com.example.game-0123abcd.json" to "[]", "translations.jsonl" to "{}\n", "corrections.jsonl" to "{}\n")
        backup.restore(zipOf(old + ("shared_prefs/screentrans.xml" to PREFS)))
        assertEquals(old, filesDir.walk().filter { it.isFile }.associate { it.relativeTo(filesDir).invariantSeparatorsPath to it.readText() })
        assertEquals(mapOf("save_history" to false, "dim" to 0.5f), applied)
    }

    @Test
    fun `a zip without the backup structure is rejected`() {
        assertFailsWith<IOException> { backup.restore(zipOf(emptyMap())) }
        assertFailsWith<IOException> { backup.restore(zipOf(mapOf("random.txt" to "x"))) }
        assertFailsWith<IOException> { backup.restore(ByteArrayInputStream("not a zip".toByteArray())) }
    }

    /** Two files the user has now, and a zip that has both. */
    private fun current(): Pair<List<File>, ByteArrayInputStream> {
        val now = listOf("profiles/a.json", "glossary/a.json").map { File(filesDir, it).apply { parentFile.mkdirs(); writeText("now") } }
        return now to zipOf(mapOf("profiles/a.json" to "{}", "glossary/a.json" to "[]", "shared_prefs/screentrans.xml" to PREFS))
    }

    @Test
    fun `a disk that is full at the second file changes nothing`() {
        val (now, zip) = current()
        val full = object : RestoreDisk() {
            var n = 0
            override fun write(file: File, data: ByteArray) {
                if (++n == 2) {
                    file.writeText("c")
                    throw IOException("/data/private.game: no space")
                }
                super.write(file, data)
            }
        }
        val e = assertFailsWith<BackupError> { Backup(filesDir, prefs, full) { applied = it }.restore(zip) }
        assertEquals(listOf("now", "now"), now.map { it.readText() })
        assertNull(applied)
        assertTrue(e.message!!.startsWith("Chưa khôi phục gì"), e.message)
        assertFalse("private" in e.message!!)
        assertEquals(now.toSet(), filesDir.walk().filter { it.isFile }.toSet())  // no leftovers
    }

    @Test
    fun `stopping while the files are put in place is said, each file is whole`() {
        val (now, zip) = current()
        val stops = object : RestoreDisk() {
            var n = 0
            override fun move(from: File, to: File) = if (++n == 2) throw IOException("/data/private.game") else super.move(from, to)
        }
        val e = assertFailsWith<BackupError> { Backup(filesDir, prefs, stops) { applied = it }.restore(zip) }
        assertEquals(listOf("{}", "now"), now.map { it.readText() })
        assertTrue("một phần" in e.message!!, e.message)
        assertFalse("private" in e.message!!)
        assertEquals(now.toSet(), filesDir.walk().filter { it.isFile }.toSet())
    }

    @Test
    fun `profiles alone is a valid backup`() {
        backup.restore(zipOf(mapOf("profiles/game.json" to "{}")))
        assertEquals("{}", File(filesDir, "profiles/game.json").readText())
    }

    @Test
    fun `a restore killed while the files are put in place is known at the next start, and no other one`() {
        val (_, zip) = current()
        val phone = File(tmp, "killed")  // the files as they are when the app is killed
        val seen = mutableListOf<Boolean>()
        val watched = object : RestoreDisk() {
            override fun write(file: File, data: ByteArray) {
                super.write(file, data)
                if (seen.isEmpty()) seen += Backup(filesDir, prefs) {}.interrupted()
            }
            override fun move(from: File, to: File) {
                if (seen.size < 2) seen += Backup(filesDir, prefs) {}.interrupted()  // before the first one, too
                super.move(from, to)
                if (!phone.exists()) filesDir.copyRecursively(phone)
            }
        }
        val b = Backup(filesDir, prefs, watched) { applied = it }
        b.restore(zip)
        assertEquals(listOf(false, true), seen)
        assertFalse(b.interrupted())  // it ended
        val next = Backup(phone, prefs) {}
        assertTrue(next.interrupted())
        next.cleanUp()
        assertFalse(next.interrupted() || File(phone, "restore").exists())
    }

    @Test
    fun `a restore that failed has told it itself`() {
        val stops = object : RestoreDisk() {
            override fun move(from: File, to: File) = throw IOException("x")
        }
        val b = Backup(filesDir, prefs, stops) {}
        assertFailsWith<BackupError> { b.restore(current().second) }
        assertFalse(b.interrupted())
    }
}
