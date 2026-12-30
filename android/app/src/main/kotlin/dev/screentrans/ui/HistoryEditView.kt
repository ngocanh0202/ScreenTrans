package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.os.Bundle
import android.text.InputType
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.BaseInputConnection
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import dev.screentrans.R
import dev.screentrans.core.history.CorrectionDraft
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.history.Saved

private const val SAVE_NOTE = "Lần sau gặp đúng câu này sẽ dùng bản của bạn."
private const val SAVED = "Đã lưu. $SAVE_NOTE"
internal const val NOT_SAVED = "Không lưu được. Nội dung vẫn còn ở đây, hãy thử lại."
internal const val RESTORING = "Đang khôi phục dữ liệu. Xong rồi mới sửa được."

/**
 * One sentence of the history: its translation to correct, and terms to add from its source. A subtitle is only read.
 * [onSave] saves for the game of the sentence and answers with [saved]; nothing typed goes before that. [before]: the [state]
 * of the page when the screen is made again.
 */
@SuppressLint("ViewConstructor")
class HistoryEditView(context: Context, entry: HistoryEntry, before: Bundle?,
                      private val onSave: (page: HistoryEditView, text: String, terms: List<Pair<String, String?>>) -> Unit) :
    ScrollView(context), TypedPage {
    private var ready = false  // the parts report changes while they are made, too
    private val draft = CorrectionDraft(entry, before?.getString("given") ?: entry.translation)
    val entry: HistoryEntry get() = draft.entry

    private val game = context.textLabel("", "caption", ScreenTheme.muted)
    private val terms = TermPicker(context, listOf(entry.source), ::typed)
    private val box = context.textBox("").apply {
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
        minLines = 2
        setText(draft.given)
        whenTyped(::typed)
    }
    private val read = context.textLabel(draft.given).apply { setTextIsSelectable(true) }
    private val save = context.primaryButton("Lưu bản sửa", R.drawable.ic_outline_check, ::askToSave)
    private val discard = context.button("Bỏ thay đổi", R.drawable.ic_outline_close, ::startOver)
    private val note = context.textLabel(SAVE_NOTE, "caption", ScreenTheme.muted).apply {
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
    }
    private var saving = false
    private var restoring = false

    init {
        isFillViewport = true
        val column = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        addView(column, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        fun heading(text: String) = context.textLabel(text, "title", bold = true).apply { isAccessibilityHeading = true }
        column.addView(heading(if (draft.readOnly) "Phụ đề" else "Sửa bản dịch"))
        column.addDashboardItem(game, 4)
        if (draft.readOnly) {
            column.addDashboardItem(context.textLabel("Phụ đề dịch sẵn, chỉ đọc. Bản dịch này lấy từ file phụ đề của game.",
                color = ScreenTheme.muted), 8)
            column.addDashboardItem(context.field("Câu gốc", context.textLabel(entry.source).apply { setTextIsSelectable(true) }), 12)
            column.addDashboardItem(context.field("Bản dịch", read), 12)
        } else {
            column.addDashboardItem(context.field("Câu gốc", terms.sentences.single(), terms.selected), 12)
            column.addDashboardItem(context.field("Bản dịch", box), 12)
            column.addDashboardItem(save, 12)
            column.addDashboardItem(discard, 8)
            column.addDashboardItem(note, 8)
            column.addDashboardItem(heading("Thuật ngữ").apply { textSize = 14f }, 16)
            column.addDashboardItem(terms, 4)
            before?.getString("box")?.let(box::setText)
            before?.getStringArrayList("terms")?.let(terms::restore)
        }
        ready = true
        typed()
    }

    /** What was read meanwhile: the [name] of the game, and what is no name worth suggesting. */
    fun show(name: String, common: Set<String>, known: Set<String>) {
        game.text = name
        if (!draft.readOnly) terms.suggest(common, known)
    }

    /** The history was read again, [now] is this sentence there. */
    fun follow(now: HistoryEntry?) {
        val text = box.text
        val composing = BaseInputConnection.getComposingSpanStart(text) != -1
        draft.follow(now, text.toString(), composing)?.let {
            read.text = it
            box.setText(it)
            box.setSelection(it.length)
        }
        showButtons()
    }

    fun restoring(now: Boolean) {
        if (now == restoring) return
        restoring = now
        note.text = if (now) RESTORING else SAVE_NOTE
        showButtons()
    }

    override fun unsaved(): Boolean = !draft.readOnly && (draft.correction(typedText()).isNotEmpty() || terms.unsaved())

    private fun typedText() = box.text.toString()

    private fun typed() {
        if (!ready) return
        if (!restoring) note.text = SAVE_NOTE
        showButtons()
    }

    private fun showButtons() {
        val unsaved = unsaved()
        enable(save, unsaved && !saving && !restoring)
        enable(discard, (unsaved || draft.changed(typedText())) && !saving)
    }

    private fun enable(button: Button, on: Boolean) {
        button.isEnabled = on
        button.alpha = if (on) 1f else 0.4f
    }

    private fun startOver() {
        box.setText(draft.startOver())
        terms.drop()
    }

    private fun askToSave() {
        terms.addTyped()
        val text = draft.correction(typedText())
        if (text.isEmpty() && terms.items.isEmpty()) {  // a fixed translation without its words
            note.text = "Hãy chọn chữ ở câu gốc cho bản dịch cố định."
            return
        }
        saving = true
        showButtons()
        onSave(this, text, terms.items)
    }

    /** Answers [onSave]. What could not be saved, or was typed meanwhile, stays as it is. */
    fun saved(result: Saved, text: String, added: List<Pair<String, String?>>) {
        saving = false
        if (result.text && text.isNotEmpty()) draft.saved(text, typedText())
        if (result.terms) terms.drop(added)
        note.text = if (result.all) SAVED else if (restoring) RESTORING else NOT_SAVED
        showButtons()
    }

    /** What is typed, for a page made again. */
    fun state() = Bundle().apply {
        val e = draft.entry
        putDouble("ts", e.ts)
        putStringArrayList("entry", arrayListOf(e.game, e.source, e.translation, e.engine, e.mode, e.kind))
        putBoolean("edited", e.edited)
        putString("given", draft.given)
        putString("box", typedText())
        putStringArrayList("terms", terms.state())
    }

    companion object {
        /** The sentence of a [state]. */
        fun entryOf(state: Bundle): HistoryEntry? {
            val texts = state.getStringArrayList("entry") ?: return null
            return HistoryEntry(state.getDouble("ts"), texts[0], texts[1], texts[2], texts[3], texts[4], state.getBoolean("edited"), texts[5])
        }
    }
}
