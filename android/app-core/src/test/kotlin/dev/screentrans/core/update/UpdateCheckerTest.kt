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
    private val latest = "https://api.github.com/repos/ngocanh0202/ScreenTrans/releases/latest"
    private val tag = "v0.10.0"
    private val asset = "https://github.com/ngocanh0202/ScreenTrans/releases/download/$tag/ScreenTrans-android.apk"
    private val installed = BuildInfo(sha, 1, true, "v0.9.9")

    private fun responses(version: String = tag, draft: Boolean = false, prerelease: Boolean = false,
                          digest: String = ",\"digest\":\"sha256:abc\""): Map<String, String> = mapOf(
        latest to """{"tag_name":"$version","draft":$draft,"prerelease":$prerelease,
            "assets":[{"name":"ScreenTrans-android.apk","browser_download_url":"$asset","size":123$digest}]}""",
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
        assertNull(c.check(installed.copy(signed = false)))
        assertNull(c.check(installed.copy(version = "dev")))
        assertNull(c.check(installed.copy(sha = "dev")))
        assertEquals(0, calls)
    }

    @Test
    fun `same or older release is skipped`() {
        for (version in listOf(tag, "v0.11.0", "v1.0.0")) {
            assertNull(checker(responses()).check(installed.copy(version = version)))
        }
    }

    @Test
    fun `higher stable version returns the apk asset`() {
        val info = checker(responses()).check(installed)!!
        assertEquals("ScreenTrans-android.apk", info.assetName)
        assertEquals(asset, info.assetUrl)
        assertEquals(123L, info.size)
        assertEquals("abc", info.digest)
        assertEquals(tag, info.version)
    }

    @Test
    fun `preview or draft releases are skipped`() {
        for (release in listOf(responses("nightly-android"), responses("v2.0.0-rc.1"),
                               responses(draft = true), responses(prerelease = true))) {
            assertNull(checker(release).check(installed))
        }
    }

    @Test
    fun `a null or missing digest still offers the update`() {
        for (digest in listOf(""","digest":null""", "")) {
            val info = checker(responses(digest = digest)).check(installed)
            assertEquals(asset, info?.assetUrl)
            assertNull(info?.digest)
        }
    }

    @Test
    fun `http or json errors are silent`() {
        assertNull(UpdateChecker({ throw IOException("404") }).check(installed))
        assertNull(UpdateChecker({ "{broken".byteInputStream() }).check(installed))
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
        val info = UpdateInfo(tag, "ScreenTrans-android.apk", "https://dl/apk", payload().size.toLong(), "0".repeat(64))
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
