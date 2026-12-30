package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.content.res.Configuration
import android.graphics.Typeface
import android.text.InputType
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.Layout
import dev.screentrans.core.model.PickerState
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.profile.notesChanged
import dev.screentrans.core.ui.Tokens

// The groups of the settings (Tokens.SETTINGS_GROUPS), each a page of its own: the same names, controls and words as
// windows/app/gui/settings_page.py. The pages with their own data are in LlmPanel, ModelsPanel, SubtitlesPanel, DataPanel
// and UpdatePanel.

private val GROUP_ICONS = mapOf(
    "translator" to R.drawable.ic_outline_translate,
    "display" to R.drawable.ic_outline_display,
    "ocr" to R.drawable.ic_outline_ocr,
    "keys" to R.drawable.ic_outline_key,
    "models" to R.drawable.ic_outline_model,
    "subtitles" to R.drawable.ic_outline_notes,
    "data" to R.drawable.ic_outline_data,
    "update" to R.drawable.ic_outline_update,
)

/** Of [OcrScale], in order. */
private val OCR_SCALES = listOf(1f to "Thường (×1)", 1.5f to "Chữ nhỏ (×1,5)", 2f to "Chữ rất nhỏ (×2)")

data class SettingsValues(
    val readable: Boolean,
    val textScale: Float,
    val growLong: Boolean,
    /** Its name; [gameId] is what a change on a page is for: the game now may be another one by then. */
    val game: String,
    val gameId: String,
    val screenScope: Boolean = false,
    val ocrScale: Float = 1f,
    val dim: Float = Layout.DEFAULT_DIM,
)

/** What the app's own pages show of a game. */
class GameView(
    val id: String,
    val values: SettingsValues,
    val translator: PickerState,
    /** Mode to its chosen OCR and the "Đang dùng: …" line. */
    val ocr: Map<String, Pair<String, String>>,
    val needsRegion: Boolean,
    val notes: String,
    /** The line of each group of the settings. */
    val summary: Map<String, String>,
)

/** A page that shows what is set now, also what was changed elsewhere (the overlay, the home page) meanwhile. */
interface ShowsSettings {
    /** After a change here: at once. */
    fun show(values: SettingsValues) {}

    /** Everything, read again. */
    fun show(now: GameView) = show(now.values)
}

/**
 * A page of the settings: its [title] and its parts, one under another, all of which scroll: a low screen has room for
 * little else. [onClose]: it is shown over the game, on a panel of its own with "Đóng" always in sight; null: in the app,
 * whose frame leads back.
 */
@SuppressLint("ViewConstructor")
open class SettingsPage(context: Context, title: String, onClose: (() -> Unit)?) : LinearLayout(context) {
    private val body = LinearLayout(context).apply { orientation = VERTICAL }
    protected val scroll = ScrollView(context).apply {
        isFillViewport = true
        addView(body)
    }

    init {
        orientation = VERTICAL
        if (onClose != null) {
            background = ScreenTheme.panel(context)
            val pad = context.space("m")
            setPadding(pad, pad, pad, pad)
        }
        body.addView(context.textLabel(title, "title", bold = true).apply { isAccessibilityHeading = true })
        addView(scroll, LayoutParams(MATCH_PARENT, 0, 1f))
        if (onClose != null) addDashboardItem(context.button("Đóng", R.drawable.ic_outline_close, onClose), Tokens.SPACE.getValue("s"))
    }

    /** The next part, [gap] (Tokens.SPACE) under the last; null: right under it. */
    protected fun add(view: View, gap: String? = "m") = body.addDashboardItem(view, gap?.let(Tokens.SPACE::getValue) ?: 0)

    /** What follows belongs to [title]: a line and room keep it apart from what is above. */
    protected fun section(title: String) {
        val line = LinearLayout(context).apply { orientation = VERTICAL; addLine() }
        add(line, "l")
        add(heading(title), "l")
    }

    protected fun heading(title: String) = context.textLabel(title, "section", bold = true).apply { isAccessibilityHeading = true }

