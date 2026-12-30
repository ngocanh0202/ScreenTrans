package dev.screentrans.core.model

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock

/** The app's model list on Hugging Face (same file as Windows; models/manifest.py publishes it). */
const val MANIFEST_URL = "https://huggingface.co/anhbui02/screentrans-models/resolve/main/manifest.json"

data class ManifestFile(val path: String, val url: String = "", val sha256: String = "", val size: Long = 0)
data class ManifestModel(val id: String, val version: String, val label: String?, val files: List<ManifestFile>)

/** One row of Settings → Model (port of windows/app/model_catalog.py, rules in shared/fixtures/model_catalog). */
data class ModelRow(
    val id: String, val label: String, val status: String, val version: String?, val latest: String?,
    val download: Long, val deletable: Boolean, val active: Boolean,
)

object ModelCatalog {
    /**
     * The rows' manifest after reading the lists again: an unreadable public list ([publicList] null) keeps the
     * remembered public rows (offline: "Có bản mới" stays known); the private list is the one just read ([privateList]
     * null = unreadable → none). Returns null when nothing was ever read.
     */
    fun refreshLists(previous: List<ManifestModel>?, previousPrivate: Set<String>, publicList: List<ManifestModel>?,
                     privateList: List<ManifestModel>?): Pair<List<ManifestModel>?, Set<String>> {
        val pub = publicList ?: previous?.filter { it.id !in previousPrivate }
        if (pub == null && privateList.isNullOrEmpty()) return null to emptySet()
        return mergeLists(pub.orEmpty(), privateList.orEmpty())
    }

    /** The public list + the private one (labels marked 🔒); a public model keeps its id. Returns the private ids. */
    fun mergeLists(public: List<ManifestModel>, private: List<ManifestModel>): Pair<List<ManifestModel>, Set<String>> {
        val publicIds = public.map { it.id }.toSet()
        val mine = private.filter { it.id !in publicIds }.map { it.copy(label = "🔒 " + (it.label ?: it.id)) }
        return (public + mine) to mine.map { it.id }.toSet()
    }

    fun rows(manifest: List<ManifestModel>, installed: Map<String, List<String>>, bundled: Map<String, String>,
             active: String): List<ModelRow> {
        val byId = manifest.associateBy { it.id }
        val ids = manifest.map { it.id } + ((installed.keys + bundled.keys) - byId.keys).sorted()
        return ids.map { id ->
            val m = byId[id]
            val versions = installed[id].orEmpty()
            val have = versions.toSet() + listOfNotNull(bundled[id])
            val latest = m?.version
            val status = when {
                have.isNotEmpty() && latest != null && latest !in have -> "update"
                have.isNotEmpty() -> if (versions.isNotEmpty() && (latest == null || latest in versions)) "installed" else "bundled"
                else -> "missing"
            }
            val size = if (m != null && (status == "missing" || status == "update")) m.files.sumOf { it.size } else 0L
            ModelRow(id, m?.label ?: id, status, versions.maxOrNull() ?: bundled[id], latest, size,
                versions.isNotEmpty(), id == active)
        }
    }
}

/**
 * Downloaded models under [root]/<id>/<version>/ (".complete" once every file is verified), like the Windows app.
 * [open] reads a URL with an optional Hugging Face token (tests inject one); the token is only ever sent to
 * huggingface.co (see [openFollowing]).
 */
