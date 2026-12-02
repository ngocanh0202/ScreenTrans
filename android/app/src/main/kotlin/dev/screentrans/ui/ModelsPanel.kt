package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.InputType
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.model.ModelRow

/**
 * "🧠 Model" (Phase 5): the published models (Hugging Face) and the ones on the phone, one row each with
 * [Tải / Cập nhật] [Dùng] [Xóa]. The controller downloads and calls [render] with the new rows / progress.
 * Same as the Windows "Quản lý model" window. The 🔒 row: a read-only Hugging Face token for the private model list
 * (docs/superpowers/specs/2026-11-25-private-model-list-design.md), never shown again once saved.
 */
@SuppressLint("ViewConstructor")
class ModelsPanel(
    context: Context,
    private val onDownload: (ModelRow) -> Unit,
    private val onUse: (ModelRow) -> Unit,
    private val onDelete: (ModelRow) -> Unit,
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
    private val deleteToken = TextView(context)

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        addView(TextView(context).apply { text = "Model dịch trên máy"; textSize = 16f; setTextColor(ScreenTheme.text) })
        addView(note)
        addView(TextView(context).apply { text = "Model riêng tư"; textSize = 13f; setTextColor(ScreenTheme.text) })
        addView(repoField)
        addView(LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            addView(tokenField, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
            addView(action("Lưu token", true, R.drawable.ic_outline_check) {
                val token = tokenField.text.toString().filterNot { it.isWhitespace() }
                tokenField.setText("")
                onSaveToken(repoField.text.toString().trim(), token)
            })
            addView(deleteToken)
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
            setOnClickListener { onClose() }
        })
    }

    /** [tokenSaved]: a private-list token is stored (shown as such, never its value). */
    fun setTokenSaved(tokenSaved: Boolean) {
        tokenField.hint = if (tokenSaved) "•••• (đã lưu — nhập để thay)" else "Dán token Hugging Face (chỉ đọc)"
        deleteToken.text = "Xóa"
        deleteToken.textSize = 13f
        deleteToken.setTextColor(ScreenTheme.onPrimary)
        deleteToken.setPadding(context.dp(12), context.dp(6), context.dp(12), context.dp(6))
        deleteToken.setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_delete)?.apply { setTint(ScreenTheme.onPrimary) }, null, null, null)
        deleteToken.compoundDrawablePadding = context.dp(4)
        deleteToken.background = GradientDrawable().apply { setColor(accent); cornerRadius = context.dp(7).toFloat() }
        deleteToken.isEnabled = tokenSaved
        deleteToken.alpha = if (tokenSaved) 1f else 0.4f
        deleteToken.setOnClickListener { if (deleteToken.isEnabled) onDeleteToken() }
    }

    /** [busy]: the model being downloaded (its buttons and the others are disabled), [message] under the title. */
    fun render(rows: List<ModelRow>, busy: String?, message: String) {
        note.text = message
        list.removeAllViews()
        for (r in rows) {
            val status = when (r.status) {
                "installed" -> "Đã tải"
                "bundled" -> "Có sẵn trong app"
                "update" -> "Có bản mới (${mb(r.download)})"
                else -> "Chưa tải (${mb(r.download)})"
            }
            list.addView(LinearLayout(context).apply {
                orientation = VERTICAL
                background = GradientDrawable().apply { setColor(idle); cornerRadius = context.dp(9).toFloat() }
                setPadding(context.dp(10), context.dp(8), context.dp(10), context.dp(8))
                addView(TextView(context).apply {
                    text = r.label + if (r.active) " · đang dùng" else ""
                    textSize = 14f; setTextColor(ScreenTheme.text); typeface = if (r.active) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
                })
                addView(TextView(context).apply {
                    text = status + (r.version?.let { " · bản $it" } ?: "")
                    textSize = 12f; setTextColor(ScreenTheme.muted)
                })
                addView(LinearLayout(context).apply {
                    orientation = HORIZONTAL
                    gravity = Gravity.END
                    val free = busy == null
                    if (r.status == "missing" || r.status == "update") {
                        val icon = if (r.status == "update") R.drawable.ic_outline_update else R.drawable.ic_outline_download
                        addView(action(if (r.status == "update") "Cập nhật" else "Tải về", free, icon) { onDownload(r) })
                    }
                    if (!r.active) addView(action("Dùng", free, R.drawable.ic_outline_check) { onUse(r) })
                    if (r.deletable && !r.active) addView(action("Xóa", free, R.drawable.ic_outline_delete) { onDelete(r) })
                })
            }, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { setMargins(0, context.dp(4), 0, context.dp(4)) })
        }
    }

    private fun mb(bytes: Long) = "${bytes / 1_000_000} MB"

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
