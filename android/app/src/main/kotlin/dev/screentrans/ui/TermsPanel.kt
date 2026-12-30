package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.view.View
import android.widget.EditText
import android.widget.LinearLayout
import dev.screentrans.R
import dev.screentrans.core.ui.hasUnfinishedTerm
import screentrans.text.TermEdit

/**
 * "Thuật ngữ" (Phase 5): the game's own glossary terms, each [từ gốc] and [dịch thành] on rows of their own. An empty "dịch
 * thành" keeps the source as is. Rows are cleaned (TermEdit.clean) before [onSave]. Same as the Windows page.
 */
@SuppressLint("ViewConstructor")
class TermsPanel(
    context: Context,
    private var game: String,
    private var gameName: String,
    /** Null: the file is there but cannot be read now; nothing can be typed, so nothing of it is lost. */
    rows: List<TermEdit.Row>?,
    /** False: they could not be saved. */
    private val onSave: (game: String, List<TermEdit.Row>) -> Boolean,
    onReadAgain: () -> Unit,
    onClose: (() -> Unit)?,
) : SettingsPage(context, "Thuật ngữ", onClose), KeepsTyped {
    private class Typed(val game: String, val name: String, val saved: List<TermEdit.Row>, val rows: List<TermEdit.Row>)
    private class RowViews(val view: View, val source: EditText, val target: EditText, val caseSensitive: Boolean)

    private val readable = rows != null
    private var saved = TermEdit.clean(rows.orEmpty())
    private val rowViews = mutableListOf<RowViews>()
    private val about = note("")
    private val list = LinearLayout(context).apply { orientation = VERTICAL }
    private val empty = context.emptyState("Game này chưa có thuật ngữ.", "Thêm tên riêng để giữ nguyên khi dịch.", "Thêm") { addNew() }
    private val message = MessageLine(context)
    private val addButton = context.button("Thêm", R.drawable.ic_outline_plus) { addNew() }
    private val saveRow = context.saveRow(::save) { fill(saved); message.say("") }

    init {
        add(about, "xs")
        if (rows == null) {
            add(context.emptyState("Chưa đọc được thuật ngữ của game này.", "File vẫn còn nguyên trên máy.", "Đọc lại", onReadAgain), "xl")
        } else {
            add(note("Từ gốc tiếng Anh và cách dịch. Để trống “Dịch thành” để giữ nguyên, ví dụ tên riêng."), "xs")
            add(list, null)
            add(empty, "xl")
            add(addButton)
            add(message, "s")
            add(saveRow)
            fill(rows)
        }
        about.text = "Game: $gameName"
    }

    private fun fill(rows: List<TermEdit.Row>) {
        list.removeAllViews()
        rowViews.clear()
        rows.forEach(::addRow)
        showParts()
    }

    /** One orange button at a time: "Thêm" while there is nothing, then "Lưu". */
    private fun showParts() {
        val nothing = rowViews.isEmpty() && saved.isEmpty()
        empty.visibility = if (nothing) VISIBLE else GONE
        addButton.visibility = if (nothing) GONE else VISIBLE
        saveRow.visibility = addButton.visibility
    }

    private fun addNew() {
        addRow(TermEdit.Row("", null)).source.requestFocus()
        message.say("")
        showParts()
    }

    private fun addRow(r: TermEdit.Row): RowViews {
        val source = box("").apply { setText(r.source) }
        val target = box("Trống = giữ nguyên").apply { setText(r.target.orEmpty()) }
        val view = LinearLayout(context).apply { orientation = VERTICAL }
        val rv = RowViews(view, source, target, r.caseSensitive)
        view.addDashboardItem(context.field("Từ gốc", source), 12)
        view.addDashboardItem(context.field("Dịch thành", target), 8)
        view.addDashboardItem(context.button("Xóa thuật ngữ", R.drawable.ic_outline_delete) {
            list.removeView(view)
            rowViews.remove(rv)
            message.say(if (rowViews.isEmpty() && saved.isNotEmpty()) "Đã bỏ mọi dòng. Bấm Lưu để xóa khỏi game." else "")
            showParts()
        }, 8)
        view.addDashboardItem(LinearLayout(context).apply { orientation = VERTICAL; addLine() }, 12)
        list.addView(view)
        rowViews.add(rv)
        return rv
    }

    private fun box(hint: String) = context.textBox(hint).apply { typeNames() }

    private fun save() {
        val typed = current()
        if (hasUnfinishedTerm(typed)) {
            message.say("Có dòng chưa có “Từ gốc”. Điền thêm hoặc xóa dòng đó rồi lưu lại.", ScreenTheme.error)
            return
        }
        val rows = TermEdit.clean(typed)
        if (onSave(game, rows)) {
            saved = rows
            fill(rows)
            message.say("Đã lưu. Áp dụng từ câu tiếp theo.", ScreenTheme.successText)
        } else message.say("Không lưu được. Các dòng vẫn còn ở đây, hãy thử lại.", ScreenTheme.error)
    }

    override fun unsaved(): Boolean = readable && (TermEdit.clean(current()) != saved || hasUnfinishedTerm(current()))

    private fun current(): List<TermEdit.Row> =
        rowViews.map { TermEdit.Row(it.source.text.toString(), it.target.text.toString(), it.caseSensitive) }

    override fun typed(): Any? = if (unsaved()) Typed(game, gameName, saved, current()) else null

    override fun typeAgain(before: Any) {
        if (before !is Typed || !readable) return
        game = before.game
        gameName = before.name
        saved = before.saved
        about.text = "Game: $gameName"
        fill(before.rows)
    }
}
