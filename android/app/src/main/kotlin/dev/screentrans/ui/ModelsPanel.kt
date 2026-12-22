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
 * the row's buttons: [Tải về / Cập nhật] [Cho Dịch một lần] [Cho Live] [Xóa], or [Cấu hình…] for an online one.
 * The controller downloads and calls [render] with the new rows / progress, like the Windows "Quản lý model" page.
 * The 🔒 part: a read-only Hugging Face token for the private model list
 * (docs/superpowers/specs/2026-11-25-private-model-list-design.md), never shown again once saved.
 */
@SuppressLint("ViewConstructor")
class ModelsPanel(
    context: Context,
    private val onDownload: (ModelRow) -> Unit,
    /** Use the row for one mode ("one_shot" | "live") of the game being set. */
    private val onUse: (CatalogItem, mode: String) -> Unit,
    private val onDelete: (ModelRow) -> Unit,
    private val onConfigure: (provider: String) -> Unit,
    private val onClose: () -> Unit,
    repo: String = "",
    private val onSaveToken: (repo: String, token: String) -> Unit = { _, _ -> },
    private val onDeleteToken: () -> Unit = {},
) : LinearLayout(context) {
    private val idle = ScreenTheme.elevated
    private val accent = ScreenTheme.primary
    private val list = LinearLayout(context).apply { orientation = VERTICAL }
    private val note = TextView(context).apply {
        textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(4), 0, context.dp(6))
    }
    val repoField = textField("anhbui02/screentrans-models-private", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS)
        .apply { setText(repo.ifBlank { "anhbui02/screentrans-models-private" }) }
    val tokenField = textField("Dán token Hugging Face (chỉ đọc)",
        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS)
    private val deleteToken = TextView(context).apply {
        text = "Xóa token"
        textSize = 13f
        setTextColor(ScreenTheme.onPrimary)
        setPadding(context.dp(12), context.dp(6), context.dp(12), context.dp(6))
        setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_delete)?.apply { setTint(ScreenTheme.onPrimary) }, null, null, null)
        compoundDrawablePadding = context.dp(4)
        centerIconAndText()
        background = GradientDrawable().apply { setColor(ScreenTheme.primary); cornerRadius = context.dp(7).toFloat() }
    }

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
            addView(action("Lưu token", true, R.drawable.ic_outline_check) {
                val token = tokenField.text.toString().filterNot { it.isWhitespace() }
                tokenField.setText("")
                onSaveToken(repoField.text.toString().trim(), token)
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

    /** [tokenSaved]: a private-list token is stored (shown as such, never its value). */
    fun setTokenSaved(tokenSaved: Boolean) {
        tokenField.hint = if (tokenSaved) "•••• (đã lưu — nhập để thay)" else "Dán token Hugging Face (chỉ đọc)"
        deleteToken.isEnabled = tokenSaved
        deleteToken.alpha = if (tokenSaved) 1f else 0.4f
        deleteToken.setOnClickListener { if (deleteToken.isEnabled) onDeleteToken() }
    }

    /**
     * [items]: the translator catalog (TranslatorCatalog.build, statuses with "Đang dùng cho …"), [rows]: the Marian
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
                text = heading; textSize = 13f; setTextColor(ScreenTheme.primary); typeface = Typeface.DEFAULT_BOLD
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
                        typeface = if (item.usedFor.isNotEmpty()) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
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
                        // a missing model is downloaded first, a provider without key opens its page (the controller decides)
                        for ((mode, label) in listOf("one_shot" to "Cho Dịch một lần", "live" to "Cho Live")) {
                            if (mode !in item.usedFor) addView(action(label, free || item.group == "online", R.drawable.ic_outline_check) { onUse(item, mode) })
                        }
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

    private fun action(label: String, enabled: Boolean, icon: Int? = null, run: () -> Unit) = TextView(context).apply {
        text = label
        textSize = 13f
        setTextColor(ScreenTheme.onPrimary)
        setPadding(context.dp(12), context.dp(6), context.dp(12), context.dp(6))
        centerIconAndText()
        if (icon != null) {
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(icon)?.apply { setTint(ScreenTheme.onPrimary) }, null, null, null)
            compoundDrawablePadding = context.dp(4)
        }
        background = GradientDrawable().apply { setColor(accent); cornerRadius = context.dp(7).toFloat() }
        isEnabled = enabled
        alpha = if (enabled) 1f else 0.4f
        layoutParams = LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { setMargins(context.dp(6), context.dp(4), 0, 0) }
        setOnClickListener { if (isEnabled) run() }
    }
}
