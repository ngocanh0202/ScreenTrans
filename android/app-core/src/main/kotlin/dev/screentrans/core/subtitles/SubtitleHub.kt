package dev.screentrans.core.subtitles

import com.google.gson.JsonElement
import com.google.gson.JsonParser
import java.io.ByteArrayInputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.Locale
import java.util.zip.GZIPInputStream

/** Something went wrong with Hugging Face; the message is for the user. */
class SubtitleHubError(message: String) : Exception(message)

/** One game version in the shared repo's index.json (size and sha256 are of the .json.gz). */
data class SubtitleListing(
    val id: String, val title: String, val exe: String, val version: String, val file: String,
    val size: Long, val entries: Int, val sha256: String, val updated: String,
)

/**
 * Subtitles shared on Hugging Face (spec section "Hugging Face"), download side: Android lists and downloads,
 * only the Windows app uploads. Same rules as windows/app/subtitles/hub.py. [http] is a GET: url -> (status, body).
 */
object SubtitleHub {
    const val DEFAULT_REPO = "anhbui02/screentrans-subtitles"
    private const val HF = "https://huggingface.co"
    private const val MAX_DOWNLOAD = 50 * 1024 * 1024

    fun urlGet(url: String): Pair<Int, ByteArray> = try {
        val c = URL(url).openConnection() as HttpURLConnection
        c.connectTimeout = 20_000
        c.readTimeout = 60_000
        try {
            val status = c.responseCode
            val stream = if (status in 200..299) c.inputStream else c.errorStream
            status to (stream?.use { readCapped(it, MAX_DOWNLOAD + 1) } ?: ByteArray(0))
        } finally {
            c.disconnect()
        }
    } catch (e: java.io.IOException) {
        throw SubtitleHubError("Không kết nối được Hugging Face. Kiểm tra mạng rồi thử lại.")
    }

    /** At most [max] bytes (InputStream.readNBytes is Android 13+ only, minSdk is 29). */
    private fun readCapped(input: java.io.InputStream, max: Int): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        val buf = ByteArray(64 * 1024)
        while (out.size() < max) {
            val n = input.read(buf, 0, minOf(buf.size, max - out.size()))
            if (n < 0) break
            out.write(buf, 0, n)
        }
        return out.toByteArray()
    }

    private fun resolve(repo: String, path: String) = "$HF/datasets/$repo/resolve/main/$path"

    fun sizeText(n: Long): String =
        if (n < 1024 * 1024) "${maxOf(1L, Math.round(n / 1024.0))} KB"
        else String.format(Locale.ROOT, "%.1f MB", n / 1024.0 / 1024.0).replace('.', ',')

    private fun check(status: Int, what: String) {
        if (status in 200..299) return
        throw SubtitleHubError("Hugging Face trả lỗi $status khi $what.")
    }

    private fun listing(e: JsonElement): SubtitleListing? {
        if (!e.isJsonObject) return null
        val o = e.asJsonObject
        fun str(k: String) = o[k]?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString
        fun num(k: String) = o[k]?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong
        return SubtitleListing(str("id") ?: return null, str("title") ?: return null, str("exe") ?: return null,
            str("version") ?: return null, str("file") ?: return null, num("size") ?: return null,
            (num("entries") ?: return null).toInt(), str("sha256") ?: return null, str("updated") ?: return null)
    }

    /** The repo's subtitles; empty when the repo has none yet (a missing repo answers 401 without a token). */
    fun fetchIndex(repo: String, http: (String) -> Pair<Int, ByteArray> = ::urlGet): List<SubtitleListing> {
        val (status, body) = http(resolve(repo, "index.json"))
        if (status == 401 || status == 404) return emptyList()
        check(status, "đọc danh sách phụ đề")
        val root = try {
            JsonParser.parseString(String(body, Charsets.UTF_8))
        } catch (e: Exception) {
            throw SubtitleHubError("Danh sách phụ đề trên Hugging Face bị hỏng.")
        }
        val items = root.takeIf { it.isJsonObject }?.asJsonObject?.get("subtitles")?.takeIf { it.isJsonArray } ?: return emptyList()
        return items.asJsonArray.mapNotNull(::listing)
    }

    fun download(listing: SubtitleListing, repo: String, http: (String) -> Pair<Int, ByteArray> = ::urlGet): SubtitleFile {
        val (status, data) = http(resolve(repo, listing.file))
        if (status == 404) throw SubtitleHubError("File phụ đề không còn trên Hugging Face.")
        check(status, "tải phụ đề")
        val sha = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it) }
        if (data.size > MAX_DOWNLOAD || sha != listing.sha256) throw SubtitleHubError("File tải về bị hỏng (sai mã kiểm tra). Thử tải lại.")
        val text = try {
            GZIPInputStream(ByteArrayInputStream(data)).use { String(it.readBytes(), Charsets.UTF_8) }
        } catch (e: java.io.IOException) {
            throw SubtitleHubError("File tải về bị hỏng (không giải nén được).")
        }
        return SubtitleFile.parse(text)
    }
}
