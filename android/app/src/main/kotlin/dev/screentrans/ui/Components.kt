package dev.screentrans.ui

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.RippleDrawable
import android.text.TextUtils
import android.view.ContextThemeWrapper
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowManager
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import android.widget.EditText
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.Switch
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.ui.Question
import dev.screentrans.core.ui.SentenceText
import dev.screentrans.core.ui.Tokens

// The reusable parts of the app's screens: the same shapes and colours as windows/app/gui/widgets.py (values: Tokens).

private val NAV_ICONS = mapOf(
    "home" to R.drawable.ic_outline_home,
    "history" to R.drawable.ic_outline_history,
    "terms" to R.drawable.ic_outline_terms,
    "settings" to R.drawable.ic_outline_settings,
)
internal const val TOUCH_DP = 48        // the least height of what can be tapped
private const val NAV_DP = 56
private const val EMPTY_TEXT_DP = 440  // a line of help stays short enough to read

/** A page with text the user typed: leaving it without saving asks first. */
interface TypedPage {
    fun unsaved(): Boolean
}

/**
 * What is typed outlives a turn of the screen, in memory only: a key can be among it, so it never goes into the saved state
 * of the screen, which Android writes to the disk.
 */
interface KeepsTyped : TypedPage {
    /** Null: nothing worth keeping. It must hold no view. */
    fun typed(): Any?

    /** [before]: what [typed] of the page this one replaces gave. False: it cannot be shown now, keep it. */
    fun typeAgain(before: Any): Boolean

    /** The game [typed] is about; "": it is about no game. */
    val typedFor: String get() = ""
}

internal fun Context.space(name: String): Int = dp(Tokens.SPACE.getValue(name))

/** A text in one of the sizes of Tokens.TYPE. */
internal fun Context.textLabel(text: String, type: String = "body", color: Int = ScreenTheme.text, bold: Boolean = false): TextView =
    dashboardLabel(text, Tokens.TYPE.getValue(type).toFloat(), color, bold)

/** mutate() keeps the tint to this drawable: copies of one icon share their state. */
internal fun Context.outlineIcon(icon: Int, color: Int): Drawable? = getDrawable(icon)?.mutate()?.apply { setTint(color) }

/** The one orange button of a screen: its main action. */
internal fun Context.primaryButton(label: String, icon: Int? = null, onClick: () -> Unit): Button =
    dashboardButton(label, ScreenTheme.primary, icon?.let { outlineIcon(it, ScreenTheme.onPrimary) }, onClick)
        .apply { typeface = Typeface.DEFAULT_BOLD }

internal fun Context.button(label: String, icon: Int? = null, onClick: () -> Unit): Button =
    dashboardButton(label, icon = icon?.let { outlineIcon(it, ScreenTheme.primary) }, action = onClick)

/**
 * Opens a list: what is chosen at the start, an arrow at the end, like the choice boxes of the Windows app. It says all of
 * it, on as many lines as that takes. The caller tells a screen reader what it chooses.
 */
internal fun Context.choiceBox(onClick: () -> Unit): Button = Button(this).apply {
    isAllCaps = false
    textSize = 14f
    minimumWidth = 0
    minHeight = dp(TOUCH_DP)
    stateListAnimator = null
    gravity = Gravity.START or Gravity.CENTER_VERTICAL
    val side = space("m")
    val gap = space("s")
    setPadding(side, gap, side, gap)
    setCompoundDrawablesRelativeWithIntrinsicBounds(null, null, outlineIcon(R.drawable.ic_outline_arrow_down, ScreenTheme.muted), null)
    compoundDrawablePadding = gap
    paintDashboardButton(ScreenTheme.elevated)
    setOnClickListener { onClick() }
}

/** Lit while touched; no shape of its own, for rows that lines keep apart. */
private fun rowBackground() = RippleDrawable(ColorStateList.valueOf(ScreenTheme.glow), null, ColorDrawable(Color.WHITE))

