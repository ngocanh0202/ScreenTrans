package dev.screentrans.core.ui

import dev.screentrans.core.model.OFFLINE
import dev.screentrans.core.model.TranslatorStatus

/** What is set now, for [settingsSummary]. */
data class SettingsNow(
    val translator: TranslatorStatus,
    /** The chosen translator as its picker names it. */
    val translatorLabel: String,
    val readable: Boolean,
    val textScale: Float,
    /** Of "Dịch một lần" and of Live. */
    val ocr: Pair<String, String>,
    /** The names of the providers with a saved key. */
    val keys: List<String>,
    val models: Int,
    /** Percent; null: no model is on its way. */
    val downloading: Int?,
    /** Null: the game has none. */
    val subtitles: String?,
    val saveHistory: Boolean,
    val savePairs: Boolean,
    val version: String,
    val newVersion: String?,
    /** Of UpdateFlow. */
    val updatePhase: String = "idle",
    val updatePercent: Int = 0,
)

/** The line under the name of each group of Tokens.SETTINGS_GROUPS. */
fun settingsSummary(now: SettingsNow): Map<String, String> {
    fun state(on: Boolean) = if (on) "bật" else "tắt"
    val (once, live) = now.ocr
    return mapOf(
        "translator" to when {
            now.translator.fallback.isNotEmpty() && now.translator.kind != OFFLINE -> "${now.translator.label} · ${now.translator.reason}"
            now.translator.kind == OFFLINE -> "Ngoại tuyến · ${now.translatorLabel}"
            else -> "Trực tuyến · ${now.translatorLabel}"
        },
        "display" to "${if (now.readable) "Dễ đọc" else "Giống game"} · ${Math.round(now.textScale * 100)}%",
        "ocr" to if (once == live) once else "Dịch một lần: $once · Live: $live",
        "keys" to if (now.keys.isEmpty()) "Chưa có khóa nào" else "Đã lưu: ${now.keys.joinToString()}",
        "models" to (now.downloading?.let { "Đang tải: $it%" } ?: "${now.models} model trên máy"),
        "subtitles" to (now.subtitles ?: "Chưa có"),
        "data" to "Lưu lịch sử: ${state(now.saveHistory)} · Ghi dữ liệu dịch: ${state(now.savePairs)}",
        "update" to when (now.updatePhase.takeIf { now.newVersion != null }) {
            "available" -> "Có bản mới ${now.newVersion}"
            "downloading" -> "Đang tải ${now.newVersion}: ${now.updatePercent}%"
            "ready" -> "Đã tải ${now.newVersion}, chờ cài đặt"
            else -> "Phiên bản ${now.version}"
        },
    )
}