    protected fun note(text: String, color: Int = ScreenTheme.muted) = context.textLabel(text, "caption", color)
}

/** "Cài đặt": the groups with what is set in each. */
@SuppressLint("ViewConstructor")
class GroupList(context: Context, onOpen: (String) -> Unit) : SettingsPage(context, "Cài đặt", null), ShowsSettings {
    private val game = note("")
    private val rows = Tokens.SETTINGS_GROUPS.associate { (id, name) ->
        id to context.listRow(GROUP_ICONS.getValue(id), name, "") { onOpen(id) }
    }

    init {
        add(game, "xs")
        rows.values.forEachIndexed { i, row -> add(row, if (i == 0) "s" else null) }
    }

    override fun show(now: GameView) {
        game.text = "Game đang chọn: ${now.values.game}"
        for ((id, row) in rows) row.show(now.summary[id].orEmpty())
    }
}

/** "Bộ dịch": which translator the game uses, and what the online ones are told about it. */
@SuppressLint("ViewConstructor")
class TranslatorPage(
    context: Context,
    private var game: String,
    private var gameName: String,
    /** Shows and changes the game's translator; the owner renders it. */
    picker: View,
    private var savedNotes: String,
    /** The notes of the game [String] are now …; false: they could not be saved. */
    private val onSaveNotes: (game: String, notes: String) -> Boolean,
    onClose: (() -> Unit)?,
) : SettingsPage(context, "Bộ dịch", onClose), ShowsSettings, KeepsTyped {
    private data class Typed(val game: String, val name: String, val saved: String, val notes: String)

    private var current = gameName  // the picker's game
    private val name = note("")
    private val notesOf = note("")
    private val notes = context.textBox("Bối cảnh, nhân vật và cách xưng hô.\nVí dụ: Mira: nữ, gọi Tobin là \"bác\". Tobin gọi Mira là \"cháu\".").apply {
        inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
        minLines = 3
    }
    private val message = MessageLine(context)
    private val saveRow = context.saveRow(::save) { notes.setText(savedNotes); message.say("") }

    init {
        add(name, "xs")
        add(picker)
        section("Ghi chú cho bộ dịch trực tuyến")
        add(notesOf, "xs")
        add(context.field("Ghi chú game cho LLM", notes,
            note("Gửi kèm mỗi lần dịch bằng Gemini, OpenAI, Claude hoặc Custom server.")))
        add(message, "s")
        add(saveRow)
        notes.whenTyped(::showSave)
        follow(game, gameName, savedNotes)
    }

    private fun follow(id: String, title: String, text: String) {
        game = id
        gameName = title
        savedNotes = text
        notesOf.text = "Của game: $title"
        showName(current)
        if (notes.text.toString() != text) notes.setText(text)
        showSave()
    }

    private fun showSave() = saveRow.enable(notes.text.toString() != savedNotes)

    /** Of the game now; the notes name theirs when it is another one. */
    private fun showName(now: String) {
        current = now
        name.text = "Game: $now"
        notesOf.visibility = if (now == gameName) GONE else VISIBLE
    }

    private fun save() {
        val text = notes.text.toString().trim()
        if (onSaveNotes(game, text)) {
            savedNotes = text
            notes.setText(text)
            message.say("Đã lưu.", ScreenTheme.successText)
        } else message.say("Không lưu được. Nội dung vẫn còn ở đây, hãy thử lại.", ScreenTheme.errorText)
    }

    override fun show(values: SettingsValues) = showName(values.game)

    /** The picker is always about the game now; notes being typed stay with theirs, whose name stands over them. */
    override fun show(now: GameView) {
        showName(now.values.game)
        if (!unsaved() && (now.id != game || now.notes != savedNotes)) follow(now.id, now.values.game, now.notes)
        else if (now.id == game) meet(savedNotes, now.notes)
    }

    /** The notes are [now], they were [before] when the user began to type: what is typed stays. */
    private fun meet(before: String, now: String) {
        savedNotes = now
        showSave()
        if (notesChanged(before, notes.text.toString(), now)) message.say("Ghi chú đã đổi ở nơi khác. Lưu sẽ thay bản đó.")
    }

    override fun unsaved(): Boolean = notes.text.toString().trim() != savedNotes.trim()

    override val typedFor: String get() = game

    override fun typed(): Any? = if (unsaved()) Typed(game, gameName, savedNotes, notes.text.toString()) else null

    override fun typeAgain(before: Any): Boolean {
        if (before !is Typed) return true
        val now = savedNotes
        if (before.game != game) follow(before.game, before.name, before.saved)  // the screen was turned while another game came
        notes.setText(before.notes)
        if (before.game == game) meet(before.saved, now)
        return true
    }
}