class ModelStore(
    private val root: File,
    /** Reads a URL from a byte on ([httpResume]): what a broken-off download got is kept for the next try. Null: start over. */
    private val resume: ((String, String?, Long) -> Partial)? = null,
    private val freeSpace: (File) -> Long = { Long.MAX_VALUE },
    private val open: (String, String?) -> InputStream = ::httpOpen,
) {
    /** The body from byte [from] on: 0 when the server sends the whole file whatever was asked for. */
    class Partial(val stream: InputStream, val from: Long)

    /**
     * [token]: the private model list (docs/superpowers/specs/2026-11-25-private-model-list-design.md). An entry with a name
     * that must not become a path, or that is broken, is left out; the others stay.
     */
    fun manifest(url: String = MANIFEST_URL, platform: String = "android", token: String? = null): List<ManifestModel> {
        val doc = JsonParser.parseString(open(url, token).use { it.readBytes().toString(Charsets.UTF_8) }).asJsonObject
        return doc["models"].asJsonArray.mapNotNull { entry ->
            try {
                entry.asJsonObject.takeIf { it["platform"]?.asString == platform }?.let(::model)?.takeIf { safe(it) }
            } catch (e: RuntimeException) {  // a field is missing or of another kind
                null
            }
        }
    }

    private fun model(o: JsonObject) = ManifestModel(
        o["id"].asString, o["version"].asString, o["label"]?.asString,
        o["files"].asJsonArray.map { f ->
            val x = f.asJsonObject
            ManifestFile(x["path"].asString, x["url"].asString, x["sha256"].asString, x["size"].asLong)
        },
    )

    /**
     * The path of these names under [root], whoever gave them (a list, the settings, a restored backup); IOException when
     * one is not a plain file name, or when it leads anywhere else.
     */
    private fun inside(vararg names: String): File {
        val file = names.fold(root, ::File)
        if (!names.all(::plainName) || file.canonicalFile != names.fold(root.canonicalFile, ::File)) throw IOException("Tên trong danh sách model không hợp lệ.")
        return file
    }

    /** Listed once: only [download] and [delete] change the folder, and both forget what was listed. */
    fun installed(): Map<String, List<String>> = synchronized(listed) {
        listed[root.path] ?: run {
            var readable = true
            /** Null of a folder that is there: it cannot be read now, which must not be remembered as "none". */
            fun inside(dir: File) = dir.listFiles() ?: emptyArray<File>().also { if (dir.exists()) readable = false }
            inside(root).filter { it.isDirectory }.sortedBy { it.name }
                .associate { m -> m.name to inside(m).filter { File(it, COMPLETE).isFile }.map { it.name }.sorted() }
                .filterValues { it.isNotEmpty() }.also { if (readable) listed[root.path] = it }
        }
    }

    /** The newest complete version of [id], or null. */
    fun dirFor(id: String): File? = installed()[id]?.maxOrNull()?.let { File(File(root, id), it) }

    /**
     * Every file of [m], verified by SHA-256; the old versions are removed afterwards. While the same model is being
     * downloaded this waits, then only what is still missing is.
     */
    fun download(m: ManifestModel, token: String? = null, progress: (Long, Long) -> Unit = { _, _ -> }): File = busy(m.id).withLock {
        if (!safe(m)) throw IOException("Tên trong danh sách model không hợp lệ.")
        val dir = inside(m.id, m.version)
        for (f in m.files) inside(m.id, m.version, *f.path.split('/').toTypedArray())
        fun missing() = m.files.filter { File(dir, it.path).let { f -> !f.isFile || f.length() != it.size } }
        val missing = missing()
        val complete = File(dir, COMPLETE)
        if (missing.isNotEmpty() && complete.exists()) {
            if (!complete.delete()) throw IOException("cannot replace the model")
            forget()
        }
        val total = missing.sumOf { it.size }
        val kept = missing.sumOf { partOf(dir, it).length() }
        dir.mkdirs()
        val free = freeSpace(dir)
        if (free < total - kept) throw IOException("Bộ nhớ không đủ chỗ: cần thêm ${TranslatorCatalog.sizeText(total - kept - free)}.")
        var done = 0L
        for (f in missing) {
            val dest = File(dir, f.path)
            dest.parentFile?.mkdirs()
            val part = partOf(dir, f)
            val digest = MessageDigest.getInstance("SHA-256")
            val buf = ByteArray(1 shl 16)
            try {
                val have = part.length()  // partOf: 0 when nothing of it can be used
                val source = when {
                    have == 0L || resume == null -> resume?.invoke(f.url, token, 0) ?: Partial(open(f.url, token), 0)
                    have == f.size -> Partial(ByteArray(0).inputStream(), have)
                    else -> resume.invoke(f.url, token, have)
                }
                source.stream.use { input ->
                    val goesOn = source.from > 0 && source.from == have
                    if (goesOn) part.inputStream().use { old ->
                        while (true) {
                            val n = old.read(buf)
                            if (n < 0) break
                            digest.update(buf, 0, n)
                        }
                        done += have
                    }
                    java.io.FileOutputStream(part, goesOn).use { out ->
                        while (true) {
                            val n = input.read(buf)
                            if (n < 0) break
                            out.write(buf, 0, n)
                            digest.update(buf, 0, n)
                            done += n
                            progress(done, total)
                        }
                    }
                }
            } catch (e: IOException) {
                if (resume == null) part.delete()
                throw IOException("Tải ${f.path} lỗi (${e.message}). Thử lại sau.", e)
            }
            if (digest.digest().joinToString("") { "%02x".format(it) } != f.sha256) {
                part.delete()
                throw IOException("${f.path}: SHA-256 không khớp (file hỏng hoặc danh sách model đã đổi). Thử lại sau.")
            }
            if (!part.renameTo(dest)) {
                dest.delete()
                if (!part.renameTo(dest)) throw IOException("cannot save ${f.path}")
            }
        }
        if (missing().isNotEmpty()) throw IOException("Danh sách model không hợp lệ.")  // two of its files have one place
        try {
            complete.writeText(m.version)
            File(root, m.id).listFiles().orEmpty().filter { it.isDirectory && it != dir }.forEach { it.deleteRecursively() }
        } finally {
            forget()
        }
        dir
    }

    /** What an earlier download of [f] left; a file that cannot be the beginning of it is deleted. */
    private fun partOf(dir: File, f: ManifestFile) = File(dir, f.path + ".part").also { if (resume == null || it.length() > f.size) it.delete() }

    /** A download of [id] broke off; the next one goes on, or [delete] gives the space back. */
    fun started(id: String): Boolean = dirFor(id) == null &&
        File(root, id).walkBottomUp().any { it.isFile && it.name.endsWith(".part") }

    /** False: some of it is still there, and so is the model in the list, to try again; also while it is being downloaded. */
    fun delete(id: String): Boolean {
        val lock = busy(id)
        if (!lock.tryLock()) return false  // the UI thread does not wait for a download
        try {
            return deleteFiles(id)
        } finally {
            lock.unlock()
        }
    }

    private fun deleteFiles(id: String): Boolean {
        val dir = try {
            inside(id)
        } catch (e: IOException) {
            return false  // no model has that name
        }
        try {
            val gone = dir.walkBottomUp().filter { it.isFile && it.name != COMPLETE }.fold(true) { all, file -> file.delete() && all }
            return gone && dir.deleteRecursively()
        } finally {
            forget()
        }
    }

    /** Held while the files of a model are changed. */
    private fun busy(id: String) = synchronized(locks) { locks.getOrPut(File(root, id).path) { ReentrantLock() } }

    private fun forget() = synchronized(listed) { listed.remove(root.path) }

    /** One step of a download: the server redirected, or here is the body. */
    sealed class Hop {
        data class Redirect(val location: String) : Hop()
        class Body(val stream: InputStream) : Hop()
    }

    companion object {
        const val COMPLETE = ".complete"

        private fun safe(m: ManifestModel) = plainName(m.id) && plainName(m.version) &&
            m.files.all { f -> f.path.split('/').all(::plainName) && !f.path.equals(COMPLETE, ignoreCase = true) }

        /** The name of one file or folder: no way to another folder, on Windows neither. */
        private fun plainName(name: String) =
            name.isNotEmpty() && name != "." && name != ".." && name.none { it in "/\\:" || it.isISOControl() }

        private val locks = HashMap<String, ReentrantLock>()  // by folder, for the same reason as below
        private val listed = HashMap<String, Map<String, List<String>>>()  // by folder; every screen makes its own instance

        private const val HF_HOST = "huggingface.co"
        private const val MAX_REDIRECTS = 5

        fun privateManifestUrl(repo: String): String =
            "https://$HF_HOST/${repo.trim().trim('/')}/resolve/main/manifest.json"

        /** The Authorization header for [url]: only https to huggingface.co, never a CDN a file redirects to. */
        fun authFor(url: String, token: String?): String? {
            if (token.isNullOrEmpty()) return null
            val u = runCatching { URL(url) }.getOrNull() ?: return null
            return if (u.protocol == "https" && u.host == HF_HOST) "Bearer $token" else null
        }

        /** Follows redirects by hand (max [MAX_REDIRECTS]), deciding the token per hop with [authFor]. */
        fun openFollowing(url: String, token: String?, hop: (String, String?) -> Hop): InputStream {
            if (!token.isNullOrEmpty() && !url.startsWith("https://")) {
                throw IOException("Hugging Face token over plain http refused ($url): https only.")
            }
            var current = url
            repeat(MAX_REDIRECTS + 1) {
                when (val h = hop(current, authFor(current, token))) {
                    is Hop.Body -> return h.stream
                    is Hop.Redirect -> current = URL(URL(current), h.location).toString()
                }
            }
            throw IOException("Too many redirects ($url).")
        }

        fun httpOpen(url: String, token: String? = null): InputStream = request(url, token, 0) {}

        /** From byte [from] on when the server can, else (also when it has no such byte) the whole file. */
        fun httpResume(url: String, token: String?, from: Long): Partial {
            var code = 0
            val body = try {
                request(url, token, from) { code = it }
            } catch (e: IOException) {
                if (code != 416 || from == 0L) throw e
                return Partial(httpOpen(url, token), 0)
            }
            return Partial(body, if (code == 206) from else 0)
        }

        private fun request(url: String, token: String?, from: Long, answered: (Int) -> Unit) = openFollowing(url, token) { hop, auth ->
            (URL(hop).openConnection() as HttpURLConnection).run {
                connectTimeout = 30_000
                readTimeout = 60_000
                instanceFollowRedirects = false  // Hugging Face "resolve" URLs redirect to its file CDN: no token there
                if (auth != null) setRequestProperty("Authorization", auth)
                if (from > 0) setRequestProperty("Range", "bytes=$from-")
                val code = responseCode
                answered(code)
                val location = getHeaderField("Location")
                when {
                    code in 300..399 && location != null -> { disconnect(); Hop.Redirect(location) }
                    code !in 200..299 -> { disconnect(); throw IOException("HTTP $code") }
                    else -> Hop.Body(inputStream)
                }
            }
        }
    }
}
