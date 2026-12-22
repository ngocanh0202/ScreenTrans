package dev.screentrans.core.model

import com.google.gson.JsonParser
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.TestFactory
import java.io.File
import kotlin.test.assertEquals

/** Same cases as windows/tests/test_translator_catalog.py (shared/fixtures/translator_catalog). */
class TranslatorCatalogTest {
    private val file = File(System.getProperty("shared.dir"), "fixtures/translator_catalog/cases.json")

    @TestFactory
    fun cases(): List<DynamicTest> = JsonParser.parseString(file.readText()).asJsonArray.map { e ->
        val c = e.asJsonObject
        DynamicTest.dynamicTest(c["name"].asString) {
            val rows = c["model_rows"].asJsonArray.map { r ->
                val o = r.asJsonObject
                ModelRow(o["id"].asString, o["label"].asString, o["status"].asString, null, null, o["download"].asLong, false, false)
            }
            val offline = c["offline"].asJsonArray.map { r ->
                val o = r.asJsonObject
                OfflineProvider(o["provider"].asString, o["label"].asString, o["installed"].asBoolean, o["size"].asLong)
            }
            val online = c["online"].asJsonArray.map { r ->
                val o = r.asJsonObject
                OnlineProvider(o["provider"].asString, o["label"].asString, o["has_key"].asBoolean, o["needs_url"].asBoolean, o["has_url"].asBoolean)
            }
            val downloading = c["downloading"].asJsonObject.entrySet().associate { it.key to it.value.asInt }
            val failed = c["failed"].asJsonArray.map { it.asString }.toSet()
            val choices = c["choices"].takeIf { it.isJsonObject }?.asJsonObject?.entrySet()?.associate { (mode, v) ->
                mode to (v.asJsonArray[0].asString to v.asJsonArray[1].asString)
            }
            val got = TranslatorCatalog.build(rows, offline, online, downloading, failed, choices)
                .map { listOf(it.provider, it.model, it.group, it.label, it.status) }
            val want = c["expected"].asJsonArray.map { r -> r.asJsonArray.map { it.asString } }
            assertEquals(want, got)
        }
    }
}
