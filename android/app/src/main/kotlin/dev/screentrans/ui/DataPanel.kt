package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import dev.screentrans.R

/**
 * "📊 Dữ liệu" (Phase 6): the on-device training-data switch (default off) and the two JSONL files
 * (translations / corrections), shared by hand so the user can fine-tune on PC / Kaggle.
 * [render] gets the switch state and each file's size in bytes (-1: not recorded yet).
 */
@SuppressLint("ViewConstructor")
class DataPanel(
    context: Context,
    private val onToggle: () -> Unit,
    private val onShare: (String) -> Unit,
    private val onBackup: () -> Unit,
    private val onRestore: () -> Unit,
    private val onClose: () -> Unit,
) : LinearLayout(context) {
    private val accent = ScreenTheme.primary
    private val list = LinearLayout(context).apply { orientation = VERTICAL }

    init {
        orientation = VERTICAL
        background = ScreenTheme.panel(context)
        val pad = context.dp(12)
        setPadding(pad, pad, pad, pad)
        addView(TextView(context).apply { text = "Dữ liệu cải tiến model"; textSize = 16f; setTextColor(ScreenTheme.text) })
        addView(TextView(context).apply {
            text = "Ghi cặp câu gốc – bản dịch và các lỗi bạn sửa để fine-tune model sau. " +
                "File nằm trong bộ nhớ riêng của app, không gửi đi đâu; bạn tự chia sẻ khi muốn."
            textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(6), 0, context.dp(6))
        })
        addView(ScrollView(context).apply { addView(list) }, LayoutParams(LayoutParams.MATCH_PARENT, 0, 1f))
        addView(Button(context).apply {
            text = "Đóng"; isAllCaps = false; setTextColor(ScreenTheme.text); setBackgroundColor(Color.TRANSPARENT)
            setCompoundDrawablesWithIntrinsicBounds(context.getDrawable(R.drawable.ic_outline_close), null, null, null)
            compoundDrawablePadding = context.dp(4)
            centerIconAndText()
            setOnClickListener { onClose() }
        })
    }

    fun render(enabled: Boolean, files: List<Pair<String, Long>>, message: String? = null) {
        list.removeAllViews()
        list.addView(action(if (enabled) "Tắt ghi dữ liệu (đang ghi)" else "Bật ghi dữ liệu (mặc định tắt)", true,
            if (enabled) R.drawable.ic_outline_stop else R.drawable.ic_outline_data) { onToggle() })
        list.addView(action("Sao lưu dữ liệu…", true, R.drawable.ic_outline_backup) { onBackup() })
        list.addView(action("Khôi phục từ bản sao lưu…", true, R.drawable.ic_outline_restore) { onRestore() })
        if (message != null) list.addView(TextView(context).apply {
            text = message; textSize = 12f; setTextColor(ScreenTheme.muted); setPadding(0, context.dp(4), 0, context.dp(4))
        })
        for ((name, size) in files) {
            list.addView(LinearLayout(context).apply {
                orientation = VERTICAL
                background = GradientDrawable().apply { setColor(ScreenTheme.elevated); cornerRadius = context.dp(9).toFloat() }
                setPadding(context.dp(10), context.dp(8), context.dp(10), context.dp(8))
                addView(TextView(context).apply {
                    text = name; textSize = 14f; setTextColor(ScreenTheme.text)
                })
                addView(TextView(context).apply {
                    text = if (size < 0) "Chưa có dữ liệu" else "${"%,d".format(size)} bytes"
                    textSize = 12f; setTextColor(ScreenTheme.muted)
                })
                if (size >= 0) addView(action("Chia sẻ $name", true, R.drawable.ic_outline_share) { onShare(name) })
            }, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { setMargins(0, context.dp(4), 0, context.dp(4)) })
        }
    }

    private fun action(label: String, enabled: Boolean, icon: Int? = null, run: () -> Unit) = TextView(context).apply {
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
        isEnabled = enabled
        alpha = if (enabled) 1f else 0.4f
        layoutParams = LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { setMargins(0, context.dp(6), 0, context.dp(4)) }
        setOnClickListener { if (isEnabled) run() }
    }
}