internal fun LinearLayout.addLine() {
    addView(View(context).apply { setBackgroundColor(ScreenTheme.border) },
        LinearLayout.LayoutParams(MATCH_PARENT, context.dp(1).coerceAtLeast(1)))
}

/** A layout that is tapped as a whole: a screen reader calls it a button. */
internal fun View.tapsAsButton(action: () -> Unit) {
    background = rowBackground()
    actsAsButton(action)
}

/** The same with the view's own look. */
internal fun View.actsAsButton(action: () -> Unit) {
    setOnClickListener { action() }
    accessibilityDelegate = object : View.AccessibilityDelegate() {
        override fun onInitializeAccessibilityNodeInfo(host: View, info: AccessibilityNodeInfo) {
            super.onInitializeAccessibilityNodeInfo(host, info)
            info.className = Button::class.java.name
        }
    }
}

/** The tabs at the bottom, [items] as in Tokens.NAV. The highlight moves only with [show]: the page in front may ask first. */
internal fun Context.bottomNav(items: List<Pair<String, String>>, onSelect: (String) -> Unit) = BottomNav(this, items, onSelect)

@SuppressLint("ViewConstructor")
class BottomNav(context: Context, items: List<Pair<String, String>>, onSelect: (String) -> Unit) : LinearLayout(context) {
    private class Tab(val view: View, val icon: ImageView, val label: TextView)

    private val tabs = LinkedHashMap<String, Tab>()

