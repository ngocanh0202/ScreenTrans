package dev.screentrans.core

import org.junit.jupiter.api.Test
import java.io.File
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
}
