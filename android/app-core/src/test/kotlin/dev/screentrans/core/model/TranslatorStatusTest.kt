package dev.screentrans.core.model

import com.google.gson.JsonParser
import org.junit.jupiter.api.DynamicTest
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.TestFactory
import java.io.File
import kotlin.test.assertEquals

/** Same cases as windows/tests/test_translator_choice.py (shared/fixtures/translator_catalog/status.json). */
class TranslatorStatusTest {
    private val file = File(System.getProperty("shared.dir"), "fixtures/translator_catalog/status.json")

    @TestFactory
    fun cases(): List<DynamicTest> = JsonParser.parseString(file.readText()).asJsonArray.map { e ->
        val c = e.asJsonObject
        fun s(key: String) = c[key].asString
        DynamicTest.dynamicTest(s("name")) {
            val status = TranslatorStatus(s("kind"), s("translator"), s("fallback"), s("reason"))
            assertEquals(listOf(s("label"), s("note"), s("line")), listOf(status.label, status.note, status.line))
        }
    }

    @Test
    fun `every translator is offline or online`() {
        assertEquals(setOf("local", "firefox", "hy-mt", "hy-mt3"),
            dev.screentrans.core.profile.Profile.PROVIDERS.filter { translatorKind(it) == OFFLINE }.toSet())
    }

    @Test
    fun `the icon says where the text goes, also during a fallback`() {
        assertEquals(Sending.ON_DEVICE, TranslatorStatus(OFFLINE, "opus").sending)
        assertEquals(Sending.ON_DEVICE, TranslatorStatus(OFFLINE, "big", "opus", NOT_DOWNLOADED).sending)
        assertEquals(Sending.STOPPED, TranslatorStatus(ONLINE, "Gemini", "opus", NO_KEY).sending)
        assertEquals(Sending.TRYING, TranslatorStatus(ONLINE, "Gemini", "opus", "không kết nối được").sending)
        assertEquals(Sending.SENT, TranslatorStatus(ONLINE, "Gemini").sending)
    }

    @Test
    fun `a screen reader gets the label and its note`() {
        assertEquals("Bộ dịch: Ngoại tuyến.", TranslatorStatus(OFFLINE, "opus").spoken)
        assertEquals("Bộ dịch: Tạm dùng ngoại tuyến. Đang dùng opus thay cho Gemini. Hiện chưa gửi: chưa có khóa API.",
            TranslatorStatus(ONLINE, "Gemini", "opus", NO_KEY).spoken)
    }
}
