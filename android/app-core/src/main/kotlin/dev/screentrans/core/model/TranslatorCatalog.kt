package dev.screentrans.core.model

import java.util.Locale

/** A translator on the device other than the Marian models (Windows: Hy-MT, Firefox); [unsupported]: why never on this phone. */
data class OfflineProvider(val provider: String, val label: String, val installed: Boolean, val size: Long, val unsupported: String = "")

data class OnlineProvider(val provider: String, val label: String, val hasKey: Boolean, val needsUrl: Boolean, val hasUrl: Boolean)

/**
 * One row of the translator list ([model]: the Marian id for "local", "" otherwise, withModels: also an online model's
 * name; [group]: OFFLINE | ONLINE).
 */
data class CatalogItem(
    val provider: String, val model: String, val group: String, val label: String,
    /** missing | downloading | installed | update | failed | unsupported | no_key | no_url | ready */
    val state: String,
    val status: String,
    /** The game's translator. */
    val inUse: Boolean = false,
) {
    val ready: Boolean get() = state in setOf("installed", "update", "ready")
}

/** Port of windows/app/translate/catalog.py (rules in shared/fixtures/translator_catalog). */
object TranslatorCatalog {
    private const val IN_USE = "Đang dùng"

    fun sizeText(size: Long): String = when {
        size <= 0 -> ""
        size < 1_000_000_000L -> "${Math.round(size / 1e6)} MB"
        else -> String.format(Locale.ROOT, "%.2f", size / 1e9).replace('.', ',') + " GB"
    }

    private fun item(provider: String, model: String, group: String, label: String, state: String, first: String,
                     choices: Pair<String, String>?): CatalogItem {
        val inUse = choices != null && choices.first == provider && (provider != "local" || choices.second == model)
        return CatalogItem(provider, model, group, label, state, if (inUse) "$first · $IN_USE" else first, inUse)
    }

    /** The key in `downloading` / `failed` of what [OneDownload][dev.screentrans.core.OneDownload] calls [of]. */
    fun downloadKey(of: String) = if (of == HyMt.PROVIDER) "$of/" else "local/$of"

    private fun offlineState(key: String, installedState: String, size: Long, downloading: Map<String, Int>,
                             failed: Set<String>): Pair<String, String> = when {
        key in downloading -> "downloading" to "Đang tải ${downloading.getValue(key)}%"
        key in failed -> "failed" to "Tải lỗi"
        installedState == "update" -> "update" to "Có bản mới"
        installedState == "installed" || installedState == "bundled" -> "installed" to "Đã tải"
        else -> "missing" to listOf("Chưa tải", sizeText(size)).filter { it.isNotEmpty() }.joinToString(" · ")
    }

    /**
     * [downloading] / [failed] keys are "<provider>/<model>" (model "" except for "local"); [choices] is the game's
     * (provider, model), null when no source is chosen (nothing is in use).
     */
    fun build(modelRows: List<ModelRow>, offline: List<OfflineProvider>, online: List<OnlineProvider>,
              downloading: Map<String, Int>, failed: Set<String>, choices: Pair<String, String>?): List<CatalogItem> {
        val items = mutableListOf<CatalogItem>()
        for (row in modelRows) {
            val (state, first) = offlineState("local/${row.id}", row.status, row.download, downloading, failed)
            items.add(item("local", row.id, "offline", row.label, state, first, choices))
        }
        for (o in offline) {
            val (state, first) = if (o.unsupported.isNotEmpty()) "unsupported" to o.unsupported else offlineState("${o.provider}/", if (o.installed) "installed" else "missing", o.size, downloading, failed)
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

    /**
     * The rows of a translator select: an online translator that is ready has one row for each of its [models], one that
     * is not has a single row. [current]: the game's (provider, model).
     */
    fun withModels(items: List<CatalogItem>, models: Map<String, List<String>>, current: Pair<String, String>): List<CatalogItem> =
        items.flatMap { item ->
            val names = models[item.provider].orEmpty().filter { it.isNotEmpty() }
            if (item.group != ONLINE || names.isEmpty()) return@flatMap listOf(item)
            val chosen = if (current.first == item.provider) current.second else ""
            val first = item.status.removeSuffix(" · $IN_USE")
            val shown = if (item.ready) (names + chosen).filter { it.isNotEmpty() }.distinct() else listOf(chosen.ifEmpty { names[0] })
            shown.map { name ->
                val inUse = item.inUse && name == chosen
                item.copy(model = name, label = "${item.label} · $name", inUse = inUse,
                    status = if (inUse) "$first · $IN_USE" else first)
            }
        }
}
