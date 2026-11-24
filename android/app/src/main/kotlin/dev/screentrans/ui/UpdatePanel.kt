package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import dev.screentrans.core.update.UpdateFlow

/** "⬆ Cập nhật" (nightly): download the verified APK, then open the system installer with one tap. */
@SuppressLint("ViewConstructor")
class UpdatePanel(
    context: Context,
    private val onDownload: () -> Unit,
    private val onInstall: () -> Unit,
    private val onClose: () -> Unit,
) : LinearLayout(context) {
    private val blue = Color.rgb(37, 99, 235)
    private val list = LinearLayout(context).apply { orientation = VERTICAL }

    init {
        orientation = VERTICAL
        background = GradientDrawable().apply { setColor(Color.argb(245, 22, 22, 28)); cornerRadius = context.dp(16).toFloat() }
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        addView(TextView(context).apply { text = "⬆  Cập nhật ScreenTrans"; textSize = 16f; setTextColor(Color.WHITE) })
        addView(TextView(context).apply {
            text = "Bản nightly mới nhất trên GitHub. Dữ liệu và cài đặt của bạn được giữ nguyên. " +
                "Android sẽ hỏi xác nhận trước khi cài."
            textSize = 12f; setTextColor(Color.rgb(160, 160, 170)); setPadding(0, context.dp(6), 0, context.dp(6))
        })
        addView(list)
        addView(Button(context).apply {
            text = "Đóng"; isAllCaps = false; setTextColor(Color.WHITE); setBackgroundColor(Color.TRANSPARENT)
            setOnClickListener { onClose() }
        })
    }

    fun render(flow: UpdateFlow) {
        list.removeAllViews()
        val info = flow.info ?: return
        list.addView(TextView(context).apply {
            text = when (flow.phase) {
                "downloading" -> "Đang tải bản ${info.sha.take(7)}… ${flow.percent}%"
                "ready" -> "Đã tải xong bản ${info.sha.take(7)}."
                else -> "Có bản mới: ${info.sha.take(7)}"
            }
            textSize = 14f; setTextColor(Color.WHITE); setPadding(0, context.dp(4), 0, context.dp(4))
        })
        when (flow.phase) {
            "available" -> list.addView(action("Tải cập nhật") { onDownload() })
            "ready" -> list.addView(action("Cập nhật (mở trình cài đặt)") { onInstall() })
        }
        flow.error?.let {
            list.addView(TextView(context).apply {
                text = "Lỗi: $it"; textSize = 12f; setTextColor(Color.rgb(240, 120, 120))
            })
        }
    }

    private fun action(label: String, run: () -> Unit) = TextView(context).apply {
        text = label
        textSize = 13f
        setTextColor(Color.WHITE)
        setPadding(context.dp(12), context.dp(6), context.dp(12), context.dp(6))
        background = GradientDrawable().apply { setColor(blue); cornerRadius = context.dp(7).toFloat() }
        layoutParams = LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { setMargins(0, context.dp(6), 0, context.dp(4)) }
        setOnClickListener { run() }
    }
}
