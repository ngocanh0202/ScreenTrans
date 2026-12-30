package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.view.View
import android.widget.EditText
import android.widget.LinearLayout
import dev.screentrans.R
import dev.screentrans.core.profile.mergeTerms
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
    /** Saves the rows, read as "before" when the page was filled; returns all the game has now, null: they could not be saved. */
    private val onSave: (game: String, before: List<TermEdit.Row>, rows: List<TermEdit.Row>) -> List<TermEdit.Row>?,
    onReadAgain: () -> Unit,
    onClose: (() -> Unit)?,
) : SettingsPage(context, "Thuật ngữ", onClose), KeepsTyped {
    private class Typed(val game: String, val name: String, val saved: List<TermEdit.Row>, val rows: List<TermEdit.Row>)
    private class RowViews(val view: View, val source: EditText, val target: EditText, val caseSensitive: Boolean)

    private val readable = rows != null
    private var waiting: Typed? = null  // typed before the file could not be read: "Đọc lại" shows it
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
        showSave()
    }

    private fun showSave() = saveRow.enable(unsaved())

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
        for (typed in listOf(source, target)) typed.whenTyped(::showSave)
        return rv
    }

    private fun box(hint: String) = context.textBox(hint).apply { typeNames() }

    private fun save() {
        val typed = current()
        if (hasUnfinishedTerm(typed)) {
            message.say("Có dòng chưa có “Từ gốc”. Điền thêm hoặc xóa dòng đó rồi lưu lại.", ScreenTheme.errorText)
            return
        }
        val now = onSave(game, saved, TermEdit.clean(typed))
        if (now != null) {
            saved = now
            fill(now)
            message.say("Đã lưu. Áp dụng từ câu tiếp theo.", ScreenTheme.successText)
        } else message.say("Không lưu được. Các dòng vẫn còn ở đây, hãy thử lại.", ScreenTheme.errorText)
    }

    override fun unsaved(): Boolean =
        if (readable) TermEdit.clean(current()) != saved || hasUnfinishedTerm(current()) else waiting != null

    private fun current(): List<TermEdit.Row> =
        rowViews.map { TermEdit.Row(it.source.text.toString(), it.target.text.toString(), it.caseSensitive) }

    override val typedFor: String get() = game

    override fun typed(): Any? = waiting ?: if (unsaved()) Typed(game, gameName, saved, current()) else null

    /** The file may have been changed since: of what was typed only the user's own changes count. */
    override fun typeAgain(before: Any): Boolean {
        if (before !is Typed) return true
        if (!readable) {
            waiting = before
            return false
        }
        if (before.game == game) return true.also { fill(mergeTerms(before.saved, before.rows, saved)) }
        // the screen was turned while another game came: the terms stay with theirs, and saving reads its file again
        game = before.game
        gameName = before.name
        saved = before.saved
        about.text = "Game: $gameName"
        fill(before.rows)
        return true
    }
}
