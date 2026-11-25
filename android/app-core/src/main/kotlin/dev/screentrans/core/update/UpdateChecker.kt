package dev.screentrans.core.update

import com.google.gson.JsonParser
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest

/** Nightly auto-update (spec §2–§3): tag/ref + release asset on GitHub, verified download. */
const val RELEASE_REPO = "ngocanh0202/ScreenTrans"
private const val DAY_MS = 24L * 3600 * 1000

data class UpdateInfo(val sha: String, val assetName: String, val assetUrl: String, val size: Long, val digest: String?)

/** At most one update check per 24h (lastMs is an epoch ms timestamp; 0 = never checked). */
fun shouldCheck(nowMs: Long, lastMs: Long): Boolean = nowMs - lastMs >= DAY_MS

class UpdateChecker(private val open: (String) -> InputStream, private val platform: String = "android") {
    /** The nightly asset when the platform tag moved past [current], else null (silent on any error). */
    fun check(current: BuildInfo): UpdateInfo? {
        if (!current.signed || current.sha == "dev") return null
        return try {
            val ref = json("https://api.github.com/repos/$RELEASE_REPO/git/refs/tags/nightly-$platform")
            val sha = ref["object"].asJsonObject["sha"].asString
            if (sha == current.sha) return null
            val release = json("https://api.github.com/repos/$RELEASE_REPO/releases/tags/nightly-$platform")
            val assetName = if (platform == "android") "ScreenTrans-android.apk" else "ScreenTrans-windows.zip"
            val a = release["assets"].asJsonArray.map { it.asJsonObject }.first { it["name"].asString == assetName }
            UpdateInfo(sha, assetName, a["browser_download_url"].asString, a["size"].asLong,
                // GitHub sends "digest": null for assets uploaded before digests existed: Gson gives a JsonNull
                // (not Kotlin null) and asString would throw, so no update was ever offered
                a["digest"]?.takeUnless { it.isJsonNull }?.asString?.substringAfter(':'))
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
