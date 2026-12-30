package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.PopupMenu
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.model.OFFLINE
import dev.screentrans.core.model.ONLINE
import dev.screentrans.core.model.PickerState
import dev.screentrans.core.model.Sending
import dev.screentrans.core.model.TranslatorStatus

private const val ICON_SP = 18f

/**
 * An icon beside [texts] that may wrap, as large as the text asks for and at the middle of the first line, which is
 * [first]'s. What an icon says is always in the text as well.
 */
@SuppressLint("ViewConstructor")
private class IconRow(context: Context, private val icon: ImageView, private val texts: View, private val first: TextView) :
    LinearLayout(context) {
    init {
        val size = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, ICON_SP, resources.displayMetrics).toInt()
        val line = first.paint.fontMetricsInt.run { descent - ascent }
        icon.importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        addView(icon, LayoutParams(size, size).apply { marginEnd = context.dp(6) })
        // room above the text when the icon is higher than its first line
        addView(texts, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { topMargin = maxOf(0, (size - line + 1) / 2) })
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        super.onLayout(changed, l, t, r, b)
        val top = texts.top + if (first === texts) 0 else first.top
        val middle = top + first.baseline + first.paint.fontMetricsInt.run { ascent + descent } / 2
        icon.offsetTopAndBottom(middle - (icon.top + icon.bottom) / 2)
    }
}

/** The same icon wherever the app says where the text goes. */
private fun ImageView.show(status: TranslatorStatus) {
    val (icon, color) = when (status.sending) {
        Sending.ON_DEVICE -> R.drawable.ic_outline_lock to ScreenTheme.successText
        Sending.STOPPED -> R.drawable.ic_outline_block to ScreenTheme.muted
        Sending.TRYING -> R.drawable.ic_outline_upload to ScreenTheme.warning
        Sending.SENT -> R.drawable.ic_outline_upload to ScreenTheme.primary
    }
    setImageResource(icon)
    setColorFilter(color)
}

/**
 * The game's translator: [Ngoại tuyến | Trực tuyến], one list of the translators of that kind, and where the game's text
 * goes. The same words as TranslatorPicker of the Windows app. It shows what [render] was given: a choice shows only when
 * the app took it over.
 */
@SuppressLint("ViewConstructor")
class TranslatorPicker(
    context: Context,
    private val onChoose: (game: String, provider: String, model: String) -> Unit,
    /** The list opens. */
    private val onOpen: () -> Unit = {},
) : LinearLayout(context) {
    private var state: PickerState? = null
    private val kinds = context.segmented(listOf(OFFLINE to "Ngoại tuyến", ONLINE to "Trực tuyến")) { kind ->
        val s = state ?: return@segmented
        s.targets[kind]?.let { (provider, model) -> onChoose(s.game, provider, model) }
    }
    private val current: Button = context.choiceBox(::openList)
    private val icon = ImageView(context)
    private val line = context.dashboardLabel("", 12f, ScreenTheme.muted).apply {
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    private val note = context.dashboardLabel("", 12f, ScreenTheme.muted).apply { visibility = GONE }

    init {
        orientation = VERTICAL
        addView(kinds, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        addDashboardItem(context.dashboardLabel("Model", 13f))
        addDashboardItem(current, 3)
        addDashboardItem(IconRow(context, icon, line, first = line), 6)
        addDashboardItem(note, 4)
    }

    fun render(s: PickerState) {
        if (s == state) return  // nothing to read out again
        state = s
        kinds.show(s.kind)
        current.text = s.currentLabel
        current.contentDescription = "Chọn model dịch. Đang chọn ${s.currentLabel}"
        icon.show(s.status)
        if (line.text.toString() != s.status.line) line.text = s.status.line
        note.text = s.note
        note.visibility = if (s.note.isEmpty()) GONE else VISIBLE
    }

    private fun openList() {
        val s = state ?: return
        PopupMenu(context, current).apply {
            for (row in s.rows) {
                // the ✓ says "Đang dùng" already
                val status = row.status.removeSuffix(" · Đang dùng")
                menu.add(choiceText(row.label, status, row.inUse))
                    .setOnMenuItemClickListener { onChoose(s.game, row.provider, row.model); true }
            }
            show()
        }
        onOpen()
    }
}

/** What translates the game now: "Ngoại tuyến", "Trực tuyến · Gemini", or "Tạm dùng ngoại tuyến" with what stands in and why. */
class TranslatorBadge(context: Context) : LinearLayout(context) {
    private var status: TranslatorStatus? = null
    private val icon = ImageView(context)
    private val label: TextView = context.dashboardLabel("", 14f, bold = true)
    private val note: TextView = context.dashboardLabel("", 12f, ScreenTheme.muted)

    init {
        orientation = VERTICAL
        gravity = Gravity.CENTER_VERTICAL
        val texts = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(label)
            addView(note)
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS  // read as one sentence below
        }
        addView(IconRow(context, icon, texts, first = label), LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        isScreenReaderFocusable = true
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    fun render(s: TranslatorStatus) {
        if (s == status) return
        status = s
        icon.show(s)
        label.text = s.label
        note.text = s.note
        note.visibility = if (s.note.isEmpty()) GONE else VISIBLE
        contentDescription = s.spoken
    }
}
