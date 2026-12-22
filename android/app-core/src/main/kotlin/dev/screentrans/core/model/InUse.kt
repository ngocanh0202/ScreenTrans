package dev.screentrans.core.model

/**
 * The home page's "Đang dùng: …" line under each choice (spec 2026-12-22 §3, §5): what a mode really uses and, while it
 * falls back, why.
 */
object InUse {
    /**
     * Before the engine has run the mode: the chosen translator ([chosen], its catalog row; null when this phone lacks it)
     * when ready, otherwise [default] (the on-device model) and the reason.
     */
    fun resolve(chosen: CatalogItem?, chosenLabel: String, default: String): Pair<String, String?> = when {
        chosen == null -> default to "Chỉ có trên Windows"
        chosen.ready -> chosenLabel to null
        chosen.state == "no_key" -> default to "Chưa có khóa API"
        chosen.state == "no_url" -> default to "Chưa có địa chỉ server"
        else -> default to "${chosen.label} chưa tải xong"
    }

    /**
     * After the engine reported [used] for a choice it knows as [chosen]: the reason it gave when falling back
     * ([fellBack]: wanted → (used, reason), this mode's), only while it still uses that fallback.
     */
    fun reason(chosen: String, used: String, fellBack: Map<String, Pair<String, String>>): String? =
        if (used == chosen) null else fellBack[chosen]?.takeIf { it.first == used }?.second

    fun line(used: String, reason: String?): String = "Đang dùng: $used" + (reason?.let { " — $it" } ?: "")
}
