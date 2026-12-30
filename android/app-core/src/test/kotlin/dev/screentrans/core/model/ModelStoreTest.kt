package dev.screentrans.core.model

import com.google.gson.JsonParser
import org.junit.jupiter.api.Assumptions
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.TestFactory
import org.junit.jupiter.api.io.TempDir
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith
import kotlin.test.assertFalse
import kotlin.test.assertTrue

class ModelStoreTest {
    @TestFactory
    fun catalog(): List<DynamicTest> {
        val file = File(System.getProperty("shared.dir"), "fixtures/model_catalog/catalog.json")
        return JsonParser.parseString(file.readText()).asJsonArray.map { it.asJsonObject }.map { c ->
            DynamicTest.dynamicTest(c["name"].asString) {
                val manifest = c["manifest"].asJsonArray.map { it.asJsonObject }.map { m ->
                    ManifestModel(m["id"].asString, m["version"].asString, m["label"]?.asString,
                        m["files"].asJsonArray.mapIndexed { i, f -> ManifestFile("f$i", size = f.asJsonObject["size"].asLong) })
                }
                val installed = c["installed"].asJsonObject.entrySet().associate { (k, v) -> k to v.asJsonArray.map { it.asString } }
                val bundled = c["bundled"].asJsonObject.entrySet().associate { (k, v) -> k to v.asString }
                val exp = c["rows"].asJsonArray.map { it.asJsonObject }.map { r ->
                    ModelRow(r["id"].asString, r["label"].asString, r["status"].asString,
                        r["version"].takeIf { !it.isJsonNull }?.asString, r["latest"].takeIf { !it.isJsonNull }?.asString,
                        r["download"].asLong, r["deletable"].asBoolean, r["active"].asBoolean)
                }
                assertEquals(exp, ModelCatalog.rows(manifest, installed, bundled, c["active"].asString))
            }
        }
    }

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    private val files = mapOf("enc.onnx" to "weights".repeat(50).toByteArray(), "sub/vocab.json" to "{}".toByteArray())

    private fun model(version: String, badSha: Boolean = false) = ManifestModel("st", version, "ST",
        files.map { (p, b) -> ManifestFile(p, "https://x/$p", if (badSha) "0".repeat(64) else sha(b), b.size.toLong()) })

    private val manifestJson = """{"version":1,"models":[
        {"id":"st","platform":"android","version":"2","label":"ST","files":[{"path":"a","url":"u","sha256":"${"0".repeat(64)}","size":3}]},
        {"id":"st","platform":"windows","version":"2","files":[]}]}"""

    private fun store(dir: File) = ModelStore(dir) { url, _ ->
        if (url.endsWith("manifest.json")) manifestJson.byteInputStream()
        else files.getValue(url.removePrefix("https://x/")).inputStream()
    }

    @Test
    fun `download verifies, marks complete, lists, replaces old versions, deletes`(@TempDir dir: File) {
        val s = store(dir)
        val progress = mutableListOf<Long>()
        val v1 = s.download(model("1")) { done, _ -> progress.add(done) }
        assertEquals(files.getValue("sub/vocab.json").toList(), File(v1, "sub/vocab.json").readBytes().toList())
        assertEquals(mapOf("st" to listOf("1")), s.installed())
        assertEquals(files.values.sumOf { it.size }.toLong(), progress.last())
        val v2 = s.download(model("2"))
        assertFalse(v1.exists())
        assertEquals(v2, s.dirFor("st"))
        s.delete("st")
        assertEquals(emptyMap(), s.installed())
    }

    @Test
    fun `the folder is listed once until a model comes or goes, for every screen`(@TempDir dir: File) {
        assertEquals(emptyMap(), store(dir).installed())
        store(dir).download(model("1"))
        assertEquals(setOf("st"), store(dir).installed().keys)
        File(dir, "st/1/.complete").delete()  // nobody else changes the folder: this shows that it is not listed again
        assertEquals(setOf("st"), store(dir).installed().keys)
        store(dir).delete("st")
        assertEquals(emptyMap(), store(dir).installed())
    }

    @Test
    fun `a folder that cannot be listed now is looked at again`(@TempDir dir: File) {
        store(dir).download(model("1"))
        val moody = object : File(dir.path) {
            var fails = true
            override fun listFiles(): Array<File>? = if (fails) null else super.listFiles()
        }
        assertEquals(emptyMap(), store(moody).installed())
        moody.fails = false
        assertEquals(setOf("st"), store(moody).installed().keys)
    }

