package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Rect
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.InsetDrawable
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.history.Fix
import dev.screentrans.core.history.fixes
import dev.screentrans.core.ui.TermList
import dev.screentrans.core.ui.WordSelection
import screentrans.text.Segment
import screentrans.text.Terms

/**
 * Correct translations (AGENT.md §9): one edit box per sentence of [rows] (see correctable), then the terms. Shown as a
 * focusable overlay so the keyboard works over the game. It stays open until the owner removes it: what could not be
 * saved is still there.
 */
@SuppressLint("ViewConstructor")
class CorrectView(
    context: Context,
    private val rows: List<Segment>,
    common: Set<String>,
    known: Set<String>,
    private val onDone: (fixes: List<Fix>, terms: List<Pair<String, String?>>) -> Unit,
    private val onCancel: () -> Unit,
) : LinearLayout(context) {
    private val terms = TermPicker(context, rows.map { it.source })
    private val edits = rows.map { seg ->
        EditText(context).apply {
            minimumHeight = context.dp(TOUCH_DP)
            setText(seg.translation)
            hint = "Bản dịch"
            setHintTextColor(ScreenTheme.muted)
            setTextColor(ScreenTheme.text)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
        }
    }
    private val save = context.button("Lưu", R.drawable.ic_outline_check) {
        if (terms.addTyped()) onDone(fixes(rows, edits.map { it.text.toString() }), terms.items)
    }

    init {
        orientation = VERTICAL
        background = GradientDrawable().apply {
            setColor(ScreenTheme.translucent(ScreenTheme.page, 240))
            cornerRadius = context.dp(10).toFloat()
        }
        setPadding(context.dp(14), context.dp(10), context.dp(14), context.dp(8))
        addView(TextView(context).apply {
            text = "Sửa bản dịch (lần sau gặp đúng câu này sẽ dùng bản của bạn)"
            setTextColor(ScreenTheme.text)
        })
        val list = LinearLayout(context).apply { orientation = VERTICAL }
        rows.indices.forEach { s ->
            list.addView(terms.sentences[s])
            list.addView(edits[s])
        }
        list.addView(terms.selected)
        list.addView(terms)
        terms.suggest(common, known)
        addView(ScrollView(context).apply { addView(list) }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        addView(context.dashboardRow(context.button("Hủy", R.drawable.ic_outline_close) { onCancel() }, save))
    }

    /** While it is being saved it cannot be asked for again. */
    fun saving(now: Boolean) {
        save.isEnabled = !now
        save.alpha = if (now) 0.4f else 1f
    }
}

/**
 * Glossary terms are picked, not typed: tap a word of a source sentence (tap more words to extend), then "Giữ nguyên" or
 * "Dịch cố định" (only the Vietnamese is typed). Added terms are chips (tap to remove); likely names are suggested (tap to
 * keep). The owner places [sentences] and [selected]; everything else is this view. Same as windows/app/gui/correct_dialog.py.
 */
@SuppressLint("ViewConstructor")
class TermPicker(context: Context, private val sources: List<String>, private val onChange: () -> Unit = {}) : LinearLayout(context) {
    private val tokens = sources.map { Terms.tokens(it) }
    private val selection = WordSelection()
    private val terms = TermList()
    private val words = tokens.mapIndexed { s, line -> line.mapIndexed { i, word -> chip(word) { selection.tap(s, i); refresh() } } }

    /** The words of each sentence. */
    val sentences: List<View> = words.map { line -> FlowLayout(context).apply { line.forEach { addView(it) } } }

    /** What is selected, or how to select. */
    val selected: TextView = context.textLabel("", "caption", ScreenTheme.muted).apply {
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
    }
    private val target = context.textBox("").apply {
        inputType = InputType.TYPE_CLASS_TEXT
        imeOptions = EditorInfo.IME_ACTION_DONE
        setOnEditorActionListener { _, _, _ -> addTyped(); true }  // Enter adds, never saves
        whenTyped { hideHint(); onChange() }
    }
    private val keep = context.button("Giữ nguyên", R.drawable.ic_outline_block) { keepSelected() }
    private val fixed = context.button("Dịch cố định", R.drawable.ic_outline_edit) { addTyped() }
    private val needsWords = context.textLabel("Hãy chọn chữ ở câu gốc cho bản dịch cố định.", color = ScreenTheme.warning).apply {
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
        visibility = GONE
    }
    private val added = chips("Thuật ngữ đã thêm (chạm để xóa):")
    private val suggested = chips("Gợi ý tên riêng (chạm để giữ nguyên):")

    val items: List<Pair<String, String?>> get() = terms.items

    init {
        orientation = VERTICAL
        addDashboardItem(context.field("Bản dịch cố định", target), 8)
        addDashboardItem(context.dashboardRow(keep, fixed), 8)  // the box has its own row, its two buttons go under it
        addDashboardItem(needsWords, 8)
        for (group in listOf(added, suggested)) addDashboardItem(group.first, 12)
        refresh()
    }

    /** Likely names that are no [common] words and not yet [known] terms. */
    fun suggest(common: Set<String>, known: Set<String>) {
        val (group, flow) = suggested
        flow.removeAllViews()
        val there = items.map { it.first }
        for (name in Terms.suggestNames(sources, common, known + there)) {
            lateinit var view: TextView
            view = chip(name, R.drawable.ic_outline_plus) {
                terms.add(name, null)
                flow.removeView(view)
                group.visibility = shownIf(flow.childCount > 0)
                refresh()
            }
            flow.addView(view)
        }
        group.visibility = shownIf(flow.childCount > 0)
    }

    /** The fixed translation that is typed but not added yet, for the selected words; false: none are, the user is told. */
    fun addTyped(): Boolean {
        val typed = target.text.toString()
        if (typed.isBlank()) return true  // "Dịch cố định" needs the Vietnamese
        if (!terms.addTyped(selection.text(tokens), typed)) {
            needsWords.visibility = VISIBLE
            needsWords.post { needsWords.requestRectangleOnScreen(Rect(0, 0, needsWords.width, needsWords.height)) }
            return false
        }
        target.setText("")
        selection.clear()
        refresh()
        return true
    }

    private fun hideHint() {
        if (target.text.isBlank()) needsWords.visibility = GONE
    }

    fun unsaved(): Boolean = items.isNotEmpty() || target.text.isNotBlank()

    /** [saved] are in the glossary now; null: throw everything away. */
    fun drop(saved: List<Pair<String, String?>>? = null) {
        (saved ?: items).forEach { if (it in items) terms.remove(it.first) }
        if (saved == null) {
            target.setText("")
            selection.clear()
        }
        refresh()
    }

    /** What is picked and typed, for [restore] when the screen is made again. */
    fun state(): ArrayList<String> {
        val range = selection.words
        val picked = items.flatMap { (source, target) -> listOf(source, target.orEmpty()) }
        return ArrayList(listOf(target.text.toString(), "${selection.sentence}", "${range?.first}", "${range?.last}") + picked)
    }

    fun restore(state: List<String>) {
        val sentence = state[1].toInt()
        val first = state[2].toIntOrNull()
        val last = state[3].toIntOrNull()
        if (first != null && last != null && last in tokens.getOrNull(sentence).orEmpty().indices) selection.select(sentence, first..last)
        state.drop(4).chunked(2).forEach { (source, target) -> terms.add(source, target) }
        target.setText(state[0])
        refresh()
    }

    private fun keepSelected() {
        val source = selection.text(tokens)
        if (source.isEmpty()) return
        terms.add(source, null)
        selection.clear()
        refresh()
    }

    private fun refresh() {
        words.forEachIndexed { s, line ->
            line.forEachIndexed { i, view ->
                val on = selection.isSelected(s, i)
                view.isSelected = on
                view.paintChip(if (on) ScreenTheme.primary else ScreenTheme.elevated)
            }
        }
        val text = selection.text(tokens)
        selected.text = if (text.isEmpty()) "Chạm chữ ở câu gốc (chạm thêm để chọn cả cụm) để thêm thuật ngữ." else "Đã chọn: “$text”"
        // the box keeps what is typed in it, also when its words are not selected any more
        for (view in listOf(keep, fixed, target)) {
            view.isEnabled = text.isNotEmpty() || view === target && target.text.isNotEmpty()  // to clear it
            view.alpha = if (view.isEnabled) 1f else 0.4f
        }
        needsWords.visibility = GONE
        val (group, flow) = added
        flow.removeAllViews()
        for ((source, translation) in items) {
            val label = if (translation == null) "$source (giữ nguyên)" else "$source → $translation"
            flow.addView(chip(label, R.drawable.ic_outline_close) { terms.remove(source); refresh() })
        }
        group.visibility = shownIf(items.isNotEmpty())
        onChange()
    }

    private fun shownIf(yes: Boolean) = if (yes) VISIBLE else GONE

    private fun chips(title: String): Pair<View, FlowLayout> {
        val flow = FlowLayout(context)
        val group = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(context.textLabel(title, "caption", ScreenTheme.muted))
            addView(flow)
        }
        return group to flow
    }

    /** The shape is lower than what can be tapped: the chips of two lines keep apart. */
    private fun TextView.paintChip(color: Int) {
        background = InsetDrawable(ScreenTheme.box(context, color), 0, context.dp(5), 0, context.dp(5))
        setPadding(context.dp(8), 0, context.dp(8), 0)  // the background has set its own
        setTextColor(ScreenTheme.textOn(color))
    }

    private fun chip(label: String, icon: Int? = null, action: () -> Unit) = context.textLabel(label).apply {
        gravity = Gravity.CENTER
        minHeight = context.dp(TOUCH_DP)
        minWidth = context.dp(TOUCH_DP)
        actsAsButton(action)
        paintChip(ScreenTheme.elevated)
        if (icon != null) {
            setCompoundDrawablesWithIntrinsicBounds(context.outlineIcon(icon, ScreenTheme.text), null, null, null)
            compoundDrawablePadding = context.space("s")
        }
    }
}

/** Runs [action] after every change of the text, by whomever. */
internal fun EditText.whenTyped(action: () -> Unit) = addTextChangedListener(object : TextWatcher {
    override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
    override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = Unit
    override fun afterTextChanged(s: Editable?) = action()
})
