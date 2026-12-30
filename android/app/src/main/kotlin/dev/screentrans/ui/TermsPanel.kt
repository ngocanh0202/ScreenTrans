package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.text.InputType
import android.view.Gravity
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import screentrans.text.TermEdit

/**
 * "📖 Thuật ngữ" (Phase 5): the game's own glossary terms, one row each [từ gốc | dịch thành | ✕], "+ Thêm",
 * Hủy / Lưu. An empty "dịch thành" keeps the source as is. Rows are cleaned (TermEdit.clean) before [onSave].
 * Same as the Windows "Thuật ngữ" window.
 */
@SuppressLint("ViewConstructor")
class TermsPanel(
    context: Context,
    game: String,
    rows: List<TermEdit.Row>,
    private val onSave: (List<TermEdit.Row>) -> Unit,
    private val onClose: () -> Unit,
) : LinearLayout(context), TypedPage {
    private val saved = TermEdit.clean(rows)
    private val idle = ScreenTheme.elevated
    private val list = LinearLayout(context).apply { orientation = VERTICAL }

    private class RowViews(val view: LinearLayout, val source: EditText, val target: EditText, val caseSensitive: Boolean)

    private val rowViews = mutableListOf<RowViews>()

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        addView(TextView(context).apply { text = "Thuật ngữ — $game"; textSize = 16f; setTextColor(ScreenTheme.text) })
        addView(TextView(context).apply {
            text = "Từ gốc tiếng Anh và cách dịch. Để trống \"dịch thành\" = giữ nguyên (tên riêng). Áp dụng ngay khi lưu."
            textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(4), 0, context.dp(6))
        })
        rows.forEach(::addRow)
        if (rows.isEmpty()) addRow(TermEdit.Row("", null))
        addView(ScrollView(context).apply { addView(list) }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        addView(LinearLayout(context).apply {
            orientation = HORIZONTAL
            addView(button("Thêm", R.drawable.ic_outline_plus) { addRow(TermEdit.Row("", null)).source.requestFocus() })
            addView(android.view.View(context), LayoutParams(0, 0, 1f))
            addView(button("Hủy", R.drawable.ic_outline_close) { onClose() })
            addView(button("Lưu", R.drawable.ic_outline_check) { onSave(TermEdit.clean(current())) })
        })
    }

    private fun addRow(r: TermEdit.Row): RowViews {
        val source = field("Từ gốc", r.source)
        val target = field("Dịch thành (trống = giữ nguyên)", r.target ?: "")
        val view = LinearLayout(context).apply {
            orientation = VERTICAL  // each box has its own row, the remove button goes under them
            setPadding(0, context.dp(4), 0, context.dp(8))
            addView(source)
            addView(target)
        }
        val rv = RowViews(view, source, target, r.caseSensitive)
        view.addView(TextView(context).apply {
            text = "Xóa thuật ngữ"
            textSize = 13f
            minHeight = context.dp(48)
            setTextColor(ScreenTheme.text)
            setPadding(context.dp(10), context.dp(6), context.dp(10), context.dp(6))
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_close)?.apply { setTint(ScreenTheme.text) }, null, null, null)
            compoundDrawablePadding = context.dp(4)
            centerIconAndText()
            background = GradientDrawable().apply { setColor(idle); cornerRadius = context.dp(6).toFloat() }
            setOnClickListener { list.removeView(view); rowViews.remove(rv) }
        }, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { gravity = Gravity.END })
        list.addView(view)
        rowViews.add(rv)
        return rv
    }

    override fun unsaved(): Boolean = TermEdit.clean(current()) != saved

    private fun current(): List<TermEdit.Row> =
        rowViews.map { TermEdit.Row(it.source.text.toString(), it.target.text.toString(), it.caseSensitive) }

    private fun field(hint: String, value: String) = EditText(context).apply {
        this.hint = hint
        setHintTextColor(ScreenTheme.muted)
        setTextColor(ScreenTheme.text)
        textSize = 14f
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        setText(value)
    }

    private fun button(label: String, icon: Int? = null, action: () -> Unit) = Button(context).apply {
        text = label
        isAllCaps = false
        centerIconAndText()
        setTextColor(ScreenTheme.text)
        setBackgroundColor(Color.TRANSPARENT)
        if (icon != null) {
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(icon)?.apply { setTint(ScreenTheme.text) }, null, null, null)
            compoundDrawablePadding = context.dp(4)
        }
        setOnClickListener { action() }
    }
}
