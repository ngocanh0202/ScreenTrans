package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.view.MotionEvent
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import dev.screentrans.R

data class SettingsValues(
    val readable: Boolean,
    val textScale: Float,
    val growLong: Boolean,
    val game: String,
    val screenScope: Boolean = false,
    val ocrScale: Float = 1f,
    val dim: Float = dev.screentrans.core.Layout.DEFAULT_DIM,
)

@SuppressLint("ViewConstructor")
class SettingsPanel(
    context: Context,
    values: SettingsValues,
    onReadable: (Boolean) -> Unit,
    onScale: (up: Boolean) -> Unit,
    onDim: (up: Boolean) -> Unit,
    onGrowLong: (Boolean) -> Unit,
    onOcrScale: (Float) -> Unit,
    /** The game's translator (TranslatorPicker); the caller renders it. */
    translator: android.view.View,
    onKeys: () -> Unit,
    onModels: () -> Unit,
    tools: List<PanelTile>,
    updateTiles: List<PanelTile> = emptyList(),
    private val onClose: (() -> Unit)?,
) : LinearLayout(context) {
    private val readable = context.dashboardButton("Dễ đọc", icon = context.getDrawable(R.drawable.ic_outline_display)?.apply { setTint(ScreenTheme.primary) }) { onReadable(true) }
    private val likeGame = context.dashboardButton("Giống game", icon = context.getDrawable(R.drawable.ic_outline_display)?.apply { setTint(ScreenTheme.primary) }) { onReadable(false) }
    private val grow = context.dashboardButton("Luôn trong màn hình", icon = context.getDrawable(R.drawable.ic_outline_screen)?.apply { setTint(ScreenTheme.primary) }) { onGrowLong(true) }
    private val shrink = context.dashboardButton("Thu nhỏ để vừa", icon = context.getDrawable(R.drawable.ic_outline_screen)?.apply { setTint(ScreenTheme.primary) }) { onGrowLong(false) }
    private val scale = context.dashboardLabel("", 15f, bold = true).apply { gravity = android.view.Gravity.CENTER }
    private val dim = context.dashboardLabel("", 15f, bold = true).apply { gravity = android.view.Gravity.CENTER }
    private val dimNote = context.dashboardLabel("", 12f, ScreenTheme.muted)
    private val ocrScaleId = android.view.View.generateViewId()
    private val ocrScales = linkedMapOf(1f to "Thường (×1)", 1.5f to "Chữ nhỏ (×1,5)", 2f to "Chữ rất nhỏ (×2)")
    private val ocrScale = context.dashboardButton("") {
        android.widget.PopupMenu(context, findViewById(ocrScaleId)).apply {
            ocrScales.values.forEachIndexed { index, label -> menu.add(0, index, index, label) }
            setOnMenuItemClickListener { item ->
                onOcrScale(ocrScales.keys.elementAt(item.itemId))
                true
            }
            show()
        }
    }.apply { id = ocrScaleId }
    private val profile = context.dashboardLabel("", 13f, ScreenTheme.muted)

    // update tile(s) rendered at the bottom; state declared BEFORE init so renderUpdateTiles is safe to call in init
    private var updateCard: LinearLayout? = null
    private val updateButtons = mutableListOf<Button>()

    private fun renderUpdateTiles(card: LinearLayout, tiles: List<PanelTile>) {
        updateCard = card
        updateButtons.forEach { card.removeView(it) }
        updateButtons.clear()
        tiles.forEach { tile ->
            val b = context.dashboardButton(tile.label, icon = context.getDrawable(tile.icon)?.apply { setTint(ScreenTheme.primary) }) { open(tile.action) }
            updateButtons.add(b)
            card.addDashboardItem(b)
        }
    }

    /** Re-render only the update tile(s) at the bottom (manual-check state changes). */
    fun renderUpdate(updateTiles: List<PanelTile>) {
        updateCard?.let { renderUpdateTiles(it, updateTiles) }
    }

    init {
        orientation = VERTICAL
        if (onClose != null) {
            background = ScreenTheme.panel(context)
            val pad = context.dp(12)
            setPadding(pad, pad, pad, pad)
        }
        addView(context.dashboardLabel("Cài đặt", 22f, bold = true))
        val body = LinearLayout(context).apply { orientation = VERTICAL }
        body.addDashboardCard("Bộ dịch").apply {
            addDashboardItem(profile)
            addDashboardItem(translator)
            addDashboardItem(context.dashboardButton("Khóa API, model, ghi chú", icon = context.getDrawable(R.drawable.ic_outline_key)?.apply { setTint(ScreenTheme.primary) }) { open(onKeys) })
            addDashboardItem(context.dashboardButton("Quản lý model", icon = context.getDrawable(R.drawable.ic_outline_model)?.apply { setTint(ScreenTheme.primary) }) { open(onModels) })
        }
        body.addDashboardCard("Hiển thị").apply {
            addDashboardItem(context.dashboardLabel("Kiểu bản dịch", 13f))
            addDashboardItem(context.dashboardRow(readable, likeGame))
            addDashboardItem(context.dashboardLabel("Cỡ chữ bản dịch", 13f))
            addDashboardItem(context.dashboardRow(
                context.dashboardButton("Giảm", icon = context.getDrawable(R.drawable.ic_outline_minus)?.apply { setTint(ScreenTheme.primary) }) { onScale(false) },
                scale,
                context.dashboardButton("Tăng", icon = context.getDrawable(R.drawable.ic_outline_plus)?.apply { setTint(ScreenTheme.primary) }) { onScale(true) },
            ))
            addDashboardItem(context.dashboardLabel("Độ tối nền (kiểu Dễ đọc)", 13f))
            addDashboardItem(context.dashboardRow(
                context.dashboardButton("Giảm", icon = context.getDrawable(R.drawable.ic_outline_minus)?.apply { setTint(ScreenTheme.primary) }) { onDim(false) },
                dim,
                context.dashboardButton("Tăng", icon = context.getDrawable(R.drawable.ic_outline_plus)?.apply { setTint(ScreenTheme.primary) }) { onDim(true) },
            ))
            addDashboardItem(dimNote)
            addDashboardItem(context.dashboardLabel("Bản dịch dài", 13f))
            addDashboardItem(context.dashboardRow(grow, shrink))
        }
        body.addDashboardCard("Nhận diện chữ (OCR)").apply {
            // which OCR each mode uses is chosen per game on the home page (spec 2026-12-22, decision 4)
            addDashboardItem(context.dashboardLabel("Độ nhận diện chữ", 13f))
            addDashboardItem(ocrScale)
        }
        if (tools.isNotEmpty() || updateTiles.isNotEmpty()) {
            val card = body.addDashboardCard("Công cụ")
            tools.forEach { tile ->
                card.addDashboardItem(context.dashboardButton(tile.label, icon = context.getDrawable(tile.icon)?.apply { setTint(ScreenTheme.primary) }) { open(tile.action) })
            }
            renderUpdateTiles(card, updateTiles)
        }
        addView(ScrollView(context).apply {
            isFillViewport = true
            addView(body)
        }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        if (onClose != null) addDashboardItem(context.dashboardButton("Đóng", icon = context.getDrawable(R.drawable.ic_outline_close)?.apply { setTint(ScreenTheme.primary) }, action = onClose))
        render(values)
    }

    fun render(values: SettingsValues) {
        profile.text = values.game
        readable.markDashboardChoice(values.readable)
        likeGame.markDashboardChoice(!values.readable)
        grow.markDashboardChoice(values.growLong)
        shrink.markDashboardChoice(!values.growLong)
        scale.text = "${(values.textScale * 100).toInt()}%"
        dim.text = "${Math.round(values.dim * 100)}%"
        val live = dev.screentrans.core.Layout.shownDim(values.dim, dev.screentrans.core.Layout.CLICK_THROUGH_ALPHA)
        // Android lets touches reach the game only through an overlay at most 80 % opaque
        dimNote.text = "Live hiện tối đa ${Math.round(live * 100)}% để vẫn chạm được vào game."
        dimNote.visibility = if (live < values.dim) VISIBLE else GONE
        ocrScale.text = ocrScales[values.ocrScale] ?: ocrScales.getValue(1f)
    }

    private fun open(action: () -> Unit) {
        onClose?.invoke()
        action()
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(event: MotionEvent): Boolean {
        if (event.actionMasked == MotionEvent.ACTION_OUTSIDE && onClose != null) {
            onClose.invoke()
            return true
        }
        return super.onTouchEvent(event)
    }
}