    @Test
    fun `a deletion that fails is said, and the model stays in the list to try again`(@TempDir dir: File) {
        val v1 = store(dir).download(model("1"))
        File(v1, "sub/vocab.json").inputStream().use {  // Windows keeps an open file
            Assumptions.assumeTrue(System.getProperty("os.name").startsWith("Windows"))
            assertFalse(store(dir).delete("st"))
            assertEquals(setOf("st"), store(dir).installed().keys)
        }
        assertTrue(store(dir).delete("st"))
        assertEquals(emptyMap(), store(dir).installed())
        assertTrue(store(dir).delete("st"))  // nothing there
    }

    @Test
    fun `a wrong checksum leaves nothing installed`(@TempDir dir: File) {
        val s = store(dir)
        assertFailsWith<IOException> { s.download(model("1", badSha = true)) }
        assertEquals(emptyMap(), s.installed())
        assertTrue(dir.walk().none { it.name.endsWith(".part") })
    }

    @Test
    fun `manifest keeps this platform only`(@TempDir dir: File) {
        val m = store(dir).manifest("https://hf/manifest.json")
        assertEquals(listOf("st" to "2"), m.map { it.id to it.version })
        assertEquals("ST", m.single().label)
    }

    // ---- one model at a time --------------------------------------------------------------------------------------
    /** As if the first request were slow: it waits for [other], at most half a second. */
    private fun slow(dir: File, opened: MutableList<String>, begun: CountDownLatch, other: CountDownLatch) = ModelStore(dir) { url, _ ->
        val first = synchronized(opened) { opened += url; opened.size == 1 }
        if (first) {
            begun.countDown()
            other.await(500, TimeUnit.MILLISECONDS)
        } else other.countDown()
        files.getValue(url.removePrefix("https://x/")).inputStream()
    }

    @Test
    fun `two downloads of one model at once end with all of its files`(@TempDir dir: File) {
        val opened = mutableListOf<String>()
        val (begun, other) = CountDownLatch(1) to CountDownLatch(1)
        val pool = Executors.newFixedThreadPool(2)
        val one = pool.submit(Callable { slow(dir, opened, begun, other).download(model("1")) })
        begun.await()
        val two = pool.submit(Callable { slow(dir, opened, begun, other).download(model("1")) })
        assertEquals(one.get(), two.get())
        pool.shutdown()
        assertEquals(files.keys.map { "https://x/$it" }, opened)  // the second one found the files of the first
        for ((path, bytes) in files) assertEquals(bytes.toList(), File(one.get(), path).readBytes().toList())
        assertEquals(setOf("st"), store(dir).installed().keys)
        assertTrue(dir.walk().none { it.name.endsWith(".part") })
    }

    @Test
    fun `a model being downloaded is not deleted, and nobody waits for it`(@TempDir dir: File) {
        val (begun, other) = CountDownLatch(1) to CountDownLatch(1)
        val pool = Executors.newSingleThreadExecutor()
        val download = pool.submit(Callable { slow(dir, mutableListOf(), begun, other).download(model("1")) })
        begun.await()
        assertFalse(store(dir).delete("st"))
        assertFalse(download.isDone)
        download.get()
        pool.shutdown()
        assertEquals(setOf("st"), store(dir).installed().keys)
        assertTrue(store(dir).delete("st"))
    }

    @Test
    fun `a model with a missing file is not installed`(@TempDir dir: File) {
        val v1 = store(dir).download(model("1"))
        File(v1, "enc.onnx").delete()
        assertFailsWith<IOException> { store(dir).download(model("1", badSha = true)) }
        assertEquals(emptyMap(), store(dir).installed())
        assertFalse(File(v1, ".complete").exists())
        // nor one whose list has two names for one place
        val twice = model("1").let { it.copy(files = it.files + it.files[0].copy(path = "enc.onnx.part", url = "https://x/sub/vocab.json",
            sha256 = it.files[1].sha256, size = it.files[1].size)) }
        assertFailsWith<IOException> { store(dir).download(twice.copy(files = twice.files.reversed())) }
        assertEquals(emptyMap(), store(dir).installed())
        store(dir).download(model("1"))
        assertEquals(setOf("st"), store(dir).installed().keys)
    }

    // ---- names from a list, the settings or a backup become paths only inside the folder of their model ---------------
    /** Not one name of a folder. */
    private val badNames = listOf("", ".", "..", "../x", "/x", "x/", "a/b", "a/../../x", "..\\x", "a\\b", "C:", "C:x", "a:b", "a\nb",
        "a\u0000", "\u007f", "a\u0085")
    private val badPaths = badNames - "a/b" + listOf("a//b", "a/./b", "sub/..", "sub/../../../x", "/data/x", "C:/x", ".complete", ".COMPLETE")