    init {
        orientation = VERTICAL
        addLine()
        val row = LinearLayout(context)
        for ((id, name) in items) {
            val icon = ImageView(context).apply {
                NAV_ICONS[id]?.let { setImageResource(it) }
                importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
            }
            val label = context.textLabel(name, "caption").apply {
                gravity = Gravity.CENTER
                maxLines = 2  // the largest system text does not fit on one
                ellipsize = TextUtils.TruncateAt.END
            }
            val view = LinearLayout(context).apply {
                orientation = VERTICAL
                gravity = Gravity.CENTER
                minimumHeight = context.dp(NAV_DP)
                val gap = context.space("xs")
                setPadding(gap, gap, gap, gap)
                addView(icon, LayoutParams(context.dp(24), context.dp(24)))
                addView(label, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
                tapsAsButton { onSelect(id) }
            }
            row.addView(view, LayoutParams(0, MATCH_PARENT, 1f))
            tabs[id] = Tab(view, icon, label)
        }
        addView(row, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    }

    fun show(current: String) {
        for ((id, tab) in tabs) {
            val selected = id == current
            val color = if (selected) ScreenTheme.primary else ScreenTheme.muted
            tab.view.isSelected = selected
            tab.icon.setColorFilter(color)
            tab.label.setTextColor(color)
            tab.label.typeface = if (selected) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
        }
    }
}

/** A choice between a few short [options] (value to label) side by side. A tap asks; what is chosen shows with show. */
internal fun Context.segmented(options: List<Pair<String, String>>, onSelect: (String) -> Unit) = Segmented(this, options, onSelect)

@SuppressLint("ViewConstructor")
class Segmented(context: Context, options: List<Pair<String, String>>, onSelect: (String) -> Unit) : LinearLayout(context) {
    private val buttons = LinkedHashMap<String, Button>()

    /** The chosen one; empty: none yet. */
    var value = ""
        private set

    init {
        background = ScreenTheme.box(context, ScreenTheme.surface, ScreenTheme.border)
        val gap = context.space("xs")
        setPadding(gap, gap, gap, gap)
        for ((option, label) in options) {
            val button = context.dashboardButton(label) { if (option != value) onSelect(option) }
            addView(button, LayoutParams(0, MATCH_PARENT, 1f).apply { if (buttons.isNotEmpty()) marginStart = gap })
            buttons[option] = button
        }
        show("")
    }

    fun show(chosen: String) {
        value = chosen
        for ((option, button) in buttons) {
            val selected = option == chosen
            button.isSelected = selected
            // not orange: that is for the screen's main button
            button.background = RippleDrawable(ColorStateList.valueOf(ScreenTheme.glow),
                ScreenTheme.box(context, if (selected) ScreenTheme.border else Color.TRANSPARENT), ScreenTheme.box(context, Color.WHITE))
            button.setTextColor(if (selected) ScreenTheme.text else ScreenTheme.muted)
            button.typeface = if (selected) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
        }
    }
}

/** [giảm] value [tăng] over fixed steps; [name]: what they change, for a screen reader. A tap asks, like [segmented]. */
internal fun Context.stepper(name: String, onStep: (up: Boolean) -> Unit) = Stepper(this, name, onStep)

@SuppressLint("ViewConstructor")
class Stepper(context: Context, name: String, onStep: (up: Boolean) -> Unit) : LinearLayout(context) {
    private val value = context.textLabel("", bold = true).apply {
        gravity = Gravity.CENTER
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
    }
    private val down = step(R.drawable.ic_outline_minus, "Giảm: $name") { onStep(false) }
    private val up = step(R.drawable.ic_outline_plus, "Tăng: $name") { onStep(true) }

    init {
        gravity = Gravity.CENTER_VERTICAL
        background = ScreenTheme.box(context, ScreenTheme.elevated, ScreenTheme.border)
        val size = context.dp(TOUCH_DP)
        addView(down, LayoutParams(size, size))
        addView(value, LayoutParams(0, WRAP_CONTENT, 1f))
        addView(up, LayoutParams(size, size))
    }

    fun show(text: String, canDown: Boolean, canUp: Boolean) {
        if (value.text.toString() != text) value.text = text
        for ((button, can) in listOf(down to canDown, up to canUp)) {
            button.isEnabled = can
            button.alpha = if (can) 1f else 0.4f
        }
    }

    private fun step(icon: Int, spoken: String, action: () -> Unit) = ImageButton(context).apply {
        setImageDrawable(context.outlineIcon(icon, ScreenTheme.text))
        contentDescription = spoken
        background = rowBackground()
        setOnClickListener { action() }
    }
}

/** A box to type in, for [field]. */
internal fun Context.textBox(hint: String): EditText = EditText(this).apply {
    this.hint = hint
    textSize = 14f
    minimumHeight = dp(TOUCH_DP)  // not minHeight: a single-line inputType replaces that by one line
    setTextColor(ScreenTheme.text)
    setHintTextColor(ScreenTheme.muted)
    background = ScreenTheme.box(context, ScreenTheme.elevated, ScreenTheme.border)
    val side = space("m")
    val gap = space("s")
    setPadding(side, gap, side, gap)
}

/** A form row: the label, the control on a full row under it, then its [notes] (a warning, "Đang dùng: …"). */
internal fun Context.field(label: String, control: View, vararg notes: View): LinearLayout = LinearLayout(this).apply {
    orientation = LinearLayout.VERTICAL
    if (control.id == View.NO_ID) {
        control.id = View.generateViewId()  // for labelFor
        // Views with an id go into the saved state of the screen: a typed key must not, and such an id is another
        // view's after a restart.
        control.isSaveEnabled = false
    }
    addView(context.textLabel(label).apply { labelFor = control.id })
    addDashboardItem(control, Tokens.SPACE.getValue("xs"))
    for (note in notes) addDashboardItem(note, Tokens.SPACE.getValue("xs"))
}

/** One of [options] (value to label), in a box that opens the list; [name]: what it chooses, for a screen reader. */
@SuppressLint("ViewConstructor")
class ChoiceButton(context: Context, private val name: String, private val onSelect: (String) -> Unit) : LinearLayout(context) {
    private var options: List<Pair<String, String>> = emptyList()
    private val button: Button = context.choiceBox(::openList)

    var value = ""
        private set

    init {
        addView(button, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    }

    fun show(options: List<Pair<String, String>>, chosen: String) {
        this.options = options
        value = chosen
        val label = options.firstOrNull { it.first == chosen }?.second.orEmpty()
        if (button.text.toString() != label) button.text = label
        button.contentDescription = "$name. Đang chọn $label"
    }

    override fun setEnabled(enabled: Boolean) {
        super.setEnabled(enabled)
        button.enable(enabled)
    }

    private fun openList() = PopupMenu(context, button).run {
        for ((option, label) in options) {
            menu.add(choiceText(label, "", option == value)).setOnMenuItemClickListener { onSelect(option); true }
        }
        show()
    }
}

internal fun View.enable(on: Boolean) {
    isEnabled = on
    alpha = if (on) 1f else 0.4f
}

/** A switch with its name before it and what it means under it. A tap asks; the state shows with show. */
@SuppressLint("ViewConstructor")
class SwitchRow(context: Context, label: String, note: String, onToggle: (Boolean) -> Unit) : LinearLayout(context) {
    @SuppressLint("UseSwitchCompatOrMaterialCode")  // no library: the platform's own switch, in the theme's colours
    private val switch = Switch(context).apply {
        text = label
        textSize = Tokens.TYPE.getValue("body").toFloat()
        setTextColor(ScreenTheme.text)
        minHeight = context.dp(TOUCH_DP)
        isSaveEnabled = false
        // not left to the theme: over the game there is none of ours
        fun tint(on: Int, off: Int) = ColorStateList(arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf()), intArrayOf(on, off))
        thumbTintList = tint(ScreenTheme.primary, ScreenTheme.muted)
        trackTintList = tint(ScreenTheme.primary, ScreenTheme.muted)
    }
    private var shown = false

    init {
        orientation = VERTICAL
        switch.setOnClickListener {
            val wanted = switch.isChecked
            switch.isChecked = shown
            onToggle(wanted)
        }
        addView(switch, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        addView(context.textLabel(note, "caption", ScreenTheme.muted), LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    }

    override fun setEnabled(enabled: Boolean) {
        super.setEnabled(enabled)
        switch.isEnabled = enabled
    }

    fun show(on: Boolean) {
        shown = on
        switch.isChecked = on
    }
}

/** What came of the last action, read out when it changes; no room while it is empty. */
class MessageLine(context: Context) : TextView(context) {
    init {
        textSize = Tokens.TYPE.getValue("caption").toFloat()
        accessibilityLiveRegion = ACCESSIBILITY_LIVE_REGION_POLITE
        say("")
    }

    fun say(message: String, color: Int = ScreenTheme.text) {
        setTextColor(color)
        if (text.toString() != message) text = message
        visibility = if (message.isEmpty()) GONE else VISIBLE
    }
}

/**
 * Asks [question]; its "no" does nothing. The dialog goes with [anchor]'s window, over the game as well as on the app's own
 * screen.
 */
internal fun askFirst(anchor: View, question: Question, onYes: () -> Unit) {
    if (!anchor.isAttachedToWindow) return
    val context = anchor.context
    val dialog = AlertDialog.Builder(if (context is Activity) context else ContextThemeWrapper(context, R.style.ScreenTransTheme))
        .setTitle(question.title)
        .setMessage(question.text)
        .setPositiveButton(question.no, null)
        .setNegativeButton(question.yes) { _, _ -> onYes() }
        .create()
    if (context !is Activity) dialog.window?.setType(WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY)
    val gone = object : View.OnAttachStateChangeListener {
        override fun onViewAttachedToWindow(v: View) = Unit
        override fun onViewDetachedFromWindow(v: View) = dialog.dismiss()
    }
    anchor.addOnAttachStateChangeListener(gone)
    dialog.setOnDismissListener { anchor.removeOnAttachStateChangeListener(gone) }
    dialog.show()
}

/** A translated sentence: the translation, its source under it, "Phụ đề" / "Đã sửa" at the end. */
internal fun Context.sentenceRow(entry: HistoryEntry, onClick: (HistoryEntry) -> Unit) = SentenceRow(this, onClick).apply { show(entry) }

/** [show] gives a recycled row another sentence. */
@SuppressLint("ViewConstructor")
class SentenceRow(context: Context, private val onClick: (HistoryEntry) -> Unit) : LinearLayout(context) {
    private var entry: HistoryEntry? = null
    private val translation = line("body", ScreenTheme.text)
    private val source = line("caption", ScreenTheme.muted)
    private val tagLabel = context.textLabel("", "caption", ScreenTheme.muted)

    init {
        orientation = VERTICAL
        val texts = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(translation)
            addView(source)
        }
        val gap = context.space("s")
        addView(LinearLayout(context).apply {
            minimumHeight = context.dp(TOUCH_DP)
            setPadding(gap, gap, gap, gap)
            addView(texts, LayoutParams(0, WRAP_CONTENT, 1f))
            addView(tagLabel, LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginStart = context.space("m") })
        }, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        addLine()
        tapsAsButton { entry?.let(onClick) }
    }

    fun show(entry: HistoryEntry) {
        this.entry = entry
        val shown = SentenceText.of(entry)
        translation.text = shown.translation
        source.text = shown.source
        tagLabel.text = shown.tag
        tagLabel.visibility = if (shown.tag.isEmpty()) GONE else VISIBLE
        contentDescription = shown.spoken
    }

    private fun line(type: String, color: Int) = context.textLabel("", type, color).apply {
        maxLines = 2
        ellipsize = TextUtils.TruncateAt.END
    }
}

/** What a page shows while it has no data: what is missing, what to do next, and (with [action]) its button. */
internal fun Context.emptyState(title: String, text: String, action: String = "", onClick: () -> Unit = {}): View =
    LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        gravity = Gravity.CENTER
        val gap = context.space("s")
        val labels = listOf(context.textLabel(title, "section", bold = true), context.textLabel(text, "caption", ScreenTheme.muted))
        for (label in labels) {
            label.gravity = Gravity.CENTER
            label.maxWidth = context.dp(EMPTY_TEXT_DP)
            addView(label, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { bottomMargin = gap })
        }
        if (action.isNotEmpty()) {
            addView(context.primaryButton(action, onClick = onClick),
                LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = gap })
        }
    }

/** An entry of a list that opens a page: its icon, its name and what is set there now. */
internal fun Context.listRow(icon: Int, title: String, value: String, onClick: () -> Unit) =
    ListRow(this, icon, title, onClick).apply { show(value) }

@SuppressLint("ViewConstructor")
class ListRow(context: Context, icon: Int, title: String, onClick: () -> Unit) : LinearLayout(context) {
    private val value = context.textLabel("", "caption", ScreenTheme.muted)

    init {
        orientation = VERTICAL
        val texts = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(context.textLabel(title))
            addView(value)
        }
        val gap = context.space("m")
        addView(LinearLayout(context).apply {
            gravity = Gravity.CENTER_VERTICAL
            minimumHeight = context.dp(TOUCH_DP)
            setPadding(0, gap, 0, gap)
            addView(ImageView(context).apply {
                setImageDrawable(context.outlineIcon(icon, ScreenTheme.primary))
                importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
            }, LayoutParams(context.dp(24), context.dp(24)))
            addView(texts, LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = gap; marginEnd = gap })
            addView(context.textLabel("›", "title", ScreenTheme.muted).apply {
                importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
            })
        }, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        addLine()
        tapsAsButton(onClick)
    }

    /** What is set there now. */
    fun show(now: String) {
        value.text = now
        value.visibility = if (now.isEmpty()) GONE else VISIBLE
    }
}
