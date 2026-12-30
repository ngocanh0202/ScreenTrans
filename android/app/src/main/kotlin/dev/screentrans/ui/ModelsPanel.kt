package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.InputType
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.model.CatalogItem
import dev.screentrans.core.model.ModelRow

/**
 * "Quản lý model": every translator of the phone in one list, Ngoại tuyến (the Marian models: published, private 🔒 and
 * downloaded) then Trực tuyến (the LLM providers), a small status line under each name (spec 2026-12-22 §4), and
 * the row's buttons: [Tải về / Cập nhật] [Dùng] [Xóa], or [Cấu hình…] [Dùng] for an online one.
 * The controller downloads and calls [render] with the new rows / progress, like the Windows "Quản lý model" page.
 * The 🔒 part: a read-only Hugging Face token for the private model list
 * (docs/superpowers/specs/2026-11-25-private-model-list-design.md), never shown again once saved.
 */
@SuppressLint("ViewConstructor")
class ModelsPanel(
    context: Context,
    private val onDownload: (ModelRow) -> Unit,
    /** The game being set translates with the row. */
    private val onUse: (CatalogItem) -> Unit,
    private val onDelete: (ModelRow) -> Unit,
    private val onConfigure: (provider: String) -> Unit,
    private val onClose: () -> Unit,
    repo: String = "",
    private val onSaveToken: (repo: String, token: String) -> Unit = { _, _ -> },
    private val onDeleteToken: () -> Unit = {},
) : LinearLayout(context), TypedPage {
    private var savedRepo = repo.ifBlank { "anhbui02/screentrans-models-private" }
    private val idle = ScreenTheme.elevated
    private val list = LinearLayout(context).apply { orientation = VERTICAL }
    private val note = TextView(context).apply {
        textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(4), 0, context.dp(6))
    }
    val repoField = textField("anhbui02/screentrans-models-private", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS)
        .apply { setText(savedRepo) }
    val tokenField = textField("Dán token Hugging Face (chỉ đọc)",
        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS)
    private val deleteToken = action("Xóa token", true, R.drawable.ic_outline_delete) { onDeleteToken() }

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        addView(TextView(context).apply { text = "Quản lý model"; textSize = 16f; setTextColor(ScreenTheme.text) })
        addView(note)
        addView(TextView(context).apply { text = "Model riêng tư"; textSize = 13f; setTextColor(ScreenTheme.text) })
        addView(repoField)
        addView(tokenField)  // the box has its own row, its buttons go under it
        addView(LinearLayout(context).apply {
            orientation = HORIZONTAL
            addView(context.dashboardButton("Lưu token", ScreenTheme.primary, context.getDrawable(R.drawable.ic_outline_check)?.apply { setTint(ScreenTheme.onPrimary) }) {
                val token = tokenField.text.toString().filterNot { it.isWhitespace() }
                tokenField.setText("")
                val typed = repoField.text.toString().trim()
                if (typed.isNotEmpty()) savedRepo = typed
                onSaveToken(typed, token)
            }, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { marginEnd = context.dp(6) })
            addView(deleteToken, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
        })
        addView(TextView(context).apply {
            text = "Tạo token fine-grained, chỉ đọc, chỉ cho kho riêng tư tại huggingface.co/settings/tokens. " +
                "Token được mã hóa trên máy."
            textSize = 11f; setTextColor(ScreenTheme.muted)
        })
        addView(ScrollView(context).apply { addView(list) }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        addView(Button(context).apply {
            text = "Đóng"; isAllCaps = false; setTextColor(ScreenTheme.text); setBackgroundColor(Color.TRANSPARENT)
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_close), null, null, null)
            compoundDrawablePadding = context.dp(4)
            centerIconAndText()
            setOnClickListener { onClose() }
        })
    }

    override fun unsaved(): Boolean {
        val typed = repoField.text.toString().trim()  // an empty one is never saved
        return tokenField.text.isNotBlank() || (typed.isNotEmpty() && typed != savedRepo.trim())
    }

    /** [tokenSaved]: a private-list token is stored (shown as such, never its value). */
    fun setTokenSaved(tokenSaved: Boolean) {
        tokenField.hint = if (tokenSaved) "•••• (đã lưu — nhập để thay)" else "Dán token Hugging Face (chỉ đọc)"
        deleteToken.isEnabled = tokenSaved
        deleteToken.alpha = if (tokenSaved) 1f else 0.4f
    }

    /**
     * [items]: the translator catalog (TranslatorCatalog.build, the game's one with "Đang dùng"), [rows]: the Marian
     * models' rows by id, [busy]: the model being downloaded (every download / delete waits for it),
     * [message] under the title.
     */
    fun render(items: List<CatalogItem>, rows: Map<String, ModelRow>, busy: String?, message: String) {
        note.text = message
        list.removeAllViews()
        val free = busy == null
        for ((group, heading) in listOf("offline" to "Ngoại tuyến", "online" to "Trực tuyến")) {
            val members = items.filter { it.group == group }
            if (members.isEmpty()) continue
            list.addView(TextView(context).apply {
                text = heading; textSize = 13f; setTextColor(ScreenTheme.text); typeface = Typeface.DEFAULT_BOLD
                setPadding(0, context.dp(8), 0, context.dp(2))
            })
            for (item in members) {
                val row = rows[item.model].takeIf { item.provider == "local" }
                list.addView(LinearLayout(context).apply {
                    orientation = VERTICAL
                    background = GradientDrawable().apply { setColor(idle); cornerRadius = context.dp(9).toFloat() }
                    setPadding(context.dp(10), context.dp(8), context.dp(10), context.dp(8))
                    addView(TextView(context).apply {
                        text = item.label
                        textSize = 14f; setTextColor(ScreenTheme.text)
                        typeface = if (item.inUse) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
                    })
                    addView(TextView(context).apply {
                        text = item.status + (row?.version?.let { " · bản $it" } ?: "")
                        textSize = 12f; setTextColor(ScreenTheme.muted)
                    })
                    addView(FlowLayout(context).apply {
                        if (row != null && item.state in setOf("missing", "update", "failed")) {
                            val update = item.state == "update"
                            val label = when (item.state) { "update" -> "Cập nhật"; "failed" -> "Tải lại"; else -> "Tải về" }
                            addView(action(label, free, if (update) R.drawable.ic_outline_update else R.drawable.ic_outline_download) { onDownload(row) })
                        }
                        if (item.group == "online") addView(action("Cấu hình…", true, R.drawable.ic_outline_settings) { onConfigure(item.provider) })
                        if (!item.inUse) addView(action("Dùng", item.ready, R.drawable.ic_outline_check) { onUse(item) }
                            .apply { contentDescription = "Dùng ${item.label}" })
                        if (row != null && row.deletable && !row.active) addView(action("Xóa", free, R.drawable.ic_outline_delete) { onDelete(row) })
                    })
                }, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { setMargins(0, context.dp(4), 0, context.dp(4)) })
            }
        }
    }

    private fun textField(hint: String, type: Int) = EditText(context).apply {
        this.hint = hint
        setHintTextColor(ScreenTheme.muted)
        setTextColor(ScreenTheme.text)
        inputType = type
        textSize = 13f
    }

    /** Never orange: "Lưu token" is the one main button here. */
    private fun action(label: String, enabled: Boolean, icon: Int, run: () -> Unit): Button =
        context.dashboardButton(label, icon = context.getDrawable(icon)?.apply { setTint(ScreenTheme.text) }, action = run).apply {
            isEnabled = enabled
            alpha = if (enabled) 1f else 0.4f
            layoutParams = LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT)
                .apply { setMargins(0, context.dp(4), context.dp(6), 0) }
        }
}
