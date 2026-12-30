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
}

