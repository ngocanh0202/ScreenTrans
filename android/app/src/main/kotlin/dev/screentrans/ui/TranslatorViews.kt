package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Typeface
import android.text.TextUtils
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
import dev.screentrans.core.model.TranslatorStatus

/** An 18dp icon beside texts that may wrap: what an icon says is always in the text as well. */
private fun Context.iconRow(icon: ImageView, texts: View) = LinearLayout(this).apply {
    orientation = LinearLayout.HORIZONTAL
    icon.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
    addView(icon, LinearLayout.LayoutParams(dp(18), dp(18)).apply { marginEnd = dp(6); topMargin = dp(1) })
    addView(texts, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
}

private fun ImageView.show(icon: Int, color: Int) {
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
    private val offline = segment("Ngoại tuyến", OFFLINE)
    private val online = segment("Trực tuyến", ONLINE)
    private val current: Button = context.dashboardButton("") { openList() }.apply {
        setSingleLine()
        ellipsize = TextUtils.TruncateAt.END
    }
    private val icon = ImageView(context)
    private val line = context.dashboardLabel("", 12f, ScreenTheme.muted).apply {
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    init {
        orientation = VERTICAL
        addView(context.dashboardRow(offline, online), LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        addDashboardItem(context.dashboardLabel("Model", 13f))
        addDashboardItem(current, 3)
        addDashboardItem(context.iconRow(icon, line), 6)
    }

    fun render(s: PickerState) {
        if (s == state) return  // nothing to read out again
        state = s
        mark(offline, s.kind == OFFLINE)
        mark(online, s.kind == ONLINE)
        current.text = s.currentLabel
        current.contentDescription = "Chọn model dịch. Đang chọn ${s.currentLabel}"
        when {
            s.status.kind == OFFLINE -> icon.show(R.drawable.ic_outline_lock, ScreenTheme.successText)
            s.status.stopped -> icon.show(R.drawable.ic_outline_block, ScreenTheme.muted)
            else -> icon.show(R.drawable.ic_outline_upload, ScreenTheme.primary)
        }
        if (line.text.toString() != s.status.line) line.text = s.status.line
    }

    private fun segment(label: String, kind: String): Button = context.dashboardButton(label) {
        val s = state
        if (s != null && s.kind != kind) s.targets[kind]?.let { (provider, model) -> onChoose(s.game, provider, model) }
    }

    /** Not orange: that is for the screen's main button. */
    private fun mark(button: Button, selected: Boolean) {
        button.isSelected = selected
        button.paintDashboardButton(if (selected) ScreenTheme.border else ScreenTheme.elevated)
        button.typeface = if (selected) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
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
        addView(context.iconRow(icon, texts), LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        isScreenReaderFocusable = true
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
    }

    fun render(s: TranslatorStatus) {
        if (s == status) return
        status = s
        when {
            s.fallback.isNotEmpty() -> icon.show(R.drawable.ic_outline_lock, ScreenTheme.warning)
            s.kind == OFFLINE -> icon.show(R.drawable.ic_outline_lock, ScreenTheme.successText)
            else -> icon.show(R.drawable.ic_outline_upload, ScreenTheme.primary)
        }
        label.text = s.label
        note.text = s.note
        note.visibility = if (s.note.isEmpty()) GONE else VISIBLE
        contentDescription = s.spoken
    }
}
