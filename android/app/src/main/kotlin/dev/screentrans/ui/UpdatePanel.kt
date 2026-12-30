package dev.screentrans.ui

import android.annotation.SuppressLint
import android.content.Context
import dev.screentrans.R
import dev.screentrans.UpdateCenter
import dev.screentrans.core.update.BuildInfo
import dev.screentrans.core.update.UpdateFlow

/** "Cập nhật": this version, a newer one with its notes, its download, and Android's installer for it. */
@SuppressLint("ViewConstructor")
class UpdatePanel(
    context: Context,
    build: BuildInfo,
    onCheck: () -> Unit,
    onDownload: () -> Unit,
    onInstall: () -> Unit,
    onClose: (() -> Unit)?,
) : SettingsPage(context, "Cập nhật", onClose) {
    private val canCheck = UpdateCenter.checks(build)
    private val check = context.button("Kiểm tra cập nhật", R.drawable.ic_outline_refresh, onCheck)
    private val message = MessageLine(context)
    private val found = context.textLabel("", "section", bold = true)
    private val notes = note("")
    private val download = context.primaryButton("Tải cập nhật", R.drawable.ic_outline_download, onDownload)
    private val install = context.primaryButton("Cập nhật (mở trình cài đặt)", R.drawable.ic_outline_update, onInstall)
    private val error = MessageLine(context)

    init {
        add(context.textLabel("Phiên bản ${build.version}"), "s")
        if (!canCheck) add(note("Bản này không phải bản phát hành nên không tự kiểm tra cập nhật."), "xs")
        add(check)
        add(message, "s")
        add(found, "l")
        add(notes, "s")
        add(error, "s")
        add(download)
        add(install)
        add(note("Android sẽ hỏi xác nhận trước khi cài bản cập nhật."), "s")
    }

    fun render(flow: UpdateFlow, checking: UpdateCenter.Check) {
        val info = flow.info
        check.visibility = if (canCheck && flow.phase in listOf("idle", "available")) VISIBLE else GONE
        check.enable(checking != UpdateCenter.Check.RUNNING)
        message.say(when {
            checking == UpdateCenter.Check.RUNNING -> "Đang kiểm tra…"
            checking == UpdateCenter.Check.NOTHING && info == null ->
                "Không thấy bản mới hơn. Nếu máy đang mất mạng, hãy thử lại sau."
            else -> ""
        })
        val text = when {
            info == null -> ""
            flow.phase == "downloading" -> "Đang tải bản ${info.version}… ${flow.percent}%"
            flow.phase == "ready" -> "Đã tải xong bản ${info.version}."
            else -> "Có bản mới ${info.version}"
        }
        if (found.text.toString() != text) found.text = text
        notes.text = info?.notes?.trim().orEmpty()
        for ((view, shown) in listOf(found to (info != null), notes to !info?.notes.isNullOrBlank(),
            download to (info != null && flow.phase == "available"), install to flow.canInstall)) {
            view.visibility = if (shown) VISIBLE else GONE
        }
        error.say(flow.error?.let { "Lỗi: $it" }.orEmpty(), ScreenTheme.errorText)
    }
}
