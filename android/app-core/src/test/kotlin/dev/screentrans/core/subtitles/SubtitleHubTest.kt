package dev.screentrans.core.subtitles

import org.junit.jupiter.api.Test
import java.io.ByteArrayOutputStream
import java.security.MessageDigest
import java.util.zip.GZIPOutputStream
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertTrue

/** Same cases as windows/tests/test_subtitles_hub.py (download side: Android does not upload). */
class SubtitleHubTest {
    private val repo = "someone/screentrans-subtitles"
    private val indexUrl = "https://huggingface.co/datasets/$repo/resolve/main/index.json"
    private val other = """{"id": "other.exe/1.0", "title": "Other", "exe": "other.exe", "version": "1.0",
        "file": "files/other.exe/1.0.json.gz", "size": 2048, "entries": 12, "sha256": "ab", "updated": "2026-12-01"}"""

    private fun http(routes: Map<String, Pair<Int, ByteArray>>): (String) -> Pair<Int, ByteArray> =
        { url -> routes[url] ?: (404 to "not found".toByteArray()) }

    @Test
    fun `the index lists games and skips broken items`() {
        val body = """{"version": 1, "subtitles": [$other, {"id": 3}, "x"]}""".toByteArray()
        assertEquals(listOf(SubtitleListing("other.exe/1.0", "Other", "other.exe", "1.0", "files/other.exe/1.0.json.gz",
            2048, 12, "ab", "2026-12-01")), SubtitleHub.fetchIndex(repo, http(mapOf(indexUrl to (200 to body)))))
        assertEquals(emptyList(), SubtitleHub.fetchIndex(repo, http(emptyMap())))
        assertEquals(emptyList(), SubtitleHub.fetchIndex(repo, http(mapOf(indexUrl to (401 to ByteArray(0))))))
    }

    @Test
    fun `download checks the file`() {
        val json = """{"format": "screentrans-subtitles", "version": 1, "entries": [{"en": "Hi there.", "vi": "Chào."}]}"""
        val data = ByteArrayOutputStream().also { GZIPOutputStream(it).use { gz -> gz.write(json.toByteArray()) } }.toByteArray()
        val sha = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
        val listing = SubtitleListing("a.exe/1", "A", "a.exe", "1", "files/a.exe/1.json.gz", data.size.toLong(), 1, sha, "2026-12-22")
        val url = "https://huggingface.co/datasets/$repo/resolve/main/files/a.exe/1.json.gz"
        assertEquals(listOf(SubtitleEntry("Hi there.", "Chào.")), SubtitleHub.download(listing, repo, http(mapOf(url to (200 to data)))).entries)
        val e = assertFailsWith<SubtitleHubError> { SubtitleHub.download(listing, repo, http(mapOf(url to (200 to data + 1)))) }
        assertTrue("hỏng" in e.message!!)
    }

    @Test
    fun `sizes read like the Windows list`() {
        assertEquals(listOf("1 KB", "342 KB", "1,2 MB"), listOf(512L, 350_000L, 1_300_000L).map(SubtitleHub::sizeText))
    }
}