    private fun entry(id: Any?, version: Any?, vararg paths: Any?) = mapOf("id" to id, "platform" to "android", "version" to version,
        "files" to paths.map { mapOf("path" to it, "url" to "u", "sha256" to "0", "size" to 1) })

    private fun listed(vararg models: Any?) = ModelStore(File("unused")) { _, _ ->
        com.google.gson.GsonBuilder().serializeNulls().create().toJson(mapOf("models" to models.toList())).byteInputStream()
    }.manifest("https://hf/manifest.json").map { it.id }

    @Test
    fun `an entry with a name that is no plain file name is left out, the others stay`() {
        val good = entry("good", "1.0-b", "sub/vocab.json", "..a", "b..", "...", "Tiếng Việt ．．.bin")
        for (bad in badNames) {
            assertEquals(listOf("good"), listed(entry(bad, "1", "f"), good), "id [$bad]")
            assertEquals(listOf("good"), listed(good, entry("bad", bad, "f")), "version [$bad]")
        }
        for (bad in badPaths) assertEquals(listOf("good"), listed(entry("bad", "1", "f", bad), good), "path [$bad]")
        for (broken in listOf(entry(null, "1"), entry("bad", null), entry("bad", "1", null), "text", mapOf("platform" to "android"))) {
            assertEquals(listOf("good"), listed(broken, good), "$broken")
        }
    }

    @Test
    fun `nothing outside the folder of the model is written or deleted, whoever gives the name`(@TempDir tmp: File) {
        val root = File(tmp, "files/models")
        val s = store(root)
        s.download(model("1"))
        val others = listOf("files/profiles/game.json", "prefs.xml", "files/models/other/1/a").map { File(tmp, it) }
        for (f in others) f.apply { parentFile.mkdirs(); writeText("mine") }
        fun all() = tmp.walk().filter { it.isFile }.map { it.path }.toSet()
        val before = all()
        val file = model("1").files.first()
        for (bad in badNames) {
            assertFailsWith<IOException>("id [$bad]") { s.download(ManifestModel(bad, "1", null, listOf(file))) }
            assertFailsWith<IOException>("version [$bad]") { s.download(ManifestModel("st", bad, null, listOf(file))) }
            assertFalse(s.delete(bad), "delete [$bad]")
            assertEquals(null, s.dirFor(bad))
        }
        for (bad in badPaths) {
            assertFailsWith<IOException>("path [$bad]") { s.download(ManifestModel("st", "1", null, listOf(file.copy(path = bad)))) }
        }
        assertEquals(before, all())
        assertTrue(others.all { it.readText() == "mine" })
        assertEquals(setOf("st"), s.installed().keys)
    }

    @Test
    fun `a link inside the folder leads nowhere else`(@TempDir tmp: File) {
        val root = File(tmp, "models").apply { mkdirs() }
        val mine = File(tmp, "mine").apply { mkdirs() }
        val kept = File(mine, "1/enc.onnx").apply { parentFile.mkdirs(); writeText("mine") }
        try {
            java.nio.file.Files.createSymbolicLink(File(root, "st").toPath(), mine.toPath())
        } catch (e: Exception) {
            Assumptions.abort<Unit>("no links here")  // Windows asks for a right; the CI has them
        }
        assertFailsWith<IOException> { store(root).download(model("1")) }
        assertFalse(store(root).delete("st"))
        assertEquals("mine", kept.readText())
        // the folder of all models may itself be reached through one, as Android's /data/user/0
        val same = File(tmp, "same").also { java.nio.file.Files.createSymbolicLink(it.toPath(), File(tmp, "real").apply { mkdirs() }.toPath()) }
        assertTrue(File(store(same).download(model("1")), "enc.onnx").isFile)
        assertTrue(store(same).delete("st"))
    }

    // ---- private model list: the token goes to huggingface.co only ----------------------------------------
    private val hf = "https://huggingface.co/me/screentrans-models-private/resolve/main/"

    @Test
    fun `token only for huggingface co over https`() {
        assertEquals("Bearer t", ModelStore.authFor(hf + "manifest.json", "t"))
        assertEquals(null, ModelStore.authFor("https://cas-bridge.xethub.hf.co/f?sig=1", "t"))
        assertEquals(null, ModelStore.authFor("http://huggingface.co/x", "t"))
        assertEquals(null, ModelStore.authFor(hf + "manifest.json", null))
        assertEquals(null, ModelStore.authFor(hf + "manifest.json", ""))
    }

