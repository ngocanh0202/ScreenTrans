package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.widget.LinearLayout
import dev.screentrans.R
import dev.screentrans.core.model.CatalogItem
import dev.screentrans.core.model.ModelRow
import dev.screentrans.core.model.OFFLINE
import dev.screentrans.core.model.ONLINE
import dev.screentrans.core.ui.Questions

/**
 * "Model": every translator of the phone in one list, Ngoại tuyến (the Marian models: published, private 🔒 and downloaded; Hy-MT3)
 * then Trực tuyến (the LLM providers), a small status line under each name (spec 2026-12-22 §4), and the row's buttons:
 * [Tải về / Cập nhật] [Dùng] [Xóa], or [Cấu hình…] [Dùng] for an online one. The owner downloads and calls [render] with the
 * new rows / progress, like the Windows page.
 * Then a read-only Hugging Face token for the private model list
 * (docs/superpowers/specs/2026-11-25-private-model-list-design.md), never shown again once saved.
 */
@SuppressLint("ViewConstructor")
class ModelsPanel(
    context: Context,
    /** The game "Dùng" is for. */
    game: String,
    private val onDownload: (ModelRow) -> Unit,
    /** The game being set translates with the row. */
    private val onUse: (CatalogItem) -> Unit,
    private val onDelete: (ModelRow) -> Unit,
    private val onConfigure: (provider: String) -> Unit,
    onReadAgain: () -> Unit,
    repo: String,
    /** False: the token could not be saved (it is asked for again). */
    private val onSaveToken: (repo: String, token: String) -> Boolean,
    /** Then whether it is gone. */
    private val onDeleteToken: (done: (Boolean) -> Unit) -> Unit,
    onClose: (() -> Unit)?,
) : SettingsPage(context, "Model", onClose), KeepsTyped {
    private class Typed(val repo: String, val token: String)
    private data class Shown(val items: List<CatalogItem>, val rows: Map<String, ModelRow>, val busy: String?, val notes: Map<String, String>)

    private var savedRepo = repo.ifBlank { DEFAULT_REPO }
    private var shown: Shown? = null
    private val list = LinearLayout(context).apply { orientation = VERTICAL }
    private val message = MessageLine(context)
    private val repoField = context.textBox(DEFAULT_REPO).apply { typeNames(); setText(savedRepo) }
    private val tokenField = context.textBox("Dán token vào đây").apply { typeNames(secret = true) }
    private val tokenMessage = MessageLine(context)
    private val deleteToken = context.button("Xóa token đã lưu", R.drawable.ic_outline_delete) {
        askFirst(this, Questions.deleteToken) {
            onDeleteToken { gone ->
                if (gone) tokenMessage.say("Đã xóa token.", ScreenTheme.successText)
                else tokenMessage.say("Không xóa được token. Hãy thử lại.", ScreenTheme.errorText)
            }
        }
    }

    private val saveRow = context.saveRow(::save, ::undo)

    init {
        add(note("Nút “Dùng” chọn bộ dịch cho game: $game"), "xs")
        add(message, "s")
        add(list, null)
        add(context.button("Đọc lại", R.drawable.ic_outline_refresh, onReadAgain))
        section("Model riêng tư")
        add(context.field("Kho", repoField))
        add(context.field("Token Hugging Face", tokenField, note("Tạo token fine-grained, chỉ đọc, chỉ cho kho riêng tư tại " +
            "huggingface.co/settings/tokens. Token được mã hóa trên máy.")))
        add(deleteToken, "s")
        add(tokenMessage, "s")
        add(saveRow)
        for (box in listOf(repoField, tokenField)) box.whenTyped(::showSave)
        showSave()
        setTokenSaved(false)
    }

    private fun showSave() = saveRow.enable(tokenField.text.isNotEmpty() || repoField.text.toString() != savedRepo)

    private fun save() {
        val token = tokenField.text.toString().filterNot { it.isWhitespace() }
        val typed = repoField.text.toString().trim()
        if (onSaveToken(typed, token)) {
            if (typed.isNotEmpty()) savedRepo = typed
            undo()
            tokenMessage.say("Đã lưu.", ScreenTheme.successText)
        } else tokenMessage.say("Không lưu được token (Android Keystore lỗi). Thử lại, hoặc khởi động lại máy.", ScreenTheme.errorText)
    }

    private fun undo() {
        repoField.setText(savedRepo)
        tokenField.setText("")
        tokenMessage.say("")
    }

    override fun unsaved(): Boolean {
        val typed = repoField.text.toString().trim()  // an empty one is never saved
        return tokenField.text.isNotBlank() || (typed.isNotEmpty() && typed != savedRepo.trim())
    }

    override fun typed(): Any? = if (unsaved()) Typed(repoField.text.toString(), tokenField.text.toString()) else null

    override fun typeAgain(before: Any): Boolean {
        if (before !is Typed) return true
        repoField.setText(before.repo)
        tokenField.setText(before.token)
        return true
    }

    /** [saved]: a private-list token is stored (shown as such, never its value). */
    fun setTokenSaved(saved: Boolean) {
        tokenField.hint = if (saved) "Đã lưu, nhập để thay" else "Dán token vào đây"
        deleteToken.visibility = if (saved) VISIBLE else GONE
    }

    /**
     * [items]: the translator catalog (TranslatorCatalog.build, the game's one with "Đang dùng"), [rows]: the rows of
     * those that are downloaded, by model id (Hy-MT3: by provider), [notes]: a further line by the same key, [busy]: the model being downloaded (every download / delete waits for it),
     * [text] over the list.
     */
    fun render(items: List<CatalogItem>, rows: Map<String, ModelRow>, busy: String?, text: String, notes: Map<String, String> = emptyMap()) {
        message.say(text, ScreenTheme.muted)
        val now = Shown(items, rows, busy, notes)
        if (now == shown) return
        shown = now
        list.removeAllViews()
        for ((group, title, about) in GROUPS) {
            val members = items.filter { it.group == group }
            if (members.isEmpty()) continue
            list.addDashboardItem(heading(title), 16)
            list.addDashboardItem(note(about), 4)
            for (item in members) {
                val key = item.model.ifEmpty { item.provider }
                list.addDashboardItem(row(item, rows[key].takeIf { group == OFFLINE }, notes[key].orEmpty(), free = busy == null), 12)
                list.addDashboardItem(LinearLayout(context).apply { orientation = VERTICAL; addLine() }, 12)
            }
        }
    }

    private fun row(item: CatalogItem, row: ModelRow?, more: String, free: Boolean) = LinearLayout(context).apply {
        orientation = VERTICAL
        addView(context.textLabel(item.label, bold = item.inUse))
        addView(note(item.status + (row?.version?.let { " · bản $it" } ?: "")))
        if (more.isNotEmpty()) addView(note(more))
        val buttons = FlowLayout(context, context.space("s"))
        fun action(label: String, enabled: Boolean, icon: Int, run: () -> Unit) = buttons.addView(context.button(label, icon, run).apply {
            enable(enabled)
            contentDescription = "$label ${item.label}"
        })
        if (row != null && item.state in setOf("missing", "update", "failed")) {
            val update = item.state == "update"
            val label = when (item.state) { "update" -> "Cập nhật"; "failed" -> "Tải lại"; else -> "Tải về" }
            action(label, free, if (update) R.drawable.ic_outline_update else R.drawable.ic_outline_download) { onDownload(row) }
        }
        if (item.group == ONLINE) action("Cấu hình…", true, R.drawable.ic_outline_settings) { onConfigure(item.provider) }
        if (!item.inUse) action("Dùng", item.ready, R.drawable.ic_outline_check) { onUse(item) }
        if (row != null && row.deletable) action("Xóa", free, R.drawable.ic_outline_delete) { onDelete(row) }
        if (buttons.childCount > 0) addDashboardItem(buttons, 8)
    }

    private companion object {
        const val DEFAULT_REPO = "anhbui02/screentrans-models-private"
        val GROUPS = listOf(
            Triple(OFFLINE, "Ngoại tuyến", "Dịch trên máy này, chữ trong game không gửi đi đâu."),
            Triple(ONLINE, "Trực tuyến", "Chữ trong game được gửi tới nhà cung cấp để dịch. Cần khóa hoặc server của bạn."),
        )
    }
}
