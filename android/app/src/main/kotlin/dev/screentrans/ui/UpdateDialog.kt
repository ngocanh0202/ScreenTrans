package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView

/** Confirmation dialog shown when a new nightly build is available: version info + "Cập nhật ngay" / "Để sau". */
@SuppressLint("ViewConstructor")
class UpdateDialog(
    context: Context,
    private val sha: String,
    private val onConfirm: () -> Unit,
    private val onDefer: () -> Unit,
) : LinearLayout(context) {
    private val blue = Color.rgb(37, 99, 235)
    private val gray = Color.argb(245, 50, 50, 58)

    init {
        orientation = VERTICAL
        background = GradientDrawable().apply { setColor(Color.argb(245, 22, 22, 28)); cornerRadius = context.dp(16).toFloat() }
        val pad = context.dp(16)
        setPadding(pad, pad, pad, pad)

        // Title
        addView(TextView(context).apply {
            text = "⬆  Có bản cập nhật mới"
            textSize = 18f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(Color.WHITE)
            setPadding(0, 0, 0, context.dp(4))
        })

        // Version info
        addView(TextView(context).apply {
            text = "SHA: ${sha.take(12)}\n\n" +
                "Bản nightly mới nhất trên GitHub. Dữ liệu và cài đặt của bạn được giữ nguyên.\n" +
                "Android sẽ hỏi xác nhận trước khi cài đặt."
            textSize = 13f
            setTextColor(Color.rgb(200, 200, 210))
            setPadding(0, 0, 0, context.dp(16))
        })

        // Buttons row
        val btnRow = LinearLayout(context).apply {
            orientation = HORIZONTAL
            setPadding(0, 0, 0, 0)
        }
        val updateBtn = Button(context).apply {
            text = "Cập nhật ngay"
            isAllCaps = false
            textSize = 14f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            setBackgroundColor(blue)
            layoutParams = LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
                rightMargin = context.dp(8)
            }
            setOnClickListener { onConfirm() }
        }
        val deferBtn = Button(context).apply {
            text = "Để sau"
            isAllCaps = false
            textSize = 14f
            setTextColor(Color.rgb(160, 160, 170))
            setBackgroundColor(Color.TRANSPARENT)
            layoutParams = LinearLayout.LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f).apply {
                leftMargin = context.dp(8)
            }
            setOnClickListener { onDefer() }
        }
        btnRow.addView(updateBtn)
        btnRow.addView(deferBtn)
        addView(btnRow)
    }
}
