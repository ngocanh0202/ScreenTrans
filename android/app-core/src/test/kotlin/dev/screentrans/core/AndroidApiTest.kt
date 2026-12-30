package dev.screentrans.core

import org.junit.jupiter.api.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.test.assertEquals

/**
 * app-core is compiled and tested on a desktop JDK, so Android lint never sees it: Java 9+ stream methods that
 * Android only has from API 33 (minSdk is 29) compile here and crash on Android 10-12 phones.
 */
class AndroidApiTest {
    @Test
    fun `no InputStream method missing before Android 13`() {
        val src = File(System.getProperty("app.dir")).parentFile.resolve("app-core/src/main")
        val banned = Regex("""\.(readNBytes|readAllBytes|transferTo)\(""")
        val hits = src.walk().filter { it.isFile && it.extension == "kt" }
            .flatMap { f -> f.readLines().mapIndexedNotNull { i, line -> if (banned.containsMatchIn(line)) "${f.name}:${i + 1}" else null } }
            .toList()
        assertEquals(emptyList(), hits)
    }

    @Test
    fun `Android 11 tells the names of the games, not only their ids`() {
        // the home page's title is the game's name; an app sees others only when its manifest asks for them
        val manifest = DocumentBuilderFactory.newInstance().newDocumentBuilder()
            .parse(File(System.getProperty("app.dir")).resolve("src/main/AndroidManifest.xml"))
        val asked = (manifest.getElementsByTagName("queries").item(0) as Element).getElementsByTagName("category")
        val names = (0 until asked.length).map { asked.item(it).attributes.getNamedItem("android:name").nodeValue }
        assertEquals(listOf("android.intent.category.HOME", "android.intent.category.LAUNCHER"), names)
    }

    @Test
    fun `Android 13 is told that Back is handled by a callback`() {
        // it reads only the attribute of <application>; the one of <activity> exists since Android 14
        val manifest = File(System.getProperty("app.dir")).resolve("src/main/AndroidManifest.xml")
        val application = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(manifest)
            .getElementsByTagName("application").item(0)
        assertEquals("true", application.attributes.getNamedItem("android:enableOnBackInvokedCallback")?.nodeValue)
    }

    private fun xml(name: String) = DocumentBuilderFactory.newInstance().newDocumentBuilder()
        .parse(File(System.getProperty("app.dir")).resolve("src/main/$name"))

    @Test
    fun `the 1,35 GB of Hy-MT3 are in no backup of Android`() {
        for ((file, parts) in listOf("backup_rules" to listOf("full-backup-content"), "data_extraction_rules" to listOf("cloud-backup", "device-transfer"))) {
            for (part in parts) {
                val out = (xml("res/xml/$file.xml").getElementsByTagName(part).item(0) as Element).getElementsByTagName("exclude")
                assertEquals(true, "providers/" in (0 until out.length).map { out.item(it).attributes.getNamedItem("path").nodeValue }, "$file $part")
            }
        }
    }

    @Test
    fun `plain http goes to this phone only`() {
        val used = xml("AndroidManifest.xml").getElementsByTagName("application").item(0).attributes
            .getNamedItem("android:networkSecurityConfig")?.nodeValue
        assertEquals("@xml/network_security_config", used)
        val config = xml("res/xml/network_security_config.xml")
        fun allowed(tag: String) = (config.getElementsByTagName(tag).item(0) as Element).getAttribute("cleartextTrafficPermitted")
        assertEquals("false" to "true", allowed("base-config") to allowed("domain-config"))
        val domains = config.getElementsByTagName("domain")
        assertEquals(listOf("127.0.0.1"), (0 until domains.length).map { domains.item(it).textContent.trim() })
    }
}
