package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.view.MotionEvent
import android.widget.LinearLayout
import android.widget.ScrollView

data class SettingsValues(
    val readable: Boolean,
    val textScale: Float,
    val growLong: Boolean,
    val game: String,
    val ocrEngine: String = "paddle",
    val translation: String = "",
    val screenScope: Boolean = false,
)

@SuppressLint("ViewConstructor")
class SettingsPanel(
    context: Context,
    values: SettingsValues,
    onReadable: (Boolean) -> Unit,
    onScale: (up: Boolean) -> Unit,
    onGrowLong: (Boolean) -> Unit,
    onOcrEngine: (engine: String) -> Unit,
    onTranslation: () -> Unit,
    onModels: () -> Unit,
    tools: List<PanelTile>,
    private val onClose: (() -> Unit)?,
) : LinearLayout(context) {
    private val readable = context.dashboardButton("Dễ đọc") { onReadable(true) }
    private val likeGame = context.dashboardButton("Giống game") { onReadable(false) }
    private val grow = context.dashboardButton("Luôn trong màn hình") { onGrowLong(true) }
    private val shrink = context.dashboardButton("Thu nhỏ để vừa") { onGrowLong(false) }
    private val paddle = context.dashboardButton(OCR_OPTIONS.getValue("paddle")) { onOcrEngine("paddle") }
    private val mlkit = context.dashboardButton(OCR_OPTIONS.getValue("mlkit")) { onOcrEngine("mlkit") }
    private val scale = context.dashboardLabel("", 15f, bold = true).apply { gravity = android.view.Gravity.CENTER }
    private val translation = context.dashboardButton("") { open(onTranslation) }
    private val profile = context.dashboardLabel("", 13f, ScreenTheme.muted)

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
            addDashboardItem(translation)
            addDashboardItem(context.dashboardButton("Quản lý model ngoại tuyến") { open(onModels) })
        }
        body.addDashboardCard("Hiển thị").apply {
            addDashboardItem(context.dashboardLabel("Kiểu bản dịch", 13f))
            addDashboardItem(context.dashboardRow(readable, likeGame))
            addDashboardItem(context.dashboardLabel("Cỡ chữ bản dịch", 13f))
            addDashboardItem(context.dashboardRow(
                context.dashboardButton("Giảm") { onScale(false) },
                scale,
                context.dashboardButton("Tăng") { onScale(true) },
            ))
            addDashboardItem(context.dashboardLabel("Bản dịch dài", 13f))
            addDashboardItem(context.dashboardRow(grow, shrink))
        }
        body.addDashboardCard("Nhận diện chữ (OCR)").apply {
            addDashboardItem(paddle)
            addDashboardItem(mlkit)
        }
        if (tools.isNotEmpty()) {
            val card = body.addDashboardCard("Công cụ")
            tools.forEach { tile ->
                card.addDashboardItem(context.dashboardButton(tile.label) { open(tile.action) })
            }
        }
        addView(ScrollView(context).apply {
            isFillViewport = true
            addView(body)
        }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        if (onClose != null) addDashboardItem(context.dashboardButton("Đóng", action = onClose))
        render(values)
    }

    fun render(values: SettingsValues) {
        profile.text = values.game
        translation.text = values.translation
        readable.markDashboardChoice(values.readable)
        likeGame.markDashboardChoice(!values.readable)
        grow.markDashboardChoice(values.growLong)
        shrink.markDashboardChoice(!values.growLong)
        scale.text = "${(values.textScale * 100).toInt()}%"
        paddle.markDashboardChoice(values.ocrEngine == "paddle")
        mlkit.markDashboardChoice(values.ocrEngine != "paddle")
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
