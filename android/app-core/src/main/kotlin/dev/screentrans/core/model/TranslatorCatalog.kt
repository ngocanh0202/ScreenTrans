package dev.screentrans.core.model

import java.util.Locale

/** A translator on the device other than the Marian models (Windows: Hy-MT, Firefox). */
data class OfflineProvider(val provider: String, val label: String, val installed: Boolean, val size: Long)

data class OnlineProvider(val provider: String, val label: String, val hasKey: Boolean, val needsUrl: Boolean, val hasUrl: Boolean)

/** One row of the translator list ([model]: the Marian id for "local", "" otherwise; [group] "offline" | "online"). */
data class CatalogItem(
    val provider: String, val model: String, val group: String, val label: String,
    /** missing | downloading | installed | update | failed | no_key | no_url | ready */
    val state: String,
    val status: String,
    val usedFor: List<String> = emptyList(),
) {
    val ready: Boolean get() = state in setOf("installed", "update", "ready")
}

/** Port of windows/app/translate/catalog.py (rules in shared/fixtures/translator_catalog). */
object TranslatorCatalog {
    private val MODES = listOf("one_shot", "live")
    private val USED = mapOf(
        listOf("one_shot") to "Đang dùng cho Dịch một lần", listOf("live") to "Đang dùng cho Live",
        listOf("one_shot", "live") to "Đang dùng cho cả hai",
    )

    fun sizeText(size: Long): String = when {
        size <= 0 -> ""
        size < 1_000_000_000L -> "${Math.round(size / 1e6)} MB"
        else -> String.format(Locale.ROOT, "%.2f", size / 1e9).replace('.', ',') + " GB"
    }

    private fun used(provider: String, model: String, choices: Map<String, Pair<String, String>>?): List<String> =
        if (choices == null) emptyList()
        else MODES.filter { mode -> choices[mode]?.let { it.first == provider && (provider != "local" || it.second == model) } == true }

    private fun item(provider: String, model: String, group: String, label: String, state: String, first: String,
                     choices: Map<String, Pair<String, String>>?): CatalogItem {
        val usedFor = used(provider, model, choices)
        val status = listOf(first, USED[usedFor].orEmpty()).filter { it.isNotEmpty() }.joinToString(" · ")
        return CatalogItem(provider, model, group, label, state, status, usedFor)
    }

    private fun offlineState(key: String, installedState: String, size: Long, downloading: Map<String, Int>,
                             failed: Set<String>): Pair<String, String> = when {
        key in downloading -> "downloading" to "Đang tải ${downloading.getValue(key)}%"
        key in failed -> "failed" to "Tải lỗi"
        installedState == "update" -> "update" to "Có bản mới"
        installedState == "installed" || installedState == "bundled" -> "installed" to "Đã tải"
        else -> "missing" to listOf("Chưa tải", sizeText(size)).filter { it.isNotEmpty() }.joinToString(" · ")
    }

    /**
     * [downloading] / [failed] keys are "<provider>/<model>" (model "" except for "local"); [choices] maps each mode to
     * (provider, model), null when no source is chosen (nothing is in use).
     */
    fun build(modelRows: List<ModelRow>, offline: List<OfflineProvider>, online: List<OnlineProvider>,
              downloading: Map<String, Int>, failed: Set<String>, choices: Map<String, Pair<String, String>>?): List<CatalogItem> {
        val items = mutableListOf<CatalogItem>()
        for (row in modelRows) {
            val (state, first) = offlineState("local/${row.id}", row.status, row.download, downloading, failed)
            items.add(item("local", row.id, "offline", row.label, state, first, choices))
        }
        for (o in offline) {
            val (state, first) = offlineState("${o.provider}/", if (o.installed) "installed" else "missing", o.size, downloading, failed)
            items.add(item(o.provider, "", "offline", o.label, state, first, choices))
        }
        for (r in online) {
            val (state, first) = when {
                r.needsUrl && !r.hasUrl -> "no_url" to "Chưa có địa chỉ server"
                !r.hasKey -> "no_key" to "Chưa có khóa API"
                else -> "ready" to "Đã có khóa"
            }
            items.add(item(r.provider, "", "online", r.label, state, first, choices))
        }
        return items
    }
}