/** "Lưu" (the page's orange button) and "Bỏ thay đổi", under what was typed; the page enables them only while something was. */
internal fun Context.saveRow(onSave: () -> Unit, onUndo: () -> Unit) = ButtonPair(this,
    button("Bỏ thay đổi", R.drawable.ic_outline_close, onUndo),
    primaryButton("Lưu", R.drawable.ic_outline_check, onSave),
)

/** What the controls of [DisplayControls] do; each takes effect at once. */
interface DisplayActions {
    fun setReadable(game: String, readable: Boolean)
    fun stepTextScale(up: Boolean)
    fun setGrowLong(grow: Boolean)
    fun stepDim(up: Boolean)
}

/** How translations look in the game: on the page "Hiển thị" and in the settings over the game. */
@SuppressLint("ViewConstructor")
class DisplayControls(context: Context, actions: DisplayActions) : LinearLayout(context) {
    private var game = ""
    private val style = context.segmented(listOf("classic" to "Dễ đọc", "match" to "Giống game")) { actions.setReadable(game, it == "classic") }
    private val scale = context.stepper("Cỡ chữ bản dịch") { actions.stepTextScale(it) }
    private val long = context.segmented(listOf("grow" to "Luôn trong màn hình", "shrink" to "Thu nhỏ để vừa")) { actions.setGrowLong(it == "grow") }
    private val dim = context.stepper("Độ tối nền") { actions.stepDim(it) }
    private val dimNote = context.textLabel("", "caption", ScreenTheme.muted)

    init {
        orientation = VERTICAL
        fun note(text: String) = context.textLabel(text, "caption", ScreenTheme.muted)
        addView(context.field("Cỡ chữ bản dịch", scale, note("So với cỡ chữ gốc trong game. Cho mọi game.")))
        val gap = Tokens.SPACE.getValue("l")
        addDashboardItem(context.field("Bản dịch dài", long, note("Giữ cỡ chữ đã chọn khi còn chỗ, hoặc ưu tiên thu nhỏ để vừa vùng chữ gốc.")), gap)
        addDashboardItem(context.field("Độ tối nền", dim, dimNote), gap)
        addDashboardItem(context.field("Kiểu bản dịch", style, note("Riêng từng game.")), gap)
    }

    fun show(v: SettingsValues) {
        game = v.gameId
        style.show(if (v.readable) "classic" else "match")
        long.show(if (v.growLong) "grow" else "shrink")
        scale.show("${Math.round(v.textScale * 100)}%", Layout.prevScale(v.textScale) != v.textScale, Layout.nextScale(v.textScale) != v.textScale)
        dim.show("${Math.round(v.dim * 100)}%", Layout.prevDim(v.dim) != v.dim, Layout.nextDim(v.dim) != v.dim)
        val live = Layout.shownDim(v.dim, Layout.CLICK_THROUGH_ALPHA)
        // Android lets touches reach the game only through an overlay at most 80 % opaque
        dimNote.text = "Chỉ dùng cho kiểu Dễ đọc." +
            if (live < v.dim) " Live hiện tối đa ${Math.round(live * 100)}% để vẫn chạm được vào game." else ""
    }
}

