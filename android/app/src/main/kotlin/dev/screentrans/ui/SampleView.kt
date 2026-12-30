package dev.screentrans.ui

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Point
import android.graphics.RectF
import android.graphics.Shader
import android.view.View
import dev.screentrans.core.Layout
import dev.screentrans.core.live.BlockStyle
import dev.screentrans.live.LiveAreaLayer
import dev.screentrans.live.sampleStyle
import screentrans.text.Kind

private const val W = 520
private const val H = 300
private const val LINE = 30f

/** (source, translation, left, top): invented, like the scene. The second one is a little longer than its English:
 * with large text it needs a second row, or gets smaller. */
private val LINES = listOf(
    SampleLine("The last boat leaves at dawn.", "Chuyến đò cuối rời bến lúc rạng đông.", 40f, 152f),
    SampleLine("Bring a lantern, and tell nobody.", "Nhớ mang đèn, đừng kể với ai.", 40f, 190f),
)

private class SampleLine(val source: String, val translation: String, val left: Float, val top: Float)

/** An invented scene with its translations drawn by what draws them in the game (Live), at the settings of now. */
class SampleView(context: Context) : View(context) {
    private var shown: List<Any> = emptyList()
    private var layer: LiveAreaLayer? = null
    private val smooth = Paint(Paint.FILTER_BITMAP_FLAG)
    private val boxes = LINES.map { floatArrayOf(it.left, it.top, it.left + letters.measureText(it.source), it.top + LINE) }
    private val scene: Bitmap by lazy { draw() }

    init {
        contentDescription = "Xem thử cách hiện bản dịch"
        clipToOutline = true
        background = ScreenTheme.box(context, ScreenTheme.surface)
    }

    fun show(v: SettingsValues) {
        val now = listOf(v.readable, v.textScale, v.growLong, v.dim)
        if (now == shown) return
        shown = now
        layer = LiveAreaLayer(context, Point(W, H), density = 1f).apply {
            scale = v.textScale
            growLong = v.growLong
            dim = v.dim
            LINES.forEachIndexed { i, line ->
                val box = boxes[i]
                set("$i", line.translation, box, Kind.TEXT, fontPx = LINE * BlockStyle.FONT_PER_LINE,
                    style = if (v.readable) null else scene.sampleStyle(box, LINE, 0f), lineHeight = LINE)
            }
        }
        invalidate()
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val w = MeasureSpec.getSize(widthMeasureSpec)
        setMeasuredDimension(w, w * H / W)
    }

    override fun onDraw(canvas: Canvas) {
        canvas.scale(width / W.toFloat(), width / W.toFloat())
        canvas.drawBitmap(scene, 0f, 0f, smooth)
        // over the game the window itself lets this much through
        canvas.saveLayerAlpha(0f, 0f, W.toFloat(), H.toFloat(), (Layout.CLICK_THROUGH_ALPHA * 255).toInt())
        layer?.draw(canvas)
        canvas.restore()
    }

    private fun draw(): Bitmap = Bitmap.createBitmap(W, H, Bitmap.Config.ARGB_8888).also { bitmap ->
        val canvas = Canvas(bitmap)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        paint.shader = LinearGradient(0f, 0f, 0f, H.toFloat(), intArrayOf(0xFF22304A.toInt(), 0xFF6F7F9C.toInt(), 0xFFC9A27C.toInt()),
            floatArrayOf(0f, 0.55f, 0.75f), Shader.TileMode.CLAMP)
        canvas.drawRect(0f, 0f, W.toFloat(), H.toFloat(), paint)
        paint.shader = null
        fun fill(color: Long) = paint.apply { this.color = color.toInt() }
        canvas.drawCircle(430f, 38f, 20f, fill(0xFFF3E3B8))
        fun hills(color: Long, vararg heights: Int) = canvas.drawPath(Path().apply {
            moveTo(0f, H.toFloat())
            heights.forEachIndexed { i, y -> lineTo(i * W / (heights.size - 1f), y.toFloat()) }
            lineTo(W.toFloat(), H.toFloat())
            close()
        }, fill(color))
        hills(0xFF3E4C66, 118, 58, 110, 44, 100, 66)
        hills(0xFF28344A, 134, 96, 130, 92, 124)
        canvas.drawRoundRect(RectF(20f, 138f, W - 20f, 288f), 10f, 10f, fill(0xFFEAD9B5))  // the game's own box of dialogue
        for (line in LINES) canvas.drawText(line.source, line.left, line.top + LINE * 0.76f, letters)
    }

    private companion object {
        val letters = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = LINE * BlockStyle.FONT_PER_LINE; color = 0xFF4A3216.toInt() }
    }
}
