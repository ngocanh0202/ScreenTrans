package dev.screentrans.core.ui

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.io.File
import kotlin.test.Test
import kotlin.test.assertEquals

class TokensTest {
    private val tokens: JsonObject =
        JsonParser.parseString(File(System.getProperty("shared.dir"), "design/tokens.json").readText()).asJsonObject

    @Test
    fun colorsMatchSharedFile() {
        val expected = tokens.getAsJsonObject("colors").entrySet().associate { it.key to argb(it.value.asString) }
        assertEquals(expected, Tokens.COLORS)
    }

    @Test
    fun sizesMatchSharedFile() {
        assertEquals(sizes("type"), Tokens.TYPE)
        assertEquals(sizes("space"), Tokens.SPACE)
        assertEquals(sizes("radius"), Tokens.RADIUS)
    }

    @Test
    fun androidEntriesMatchSharedFile() {
        assertEquals(androidEntries("nav"), Tokens.NAV)
        assertEquals(androidEntries("settings_groups"), Tokens.SETTINGS_GROUPS)
    }

    private fun sizes(key: String) = tokens.getAsJsonObject(key).entrySet().associate { it.key to it.value.asInt }

    private fun androidEntries(key: String) = tokens.getAsJsonArray(key).map { it.asJsonObject }
        .filter { item -> item.getAsJsonArray("platforms").any { it.asString == "android" } }
        .map { it.get("id").asString to it.get("label").asString }

    // The file writes colors the way Qt reads them: "#RRGGBB" or "rgba(r, g, b, alpha 0-255)".
    private fun argb(color: String): Long {
        if (color.startsWith("#")) return 0xFF000000L or color.drop(1).toLong(16)
        val (r, g, b, a) = color.substringAfter('(').substringBefore(')').split(',').map { it.trim().toLong() }
        return (a shl 24) or (r shl 16) or (g shl 8) or b
    }
}