/** "Hiển thị": the controls beside (on a low, wide screen) or under a picture that shows what they do. */
@SuppressLint("ViewConstructor")
class DisplayPage(context: Context, actions: DisplayActions, onClose: (() -> Unit)?) :
    SettingsPage(context, "Hiển thị", onClose), ShowsSettings {
    private val game = note("")
    private val sample = SampleView(context)
    private val controls = DisplayControls(context, actions)

    init {
        add(game, "xs")
        val framed = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(sample, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addDashboardItem(note("Xem thử như khi Live. Live để chữ gốc hiện mờ phía sau, nhờ vậy bạn vẫn chạm được vào game."), Tokens.SPACE.getValue("xs"))
        }
        if (resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE) {
            // it stays in sight while the controls scroll
            removeView(scroll)
            addView(LinearLayout(context).apply {
                addView(framed, LayoutParams(0, WRAP_CONTENT, 1f))
                addView(scroll, LayoutParams(0, MATCH_PARENT, 1f).apply { marginStart = context.space("l") })
            }, 0, LayoutParams(MATCH_PARENT, 0, 1f))
        } else add(framed)
        add(controls, "l")
    }

    override fun show(values: SettingsValues) {
        game.text = "Game: ${values.game}"
        controls.show(values)
        sample.show(values)
    }
}

/** "Độ nhận diện chữ". */
@SuppressLint("ViewConstructor")
class OcrScale(context: Context, onSelect: (Float) -> Unit) : LinearLayout(context) {
    private val choice = ChoiceButton(context, "Độ nhận diện chữ") { onSelect(it.toFloat()) }

    init {
        orientation = VERTICAL
        addView(context.field("Độ nhận diện chữ", choice,
            context.textLabel("Bỏ sót chữ nhỏ? Tăng “Độ nhận diện chữ”. Cho mọi game.", "caption", ScreenTheme.muted)))
    }

    fun show(scale: Float) =
        choice.show(OCR_SCALES.map { (v, name) -> "$v" to name }, "${OCR_SCALES.firstOrNull { it.first == scale }?.first ?: 1f}")
}

/** "Nhận diện chữ": the OCR of each mode, for the game, and how finely it reads. */
@SuppressLint("ViewConstructor")
class OcrPage(context: Context, onChoose: (anchor: View, mode: String, game: String) -> Unit, onScale: (Float) -> Unit, onClose: (() -> Unit)?) :
    SettingsPage(context, "Nhận diện chữ", onClose), ShowsSettings {
    private class OcrMode(val mode: String, val label: String, val button: Button, val used: TextView)

    private var gameId = ""
    private val game = note("")
    private val modes = listOf(Profile.ONE_SHOT to "Bộ OCR, Dịch một lần", Profile.LIVE to "Bộ OCR, Live").map { (mode, label) ->
        val button = context.choiceBox {}.apply { setOnClickListener { onChoose(this, mode, gameId) } }
        OcrMode(mode, label, button, note(""))
    }
    private val scale = OcrScale(context, onScale)

    init {
        add(game, "xs")
        add(note("Bộ OCR là riêng từng game; mỗi chế độ có bộ của mình."), "xs")
        for (m in modes) {
            m.button.enable(false)  // until it is known for which game
            add(context.field(m.label, m.button, m.used), "l")
        }
        section("Chữ khó đọc")
        add(scale)
    }

    override fun show(values: SettingsValues) = scale.show(values.ocrScale)  // the rest is not read yet

    override fun show(now: GameView) {
        show(now.values)
        gameId = now.id
        game.text = "Game: ${now.values.game}"
        for (m in modes) {
            val (chosen, inUse) = now.ocr[m.mode] ?: continue
            if (m.button.text.toString() != chosen) m.button.text = chosen
            m.button.contentDescription = "${m.label}. Đang chọn $chosen"
            m.used.text = inUse
            m.button.enable(now.id.isNotEmpty())
        }
    }
}

/** A key, a token or a name: no suggestions, and nothing the keyboard may learn. */
internal fun EditText.typeNames(secret: Boolean = false) {
    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS or
        if (secret) InputType.TYPE_TEXT_VARIATION_PASSWORD else 0
    typeface = Typeface.DEFAULT  // a password box turns to another font
}
