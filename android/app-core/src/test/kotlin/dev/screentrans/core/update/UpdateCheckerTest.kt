package dev.screentrans.core.update

import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertTrue

class UpdateCheckerTest {
    private val sha = "a".repeat(40)

    private fun responses(refSha: String = sha): Map<String, String> = mapOf(
        "https://api.github.com/repos/ngocanh0202/ScreenTrans/git/refs/tags/nightly-android" to """{"object":{"sha":"$refSha"}}""",
        "https://api.github.com/repos/ngocanh0202/ScreenTrans/releases/tags/nightly-android" to
            """{"assets":[{"name":"ScreenTrans-android.apk","browser_download_url":"https://dl/apk","size":123,"digest":"sha256:abc"}]}""",
    )

    private fun checker(json: Map<String, String>) = UpdateChecker({ url ->
        (json[url] ?: throw IOException("404")).byteInputStream()
    })

    private fun payload() = byteArrayOf('P'.code.toByte(), 'K'.code.toByte(), 1, 2, 3)

    private fun hex(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    @Test
    fun `unsigned or dev builds never check`() {
        var calls = 0
        val c = UpdateChecker({ calls++; throw IOException("no") })
        assertNull(c.check(BuildInfo("abc", 1, false)))
        assertNull(c.check(BuildInfo("dev", 0, true)))
        assertEquals(0, calls)
    }

    @Test
    fun `same sha means no update`() {
        assertNull(checker(responses()).check(BuildInfo(sha, 1, true)))
    }

    @Test
    fun `new sha returns the apk asset`() {
        val info = checker(responses()).check(BuildInfo("b".repeat(40), 1, true))!!
        assertEquals("ScreenTrans-android.apk", info.assetName)
        assertEquals("https://dl/apk", info.assetUrl)
        assertEquals(123, info.size)
        assertEquals("abc", info.digest)
        assertEquals(sha, info.sha)
    }

    @Test
    fun `a null or missing digest still offers the update`() {
        for (digest in listOf(""","digest":null""", "")) {
            val json = responses() + ("https://api.github.com/repos/ngocanh0202/ScreenTrans/releases/tags/nightly-android" to
                """{"assets":[{"name":"ScreenTrans-android.apk","browser_download_url":"https://dl/apk","size":123$digest}]}""")
            val info = checker(json).check(BuildInfo("b".repeat(40), 1, true))
            assertEquals("https://dl/apk", info?.assetUrl)
            assertNull(info?.digest)
        }
    }

    @Test
    fun `http or json errors are silent`() {
        assertNull(UpdateChecker({ throw IOException("404") }).check(BuildInfo("b".repeat(40), 1, true)))
        assertNull(UpdateChecker({ "{broken".byteInputStream() }).check(BuildInfo("b".repeat(40), 1, true)))
    }

    @Test
    fun `should check throttles 24h`() {
        val now = 100_000_000_000L
        assertTrue(shouldCheck(now, 0L))
        assertTrue(!shouldCheck(now, now - 3_600_000L))
        assertTrue(shouldCheck(now, now - 86_400_000L))
    }

    @Test
    fun `download verifies digest and magic`(@TempDir dir: File) {
        val p = payload()
        val info = UpdateInfo(sha, "ScreenTrans-android.apk", "https://dl/apk", p.size.toLong(), hex(p))
        val seen = mutableListOf<Pair<Long, Long>>()
        val dest = UpdateChecker({ p.inputStream() }).download(info, dir) { d, t -> seen.add(d to t) }
        assertEquals(p.toList(), dest.readBytes().toList())
        assertTrue(seen.isNotEmpty() && seen.last() == p.size.toLong() to p.size.toLong())
    }

    @Test
    fun `digest mismatch deletes and throws`(@TempDir dir: File) {
        val info = UpdateInfo(sha, "ScreenTrans-android.apk", "https://dl/apk", 3, "0".repeat(64))
        try {
            UpdateChecker({ payload().inputStream() }).download(info, dir)
            throw AssertionError("expected IOException")
        } catch (e: IOException) {
            // expected
        }
        assertEquals(emptyList(), dir.listFiles()!!.toList())
    }

    @Test
    fun `missing PK magic deletes and throws`(@TempDir dir: File) {
        val info = UpdateInfo(sha, "ScreenTrans-android.apk", "https://dl/apk", 4, null)
        try {
            UpdateChecker({ "NOPE".byteInputStream() }).download(info, dir)
            throw AssertionError("expected IOException")
        } catch (e: IOException) {
            // expected
        }
        assertEquals(emptyList(), dir.listFiles()!!.toList())
    }
}
