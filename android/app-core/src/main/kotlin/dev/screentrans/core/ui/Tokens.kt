package dev.screentrans.core.ui

/** Android design tokens: copies of shared/design/tokens.json, which TokensTest compares them with. */
object Tokens {
    /** ARGB. */
    val COLORS: Map<String, Long> = mapOf(
        "primary" to 0xFFFF9800,
        "secondary" to 0xFFCC5500,
        "accent_hover" to 0xFFFF5722,
        "bg_glow" to 0x26FF9800,
        "bg_page" to 0xFF121212,
        "bg_surface" to 0xFF212121,
        "bg_surface_elevated" to 0xFF2C2C2C,
        "border" to 0xFF424242,
        "text_primary" to 0xFFE0E0E0,
        "text_secondary" to 0xFF9E9E9E,
        "text_on_primary" to 0xFF121212,
        "success" to 0xFF2E7D32,
        "success_text" to 0xFF7CC47F, // "success" is too dark to read as text
        "warning" to 0xFFFBC02D,
        "error" to 0xFFD32F2F,
    )
    /** The colour of a message that something failed, as on Windows: "error" is too dark to read as text. */
    const val ERROR_TEXT = "warning"
    val TYPE: Map<String, Int> = mapOf("title" to 20, "section" to 14, "body" to 13, "caption" to 12)
    val SPACE: Map<String, Int> = mapOf("xs" to 4, "s" to 8, "m" to 12, "l" to 16, "xl" to 24)
    val RADIUS: Map<String, Int> = mapOf("control" to 8, "panel" to 10)

    /** (id, label) of the entries Android shows, in display order. */
    val NAV: List<Pair<String, String>> = listOf(
        "home" to "Trang chính",
        "history" to "Lịch sử",
        "terms" to "Thuật ngữ",
        "settings" to "Cài đặt",
    )
    val SETTINGS_GROUPS: List<Pair<String, String>> = listOf(
        "translator" to "Bộ dịch",
        "display" to "Hiển thị",
        "ocr" to "Nhận diện chữ",
        "keys" to "Khóa API",
        "models" to "Model",
        "subtitles" to "Phụ đề",
        "data" to "Dữ liệu",
        "update" to "Cập nhật",
    )
}
