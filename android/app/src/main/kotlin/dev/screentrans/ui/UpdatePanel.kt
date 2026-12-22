package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import dev.screentrans.R
import dev.screentrans.core.update.UpdateFlow

/** Download the verified APK and open the system installer. */
@SuppressLint("ViewConstructor")
class UpdatePanel(
    context: Context,
    private val onDownload: () -> Unit,
    private val onInstall: () -> Unit,
    private val onClose: () -> Unit,
) : LinearLayout(context) {
    private val accent = ScreenTheme.primary
    private val list = LinearLayout(context).apply { orientation = VERTICAL }

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        addView(TextView(context).apply { text = "Cập nhật ScreenTrans"; textSize = 16f; setTextColor(ScreenTheme.text) })
        addView(TextView(context).apply {
            text = "Android sẽ hỏi xác nhận trước khi cài bản cập nhật."
            textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(6), 0, context.dp(6))
        })
        addView(list)
        addView(Button(context).apply {
            text = "Đóng"; isAllCaps = false; setTextColor(ScreenTheme.text); setBackgroundColor(Color.TRANSPARENT)
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_close), null, null, null)
            compoundDrawablePadding = context.dp(4)
            centerIconAndText()
            setOnClickListener { onClose() }
        })
    }

    fun render(flow: UpdateFlow) {
        list.removeAllViews()
        val info = flow.info ?: return
        list.addView(TextView(context).apply {
            text = when (flow.phase) {
                "downloading" -> "Đang tải bản ${info.version}… ${flow.percent}%"
                "ready" -> "Đã tải xong bản ${info.version}."
                else -> "Có bản mới ${info.version}"
            }
            textSize = 14f; setTextColor(ScreenTheme.text); setPadding(0, context.dp(4), 0, context.dp(4))
        })
        when (flow.phase) {
            "available" -> list.addView(action("Tải cập nhật", R.drawable.ic_outline_download) { onDownload() })
            "ready" -> list.addView(action("Cập nhật (mở trình cài đặt)", R.drawable.ic_outline_update) { onInstall() })
        }
        flow.error?.let {
            list.addView(TextView(context).apply {
                text = "Lỗi: $it"; textSize = 12f; setTextColor(ScreenTheme.error)
            })
        }
    }

    private fun action(label: String, icon: Int? = null, run: () -> Unit) = TextView(context).apply {
        text = label
        textSize = 13f
        setTextColor(ScreenTheme.onPrimary)
        setPadding(context.dp(12), context.dp(6), context.dp(12), context.dp(6))
        centerIconAndText()
        if (icon != null) {
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(icon)?.apply { setTint(ScreenTheme.onPrimary) }, null, null, null)
            compoundDrawablePadding = context.dp(4)
        }
        background = GradientDrawable().apply { setColor(accent); cornerRadius = context.dp(7).toFloat() }
        layoutParams = LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { setMargins(0, context.dp(6), 0, context.dp(4)) }
        setOnClickListener { run() }
    }
}