    @Test
    fun `token is not sent after a redirect`() {
        val cdn = "https://cas-bridge.xethub.hf.co/file?sig=1"
        val seen = mutableListOf<Pair<String, String?>>()
        val body = ModelStore.openFollowing(hf + "m/enc.onnx", "t") { url, auth ->
            seen.add(url to auth)
            if (url == cdn) ModelStore.Hop.Body("w".byteInputStream()) else ModelStore.Hop.Redirect(cdn)
        }.readBytes().toString(Charsets.UTF_8)
        assertEquals("w", body)
        assertEquals(listOf(hf + "m/enc.onnx" to "Bearer t", cdn to null), seen)
    }

    @Test
    fun `relative redirects resolve and too many redirects fail`() {
        val seen = mutableListOf<String>()
        ModelStore.openFollowing(hf + "a", "t") { url, _ ->
            seen.add(url)
            if (url.endsWith("/b")) ModelStore.Hop.Body("b".byteInputStream())
            else ModelStore.Hop.Redirect("/me/screentrans-models-private/resolve/main/b")
        }
        assertEquals(listOf(hf + "a", hf + "b"), seen)
        assertFailsWith<IOException> { ModelStore.openFollowing(hf + "a", "t") { _, _ -> ModelStore.Hop.Redirect(hf + "a") } }
        assertFailsWith<IOException> { ModelStore.openFollowing("http://huggingface.co/x", "t") { _, _ -> ModelStore.Hop.Body("".byteInputStream()) } }
    }

    @Test
    fun `download passes the token for private models only`(@TempDir dir: File) {
        val tokens = mutableListOf<String?>()
        val s = ModelStore(dir) { url, token ->
            tokens.add(token)
            files.getValue(url.removePrefix("https://x/")).inputStream()
        }
        s.download(model("1"))
        s.download(model("2"), token = "t")
        assertEquals(listOf(null, null, "t", "t"), tokens)
        assertEquals(hf + "manifest.json", ModelStore.privateManifestUrl(" me/screentrans-models-private "))
    }

    @Test
    fun `merge lists marks private models and keeps the public one on a clash`() {
        val pub = listOf(ManifestModel("opus-mt-en-vi", "1", "opus", emptyList()), ManifestModel("screentrans-en-vi", "2", "ST", emptyList()))
        val priv = listOf(ManifestModel("screentrans-en-vi", "9", "Fake", emptyList()),
            ManifestModel("screentrans-games", "3", "Model chung các game (riêng tư)", emptyList()),
            ManifestModel("screentrans-g-v1", "4", null, emptyList()))
        val (merged, privateIds) = ModelCatalog.mergeLists(pub, priv)
        assertEquals(listOf("opus-mt-en-vi" to "opus", "screentrans-en-vi" to "ST",
            "screentrans-games" to "🔒 Model chung các game (riêng tư)", "screentrans-g-v1" to "🔒 screentrans-g-v1"),
            merged.map { it.id to it.label })
        assertEquals(setOf("screentrans-games", "screentrans-g-v1"), privateIds)
    }

    @Test
    fun `refresh keeps the previous public list when offline`() {
        val pub = listOf(ManifestModel("screentrans-en-vi", "2", "ST", emptyList()))
        val priv = listOf(ManifestModel("screentrans-games", "3", "Chung", emptyList()))
        val (online, ids) = ModelCatalog.refreshLists(null, emptySet(), pub, priv)
        assertEquals(setOf("screentrans-games"), ids)
        // offline, no token (private list empty): the remembered public rows stay ("Có bản mới" still known)
        val (offline, ids2) = ModelCatalog.refreshLists(online, ids, null, emptyList())
        assertEquals(listOf("screentrans-en-vi"), offline!!.map { it.id })
        assertEquals(emptySet(), ids2)
        // offline, token still fine: remembered public rows + the private list
        val (both, _) = ModelCatalog.refreshLists(online, ids, null, priv)
        assertEquals(listOf("screentrans-en-vi", "screentrans-games"), both!!.map { it.id })
        // never read anything: nothing to show from the network
        assertEquals(null, ModelCatalog.refreshLists(null, emptySet(), null, null).first)
    }

    // ---- a big file: resumed, and only when it fits ---------------------------------------------------------------
    private val big = ByteArray(300_000) { (it % 251).toByte() }
    private val bigModel = ManifestModel("big", "1", null, listOf(ManifestFile("m.gguf", "https://x/m.gguf", sha(big), big.size.toLong())))

