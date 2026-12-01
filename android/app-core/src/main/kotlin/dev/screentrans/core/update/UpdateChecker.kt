package dev.screentrans.core.update

import com.google.gson.JsonParser
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest

/** Check the latest stable release on GitHub and verify the APK download. */
const val RELEASE_REPO = "ngocanh0202/ScreenTrans"
private const val DAY_MS = 24L * 3600 * 1000

data class UpdateInfo(val version: String, val assetName: String, val assetUrl: String, val size: Long, val digest: String?, val notes: String = "")

/** At most one update check per 24h (lastMs is an epoch ms timestamp; 0 = never checked). */
fun shouldCheck(nowMs: Long, lastMs: Long): Boolean = nowMs - lastMs >= DAY_MS

private val versionTag = Regex("""v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)""")

private data class StableVersion(val major: Int, val minor: Int, val patch: Int) : Comparable<StableVersion> {
    override fun compareTo(other: StableVersion): Int =
        compareValuesBy(this, other, StableVersion::major, StableVersion::minor, StableVersion::patch)
}

private fun versionOf(tag: String): StableVersion? {
    val match = versionTag.matchEntire(tag) ?: return null
    val (major, minor, patch) = match.destructured
    return StableVersion(major.toIntOrNull() ?: return null, minor.toIntOrNull() ?: return null, patch.toIntOrNull() ?: return null)
}

class UpdateChecker(private val open: (String) -> InputStream) {
    fun check(current: BuildInfo): UpdateInfo? {
        if (!current.signed || current.sha == "dev") return null
        val installed = versionOf(current.version) ?: return null
        return try {
            val release = json("https://api.github.com/repos/$RELEASE_REPO/releases/latest")
            val tag = release["tag_name"].asString
            val available = versionOf(tag) ?: return null
            if (release["draft"].asBoolean || release["prerelease"].asBoolean || available <= installed) return null
            val assetName = "ScreenTrans-android.apk"
            val a = release["assets"].asJsonArray.map { it.asJsonObject }.first { it["name"].asString == assetName }
            val url = "https://github.com/$RELEASE_REPO/releases/download/$tag/$assetName"
            val size = a["size"].asLong
            if (a["browser_download_url"].asString != url || size <= 0) return null
            UpdateInfo(tag, assetName, url, size,
                // GitHub sends "digest": null for assets uploaded before digests existed: Gson gives a JsonNull
                // (not Kotlin null) and asString would throw, so no update was ever offered
                a["digest"]?.takeUnless { it.isJsonNull }?.asString?.substringAfter(':'),
                // release notes (GitHub body, filled from CHANGELOG by release.yml); shown in the update dialog
                release["body"]?.takeUnless { it.isJsonNull }?.asString ?: "")
        } catch (e: Exception) {
            null
        }
    }

    /** Download to <destDir>/<assetName> via a .part file; verify sha256 (when given) and the PK magic. */
    fun download(info: UpdateInfo, destDir: File, progress: (Long, Long) -> Unit = { _, _ -> }): File {
        destDir.mkdirs()
        val part = File(destDir, info.assetName + ".part")
        val dest = File(destDir, info.assetName)
        val digest = MessageDigest.getInstance("SHA-256")
        var done = 0L
        try {
            open(info.assetUrl).use { input ->
                part.outputStream().use { out ->
                    val buf = ByteArray(1 shl 16)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        digest.update(buf, 0, n)
                        done += n
                        progress(done, info.size)
                    }
                }
            }
            if (info.size > 0 && done != info.size) throw IOException("Kích thước tệp cập nhật không khớp.")
            if (info.digest != null && digest.digest().joinToString("") { "%02x".format(it) } != info.digest) {
                throw IOException("SHA-256 không khớp (file tải hỏng).")
            }
            part.inputStream().use {
                if (it.read() != 'P'.code || it.read() != 'K'.code) throw IOException("File tải không phải zip/APK.")
            }
            if (!part.renameTo(dest)) {
                dest.delete()
                if (!part.renameTo(dest)) throw IOException("cannot save ${dest.name}")
            }
            return dest
        } catch (e: Exception) {
            part.delete()
            dest.delete()
            throw e
        }
    }

    private fun json(url: String) = JsonParser.parseString(open(url).use { it.readBytes().toString(Charsets.UTF_8) }).asJsonObject
}
