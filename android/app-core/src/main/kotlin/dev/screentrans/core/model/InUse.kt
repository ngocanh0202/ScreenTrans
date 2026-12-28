package dev.screentrans.core.model

/**
 * The home page's "Đang dùng: …" line under an OCR choice: what a mode really reads with and, while it falls back, why.
 * (The translator has its own words: TranslatorStatus.)
 */
object InUse {
    /**
     * After the engine reported [used] for a choice it knows as [chosen]: the reason it gave when falling back
     * ([fellBack]: wanted → (used, reason), this mode's), only while it still uses that fallback.
     */
    fun reason(chosen: String, used: String, fellBack: Map<String, Pair<String, String>>): String? =
        if (used == chosen) null else fellBack[chosen]?.takeIf { it.first == used }?.second

    fun line(used: String, reason: String?): String = "Đang dùng: $used" + (reason?.let { " — $it" } ?: "")
}