    /** A server that breaks off after [cut] bytes of an answer once; [ranges] false: it always sends the whole file. */
    private inner class Big(var cut: Int? = null, val ranges: Boolean = true) {
        val asked = mutableListOf<Long>()
        fun open(from: Long): ModelStore.Partial {
            asked += from
            val start = if (ranges) from.toInt() else 0
            val all = big.copyOfRange(start, big.size).inputStream()
            val end = cut.also { cut = null } ?: return ModelStore.Partial(all, start.toLong())
            return ModelStore.Partial(object : java.io.InputStream() {
                var left = end
                override fun read() = error("not used")
                override fun read(b: ByteArray, off: Int, len: Int): Int {
                    if (left == 0) throw IOException("connection reset")
                    return all.read(b, off, minOf(len, left)).also { left -= it }
                }
            }, start.toLong())
        }
        fun store(dir: File, free: Long = Long.MAX_VALUE) =
            ModelStore(dir, resume = { _, _, from -> open(from) }, freeSpace = { free }) { _, _ -> error("not used") }
    }

    @Test
    fun `a download that broke off goes on where it stopped`(@TempDir dir: File) {
        val server = Big(cut = 200_000)
        val store = server.store(dir)
        assertFailsWith<IOException> { store.download(bigModel) }
        assertTrue(store.started("big"))
        assertEquals(null, store.dirFor("big"))
        val told = mutableListOf<Pair<Long, Long>>()
        store.download(bigModel) { done, total -> told += done to total }
        assertEquals(listOf(0L, 200_000L), server.asked)
        assertTrue(told.first().first > 200_000)
        assertEquals(300_000L to 300_000L, told.last())
        assertTrue(big.contentEquals(File(store.dirFor("big")!!, "m.gguf").readBytes()))
        assertFalse(store.started("big"))
    }

    @Test
    fun `a server that sends the whole file again starts it over`(@TempDir dir: File) {
        val server = Big(cut = 200_000, ranges = false)
        val store = server.store(dir)
        assertFailsWith<IOException> { store.download(bigModel) }
        assertTrue(big.contentEquals(File(store.download(bigModel), "m.gguf").readBytes()))
    }

    @Test
    fun `a damaged or too long part is not kept`(@TempDir dir: File) {
        val part = File(dir, "big/1/m.gguf.part").apply { parentFile.mkdirs() }
        val server = Big()
        val store = server.store(dir)
        part.writeBytes(ByteArray(1000))
        assertFailsWith<IOException> { store.download(bigModel) }  // the hash of the whole file
        assertFalse(part.exists())
        part.writeBytes(ByteArray(big.size + 1))
        store.download(bigModel)
        assertEquals(listOf(1000L, 0L), server.asked)
    }

    @Test
    fun `a part that is complete is only checked`(@TempDir dir: File) {
        File(dir, "big/1/m.gguf.part").apply { parentFile.mkdirs() }.writeBytes(big)
        val server = Big()
        server.store(dir).download(bigModel)
        assertEquals(emptyList(), server.asked)
    }

    @Test
    fun `too little space is said before anything is asked for`(@TempDir dir: File) {
        val server = Big()
        val store = server.store(dir, free = 250_000)
        assertTrue("không đủ chỗ" in assertFailsWith<IOException> { store.download(bigModel) }.message!!)
        assertEquals(emptyList(), server.asked)
        File(dir, "big/1/m.gguf.part").apply { parentFile.mkdirs() }.writeBytes(big.copyOf(100_000))
        store.download(bigModel)  // the rest fits
    }

    @Test
    fun `what was started can be deleted`(@TempDir dir: File) {
        val store = Big(cut = 1000).store(dir)
        assertFailsWith<IOException> { store.download(bigModel) }
        assertTrue(store.delete("big"))
        assertFalse(store.started("big"))
    }

    @Test
    fun `resuming over http`() {
        okhttp3.mockwebserver.MockWebServer().use { web ->
            fun answer(code: Int, body: String) = web.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(code).setBody(body))
            val url = web.url("/m").toString()
            answer(206, "rest"); answer(200, "whole"); answer(416, ""); answer(200, "again"); answer(200, "first")
            fun open(from: Long) = ModelStore.httpResume(url, null, from).let { it.from to it.stream.readBytes().toString(Charsets.UTF_8) }
            assertEquals(5L to "rest", open(5))
            assertEquals(0L to "whole", open(5))
            assertEquals(0L to "again", open(5))
            assertEquals(0L to "first", open(0))
            assertEquals(listOf("bytes=5-", "bytes=5-", "bytes=5-", null, null), List(5) { web.takeRequest().getHeader("Range") })
        }
    }
}
