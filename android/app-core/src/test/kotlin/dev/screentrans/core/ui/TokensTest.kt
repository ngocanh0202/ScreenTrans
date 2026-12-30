package dev.screentrans.core.ui

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import java.io.File
import kotlin.math.pow
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertTrue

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

    /** As WCAG counts it. */
    private fun contrast(one: String, other: String): Double {
        fun light(name: String) = listOf(16 to 0.2126, 8 to 0.7152, 0 to 0.0722).sumOf { (shift, share) ->
            val c = (Tokens.COLORS.getValue(name) shr shift and 0xFF) / 255.0
            share * if (c <= 0.04045) c / 12.92 else ((c + 0.055) / 1.055).pow(2.4)
        }
        val (a, b) = light(one) to light(other)
        return (maxOf(a, b) + 0.05) / (minOf(a, b) + 0.05)
    }

    @Test
    fun textIsReadableOnEveryGround() {
        for (ground in listOf("bg_page", "bg_surface", "bg_surface_elevated")) {
            for (text in listOf("text_primary", "text_secondary", "success_text", Tokens.ERROR_TEXT)) {
                assertTrue(contrast(text, ground) >= 4.5, "$text on $ground: ${contrast(text, ground)}")
            }
        }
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
