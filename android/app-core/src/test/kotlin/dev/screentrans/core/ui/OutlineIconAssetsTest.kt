package dev.screentrans.core.ui

import java.io.File
import java.security.MessageDigest
import javax.xml.parsers.DocumentBuilderFactory
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class OutlineIconAssetsTest {
    @Test
    fun `bundled icons match Material Icons Outlined assets`() {
        val appDir = File(System.getProperty("app.dir") ?: "../app")
        val expectedDigests = mapOf(
            // SHA-256 of the visible android:pathData values in the upstream 24dp XML.
            "settings" to "176f1a268751bbd5fc866508775d2ba3ecb81492b3c36268aec8ae67315c1f2e",
            "translate" to "967646e5d37fb112136ed264eecea65d1ef4b21b9f7b930eac5a5bc4ad0e2e72",
            "tools" to "b7cee925e9c05fb71bece3c68f7ffe776c1e0a1834ff5538aabe2835cd53345c",
            "display" to "8a43e304e88cce54c716a37a8a4f5204ad1dd48446c97dfdd644ae9d0050ab06",
            "data" to "4c4587f4096a8aea62d065a3e0543f480755def5ed8cc2fa71cb3ac0d240dc50",
            "model" to "d0d41009f93f92407d4e5a1090b7e931cc4cfe6dfe0551ddc00d1a6c62f9c83a",
            "ocr" to "dcf76df9ef4fb41226c58177f5dcdd564f22bbe279a140d8028f2814e06592e3",
            "terms" to "bd939af8f0dfa956e235b69f303ee31ef69ac1f18284f96e5b7eb6e5f1c56c2c",
            "lock" to "3ad7d39432f78bc2c8a03805a5a51ca2773e3e7c259ceea4063c39d81c9ec5fb",
            "home" to "0b27f68c982143a5a11e167ae254020739af3868e58000ebf4838302290224f9",
            "arrow_down" to "6a2e52aca1c4b0343fffe856c75fa0be08e1074c21bc30ea94b2aecaff320c3c",
            "history" to "206b273d7938eb8cc6bbe853d3e57886b892f94352921afc095e59f7c8f17f5e",
        )
        val parser = DocumentBuilderFactory.newInstance().newDocumentBuilder()

        for ((name, expectedDigest) in expectedDigests) {
            val asset = File(appDir, "src/main/res/drawable/ic_outline_$name.xml")
            assertTrue(asset.isFile, "Missing outline icon: ${asset.path}")
            val vector = parser.parse(asset).documentElement
            assertEquals("24dp", vector.getAttribute("android:width"), "$name width")
            assertEquals("24dp", vector.getAttribute("android:height"), "$name height")
            assertEquals("24", vector.getAttribute("android:viewportWidth"), "$name viewport width")
            assertEquals("24", vector.getAttribute("android:viewportHeight"), "$name viewport height")

            val nodes = vector.getElementsByTagName("path")
            val paths = (0 until nodes.length).map { index ->
                val path = nodes.item(index)
                val fill = path.attributes.getNamedItem("android:fillColor")?.nodeValue
                assertEquals("@android:color/white", fill, "$name must remain tintable")
                path.attributes.getNamedItem("android:pathData").nodeValue
            }
            assertTrue(paths.isNotEmpty(), "$name has no visible path")
            val digest = MessageDigest.getInstance("SHA-256")
                .digest(paths.joinToString("\n").toByteArray())
                .joinToString("") { "%02x".format(it) }
            assertEquals(expectedDigest, digest, "$name is not the approved Material Icons Outlined asset")
        }
    }

    @Test
    fun `every bundled outline icon is a tintable 24dp vector with visible paths`() {
        val appDir = File(System.getProperty("app.dir") ?: "../app")
        val assets = File(appDir, "src/main/res/drawable").listFiles { file ->
            file.name.startsWith("ic_outline_") && file.extension == "xml"
        }?.sortedBy { it.name }.orEmpty()
        assertTrue(assets.size >= 42, "Expected the full outline icon set, found ${assets.size}")
        val parser = DocumentBuilderFactory.newInstance().newDocumentBuilder()

        for (asset in assets) {
            val vector = parser.parse(asset).documentElement
            assertEquals("24dp", vector.getAttribute("android:width"), "${asset.name} width")
            assertEquals("24dp", vector.getAttribute("android:height"), "${asset.name} height")
            assertEquals("24", vector.getAttribute("android:viewportWidth"), "${asset.name} viewport width")
            assertEquals("24", vector.getAttribute("android:viewportHeight"), "${asset.name} viewport height")
            val nodes = vector.getElementsByTagName("path")
            assertTrue(nodes.length > 0, "${asset.name} has no visible path")
            for (index in 0 until nodes.length) {
                val path = nodes.item(index)
                val fill = path.attributes.getNamedItem("android:fillColor")?.nodeValue
                assertEquals("@android:color/white", fill, "${asset.name} must remain tintable")
                assertTrue(path.attributes.getNamedItem("android:pathData").nodeValue.isNotBlank(),
                    "${asset.name} has an empty pathData")
            }
        }
    }
}
