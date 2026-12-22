package dev.screentrans.core

import com.google.gson.JsonParser
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.TestFactory
import java.io.File
import kotlin.test.assertEquals

/** Live box layout: same cases as windows/tests/test_live_layout.py (shared/fixtures/live_layout). */
class LiveLayoutFixturesTest {
    private val dir = File(System.getProperty("shared.dir"), "fixtures/live_layout")

    private fun greedyLines(words: List<Int>, space: Int): (Int) -> Int = { width ->
        var n = 0
        var cur = -1
        for (w in words) {
            if (cur >= 0 && cur + space + w <= width) cur += space + w else { n++; cur = w }
        }
        n
    }

    @TestFactory
    fun widen(): List<DynamicTest> = JsonParser.parseString(File(dir, "widen.json").readText()).asJsonArray.map { e ->
        val c = e.asJsonObject
        DynamicTest.dynamicTest(c["name"].asString) {
            val lines = greedyLines(c["words"].asJsonArray.map { it.asInt }, c["space"].asInt)
            assertEquals(c["expected"].asInt, Layout.widen(c["width"].asInt, lines, c["room"].asInt, c["px"].asFloat))
        }
    }

    @TestFactory
    fun separate(): List<DynamicTest> = JsonParser.parseString(File(dir, "separate.json").readText()).asJsonArray.map { e ->
        val c = e.asJsonObject
        DynamicTest.dynamicTest(c["name"].asString) {
            val rects = c["rects"].asJsonArray.map { r -> r.asJsonArray.map { it.asFloat }.toFloatArray() }
            val exp = c["expected"].asJsonArray.map { r -> r.asJsonArray.map { it.asFloat } }
            assertEquals(exp, Layout.separate(rects, c["gap"].asFloat).map { it.toList() })
        }
    }

    /** Greedy word wrap with word / space widths in font sizes ("em"): rows at [px] in [width]. */
    private fun emLines(words: List<Double>, space: Double): (Int, Float) -> Int = { width, px ->
        var n = 0
        var cur = -1.0
        for (w in words.map { it * px }) {
            if (cur >= 0 && cur + space * px + w <= width) cur += space * px + w else { n++; cur = w }
        }
        n
    }

    @TestFactory
    fun fitLines(): List<DynamicTest> = JsonParser.parseString(File(dir, "lines.json").readText()).asJsonArray.map { e ->
        val c = e.asJsonObject
        DynamicTest.dynamicTest(c["name"].asString) {
            val lines = emLines(c["words"].asJsonArray.map { it.asDouble }, c["space"].asDouble)
            val fit = Layout.fitLines(c["width"].asInt, c["height"].asFloat, c["line_height"].asFloat, c["pitch"].asFloat,
                c["px"].asFloat, lines, c["room"].asInt, c["min_px"].asFloat)
            val exp = c["expected"].asJsonObject
            assertEquals(exp["px"].asFloat, fit.px)
            assertEquals(exp["width"].asInt, fit.width)
            assertEquals(exp["lines"].asInt, fit.lines)
            assertEquals(exp["rows"].asInt, fit.rows)
            assertEquals(exp["pitch"].asFloat, fit.pitch, 0.01f)
        }
    }
}
