package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.ui.PanelAction
import dev.screentrans.core.ui.PanelState
import dev.screentrans.core.ui.TranslateMode

/** One extra tile: icon, label, action. */
data class PanelTile(val icon: Int, val label: String, val action: () -> Unit)

/**
 * The bubble's panel as a grid of tiles:
 *   [Dịch 1 lần | Tự động]   [Vùng | Toàn màn hình]   [Chọn vùng | main button]
 * and a last row of [extras] (Sửa bản dịch, Cài đặt); above them [badge] (what translates now), below them [picker]
 * (the game's translator). It scrolls when the screen is low. Touching outside closes it.
 * Rules (what is enabled, what the main tile does) live in [PanelState].
 */
@SuppressLint("ViewConstructor")
class ControlPanel(
    context: Context,
    private var state: PanelState,
    private val onMode: (TranslateMode) -> Unit,
    private val onScope: (Boolean) -> Unit,
    private val onChooseRegion: () -> Unit,
    private val onPrimary: (PanelAction) -> Unit,
    extras: List<PanelTile>,
    badge: View,
    picker: View,
    private val onClose: () -> Unit,
) : LinearLayout(context) {
    private val accent = ScreenTheme.primary
    private val green = ScreenTheme.success
    private val red = ScreenTheme.error
    private val idle = ScreenTheme.elevated
    private val modeOnce = tile(R.drawable.ic_outline_one, "Dịch 1 lần") { onMode(TranslateMode.ONCE) }
    private val modeLive = tile(R.drawable.ic_outline_auto, "Tự động") { onMode(TranslateMode.LIVE) }
    private val scopeRegion = tile(R.drawable.ic_outline_region, "Vùng") { onScope(false) }
    private val scopeScreen = tile(R.drawable.ic_outline_screen, "Toàn màn hình") { onScope(true) }
    private val chooseRegion = tile(R.drawable.ic_outline_crop, "Chọn vùng") { onChooseRegion() }
    private val primary = tile(R.drawable.ic_outline_translate, "") { onPrimary(state.primary.first) }

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(8)
        setPadding(pad, pad, pad, pad)
        val body = LinearLayout(context).apply { orientation = VERTICAL }
        fun block(view: View) = body.addView(view, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT)
            .apply { setMargins(context.dp(5), context.dp(4), context.dp(5), context.dp(6)) })
        block(badge)
        body.addView(row(listOf(modeOnce, modeLive)))
        body.addView(row(listOf(scopeRegion, scopeScreen)))
        body.addView(row(listOf(chooseRegion, primary)))
        // last row: the two other things people need while playing (all the rest is in Settings)
        body.addView(row(extras.map { t -> tile(t.icon, t.label, small = true) { onClose(); t.action() }.also { paint(it, idle, true) } }))
        block(picker)
        addView(ScrollView(context).apply { addView(body) }, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        render(state)
    }

    /** Redraw after a toggle changed (the controller passes the new state). */
    fun render(s: PanelState) {
        state = s
        paint(modeOnce, if (s.mode == TranslateMode.ONCE) accent else idle, s.mode == TranslateMode.ONCE)
        paint(modeLive, if (s.mode == TranslateMode.LIVE) accent else idle, s.mode == TranslateMode.LIVE)
        paint(scopeRegion, if (!s.screen) accent else idle, !s.screen)
        paint(scopeScreen, if (s.screen) accent else idle, s.screen)
        paint(chooseRegion, idle, false)
        chooseRegion.isEnabled = s.chooseRegionEnabled
        chooseRegion.alpha = if (s.chooseRegionEnabled) 1f else 0.3f
        val (action, label) = s.primary
        (primary.getChildAt(0) as ImageView).setImageResource(
            when (action) {
                PanelAction.STOP_LIVE -> R.drawable.ic_outline_stop
                PanelAction.START_LIVE -> R.drawable.ic_outline_live
                else -> R.drawable.ic_outline_translate
            },
        )
        (primary.getChildAt(1) as TextView).text = label
        paint(primary, when (action) {
            PanelAction.START_LIVE -> green
            PanelAction.STOP_LIVE -> red
            else -> accent
        }, true)
    }

    private fun row(tiles: List<View>, columns: Int = 2) = LinearLayout(context).apply {
        orientation = HORIZONTAL
        tiles.forEach { addView(it, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { setMargins(context.dp(3), context.dp(3), context.dp(3), context.dp(3)) }) }
        repeat(columns - tiles.size) { addView(View(context), LayoutParams(0, 0, 1f).apply { setMargins(context.dp(3), 0, context.dp(3), 0) }) }
    }

    /** A square-ish tile: a big icon above a short label. */
    private fun tile(icon: Int, label: String, small: Boolean = false, action: () -> Unit) = LinearLayout(context).apply {
        orientation = VERTICAL
        gravity = Gravity.CENTER
        val size = context.dp(if (small) 74 else 96)
        minimumWidth = size
        minimumHeight = context.dp(if (small) 64 else 76)
        setPadding(context.dp(4), context.dp(6), context.dp(4), context.dp(6))
        background = GradientDrawable().apply { cornerRadius = context.dp(12).toFloat() }
        addView(ImageView(context).apply {
            setImageResource(icon)
            setColorFilter(ScreenTheme.text)
            scaleType = ImageView.ScaleType.CENTER_INSIDE
        }, LinearLayout.LayoutParams(context.dp(if (small) 20 else 24), context.dp(if (small) 20 else 24)))
        addView(TextView(context).apply {
            text = label
            gravity = Gravity.CENTER
            textSize = if (small) 11f else 13f
            setTextColor(ScreenTheme.text)
            maxLines = 2
        })
        setOnClickListener { action() }
    }

    private fun paint(tile: LinearLayout, color: Int, strong: Boolean) {
        (tile.background as GradientDrawable).setColor(color)
        (tile.getChildAt(0) as ImageView).setColorFilter(if (strong) ScreenTheme.textOn(color) else ScreenTheme.muted)
        (tile.getChildAt(1) as TextView).apply {
            setTextColor(if (strong) ScreenTheme.textOn(color) else ScreenTheme.muted)
            typeface = if (strong) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (e.actionMasked == MotionEvent.ACTION_OUTSIDE) {
            onClose()
            return true
        }
        return super.onTouchEvent(e)
    }
}
