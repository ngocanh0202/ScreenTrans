package dev.screentrans.core.ui

import dev.screentrans.core.model.NO_KEY
import dev.screentrans.core.model.OFFLINE
import dev.screentrans.core.model.ONLINE
import dev.screentrans.core.model.TranslatorStatus
import org.junit.jupiter.api.Test
import kotlin.test.assertEquals

/** What each group of the settings says about itself in the list. */
class SettingsSummaryTest {
    private val now = SettingsNow(
        translator = TranslatorStatus(OFFLINE, "opus-mt-en-vi"), translatorLabel = "OPUS-MT",
        readable = true, textScale = 1f, ocr = "ML Kit" to "ML Kit", keys = emptyList(), models = 1, downloading = null,
        subtitles = null, saveHistory = true, savePairs = false, version = "v1.4.0", newVersion = null,
    )

    private fun of(group: String, now: SettingsNow = this.now) = settingsSummary(now).getValue(group)

    @Test
    fun `every group of the list has a line`() = assertEquals(Tokens.SETTINGS_GROUPS.map { it.first }.toSet(), settingsSummary(now).keys)

    @Test
    fun `where the text goes comes first`() {
        assertEquals("Ngoại tuyến · OPUS-MT", of("translator"))
        assertEquals("Trực tuyến · Gemini · flash", of("translator", now.copy(translator = TranslatorStatus(ONLINE, "Gemini"),
            translatorLabel = "Gemini · flash")))
        assertEquals("Trực tuyến · OpenAI", of("translator", now.copy(translator = TranslatorStatus(ONLINE, "OpenAI"), translatorLabel = "OpenAI")))
        assertEquals("Tạm dùng ngoại tuyến · chưa có khóa API", of("translator",
            now.copy(translator = TranslatorStatus(ONLINE, "Gemini", "opus-mt-en-vi", NO_KEY), translatorLabel = "Gemini · flash")))
    }

    @Test
    fun `display and OCR`() {
        assertEquals("Dễ đọc · 100%", of("display"))
        assertEquals("Giống game · 125%", of("display", now.copy(readable = false, textScale = 1.25f)))
        assertEquals("ML Kit", of("ocr"))
        assertEquals("Dịch một lần: PaddleOCR · Live: ML Kit", of("ocr", now.copy(ocr = "PaddleOCR" to "ML Kit")))
    }

    @Test
    fun `keys are only named`() {
        assertEquals("Chưa có khóa nào", of("keys"))
        assertEquals("Đã lưu: Gemini, Claude", of("keys", now.copy(keys = listOf("Gemini", "Claude"))))
    }

    @Test
    fun `models, subtitles and data`() {
        assertEquals("1 model trên máy", of("models"))
        assertEquals("Đang tải: 40%", of("models", now.copy(downloading = 40)))
        assertEquals("Chưa có", of("subtitles"))
        assertEquals("120 đoạn", of("subtitles", now.copy(subtitles = "120 đoạn")))
        assertEquals("Lưu lịch sử: bật · Ghi dữ liệu dịch: tắt", of("data"))
        assertEquals("Lưu lịch sử: tắt · Ghi dữ liệu dịch: bật", of("data", now.copy(saveHistory = false, savePairs = true)))
    }

    @Test
    fun `the update shows its state`() {
        assertEquals("Phiên bản v1.4.0", of("update"))
        val found = now.copy(newVersion = "v1.5.0")
        assertEquals("Có bản mới v1.5.0", of("update", found.copy(updatePhase = "available")))
        assertEquals("Đang tải v1.5.0: 30%", of("update", found.copy(updatePhase = "downloading", updatePercent = 30)))
        assertEquals("Đã tải v1.5.0, chờ cài đặt", of("update", found.copy(updatePhase = "ready")))
    }
}
