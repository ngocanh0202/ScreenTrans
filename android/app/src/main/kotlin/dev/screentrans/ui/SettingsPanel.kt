package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView

/** What the settings panel shows and changes. */
data class SettingsValues(val readable: Boolean, val textScale: Float, val growLong: Boolean, val game: String, val ocrEngine: String = "paddle")

/**
 * "⚙ Cài đặt": translation style [Dễ đọc | Giống game], text size [− 100% +], long translations
 * [Kéo dài khung | Thu nhỏ chữ], then a grid of tools (ignore regions, game, capture check, log).
 * Changes are applied at once through the callbacks; the controller calls [render] with the new values.
 */
@SuppressLint("ViewConstructor")
class SettingsPanel(
    context: Context,
    private var values: SettingsValues,
    private val onReadable: (Boolean) -> Unit,
    private val onScale: (up: Boolean) -> Unit,
    private val onGrowLong: (Boolean) -> Unit,
    private val onOcrEngine: (engine: String) -> Unit,  // "mlkit" or "paddle"
    tools: List<PanelTile>,
    private val onClose: (() -> Unit)?,  // null: part of a screen (the app's start screen), no "Đóng"
) : LinearLayout(context) {
    private val blue = Color.rgb(37, 99, 235)
    private val idle = Color.argb(45, 255, 255, 255)
    private val readable = segment("👁 Dễ đọc") { onReadable(true) }
    private val likeGame = segment("🎮 Giống game") { onReadable(false) }
    private val grow = segment("↕ Kéo dài khung") { onGrowLong(true) }
    private val shrink = segment("🔍 Thu nhỏ chữ") { onGrowLong(false) }
    private val paddleSegment = option("🅿  PaddleOCR (PP-OCRv5)", "Đọc chữ nhỏ / chữ nghiêng tốt hơn, chậm hơn") { onOcrEngine("paddle") }
    private val mlkitSegment = option("🔤  ML Kit", "Nhanh, nhẹ — hợp với Live trên máy yếu") { onOcrEngine("mlkit") }
    private val scaleLabel = TextView(context).apply {
        gravity = Gravity.CENTER; textSize = 15f; setTextColor(Color.WHITE)
    }

    init {
        orientation = VERTICAL
        if (onClose != null) {  // floating panel: a dark card; on the start screen only the layout (the screen's own background)
            background = GradientDrawable().apply { setColor(Color.argb(245, 22, 22, 28)); cornerRadius = context.dp(16).toFloat() }
            val pad = context.dp(12)
            setPadding(pad, pad, pad, pad)
            minimumWidth = context.dp(280)
        }
        addView(title("⚙  Cài đặt"))
        // the sections scroll between the title and "Đóng": in landscape (games) the panel is taller than the screen
        val body = LinearLayout(context).apply { orientation = VERTICAL }
        body.addView(caption("Kiểu bản dịch"))
        body.addView(pair(readable, likeGame))
        body.addView(caption("Cỡ chữ bản dịch"))
        body.addView(LinearLayout(context).apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            addView(square("−") { onScale(false) })
            addView(scaleLabel, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
            addView(square("+") { onScale(true) })
        })
        body.addView(caption("Khi bản dịch dài"))
        body.addView(pair(grow, shrink))
        body.addView(caption("Bộ OCR"))
        // paddle (PP-OCRv5, better on small / tilted text) or mlkit (fast); one option per row with its hint
        body.addView(verticalPair(paddleSegment, mlkitSegment))
        body.addView(caption("Công cụ"))
        val landscape = resources.configuration.orientation == android.content.res.Configuration.ORIENTATION_LANDSCAPE
        val columns = if (landscape) 4 else 2  // a lower panel in landscape
        tools.chunked(columns).forEach { chunk ->
            body.addView(LinearLayout(context).apply {
                orientation = HORIZONTAL
                chunk.forEach { t -> addView(tool(t), LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply { setMargins(context.dp(3), context.dp(3), context.dp(3), context.dp(3)) }) }
                repeat(columns - chunk.size) { addView(View(context), LayoutParams(0, 0, 1f)) }
            })
        }
        addView(android.widget.ScrollView(context).apply {
            isVerticalScrollBarEnabled = true
            addView(body)
        }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        if (onClose != null) addView(TextView(context).apply {
            text = "✖  Đóng"
            gravity = Gravity.CENTER
            textSize = 14f
            setTextColor(Color.rgb(180, 180, 190))
            setPadding(0, context.dp(10), 0, context.dp(2))
            setOnClickListener { onClose?.invoke() }
        }, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        render(values)
    }

    fun render(v: SettingsValues) {
        values = v
        select(readable, v.readable)
        select(likeGame, !v.readable)
        select(grow, v.growLong)
        select(shrink, !v.growLong)
        scaleLabel.text = "${(v.textScale * 100).toInt()}%"
        select(mlkitSegment, v.ocrEngine != "paddle")
        select(paddleSegment, v.ocrEngine == "paddle")
    }

    private fun title(t: String) = TextView(context).apply {
        text = t; textSize = 16f; setTextColor(Color.WHITE); typeface = Typeface.DEFAULT_BOLD
        setPadding(context.dp(4), 0, 0, context.dp(4))
    }

    private fun caption(t: String) = TextView(context).apply {
        text = t; textSize = 12f; setTextColor(Color.rgb(160, 160, 170))
        setPadding(context.dp(4), context.dp(10), 0, context.dp(4))
    }

    private fun pair(a: View, b: View) = LinearLayout(context).apply {
        orientation = HORIZONTAL
        background = GradientDrawable().apply { setColor(idle); cornerRadius = context.dp(9).toFloat() }
        setPadding(context.dp(3), context.dp(3), context.dp(3), context.dp(3))
        addView(a, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
        addView(b, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
    }

    private fun verticalPair(a: View, b: View) = LinearLayout(context).apply {
        orientation = VERTICAL
        background = GradientDrawable().apply { setColor(idle); cornerRadius = context.dp(9).toFloat() }
        setPadding(context.dp(3), context.dp(3), context.dp(3), context.dp(3))
        addView(a, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
        addView(b, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { topMargin = context.dp(3) })
    }

    /** A full-width choice: a bold title and a smaller grey hint under it. */
    private fun option(title: String, hint: String, action: () -> Unit) = segment("") { action() }.apply {
        gravity = Gravity.CENTER_VERTICAL or Gravity.START
        setPadding(context.dp(12), context.dp(8), context.dp(12), context.dp(8))
        text = android.text.SpannableStringBuilder(title).apply {
            append("\n")
            val start = length
            append(hint)
            setSpan(android.text.style.RelativeSizeSpan(0.8f), start, length, android.text.Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
    }

    private fun segment(label: String, action: () -> Unit) = TextView(context).apply {
        text = label
        gravity = Gravity.CENTER
        textSize = 14f
        maxLines = 3
        setPadding(context.dp(8), context.dp(9), context.dp(8), context.dp(9))
        background = GradientDrawable().apply { cornerRadius = context.dp(7).toFloat() }
        setOnClickListener { action() }
    }

    private fun select(v: TextView, on: Boolean) {
        (v.background as GradientDrawable).setColor(if (on) blue else Color.TRANSPARENT)
        v.setTextColor(if (on) Color.WHITE else Color.rgb(190, 190, 200))
        v.typeface = if (on) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
    }

    private fun square(label: String, action: () -> Unit) = TextView(context).apply {
        text = label
        gravity = Gravity.CENTER
        textSize = 20f
        setTextColor(Color.WHITE)
        background = GradientDrawable().apply { setColor(idle); cornerRadius = context.dp(9).toFloat() }
        layoutParams = LayoutParams(context.dp(48), context.dp(44))
        setOnClickListener { action() }
    }

    private fun tool(t: PanelTile) = LinearLayout(context).apply {
        orientation = VERTICAL
        gravity = Gravity.CENTER
        minimumHeight = context.dp(64)
        setPadding(context.dp(4), context.dp(6), context.dp(4), context.dp(6))
        background = GradientDrawable().apply { setColor(idle); cornerRadius = context.dp(12).toFloat() }
        addView(TextView(context).apply { text = t.icon; gravity = Gravity.CENTER; textSize = 18f; setTextColor(Color.WHITE) })
        addView(TextView(context).apply { text = t.label; gravity = Gravity.CENTER; textSize = 11f; setTextColor(Color.WHITE); maxLines = 2 })
        setOnClickListener { onClose?.invoke(); t.action() }
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (e.actionMasked == MotionEvent.ACTION_OUTSIDE) {
            onClose?.invoke()
            return true
        }
        return super.onTouchEvent(e)
    }
}
