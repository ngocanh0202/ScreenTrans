package dev.screentrans.core

/** The loading-stage texts shown on Live/translate press. Same strings as the Windows `app.loading`. */
object LoadingText {
    const val MODEL = "Đang nạp model dịch…"
    const val OCR = "Đang khởi động OCR…"
    const val READY = "Sẵn sàng"

    fun download(done: Long, total: Long): String =
        "Đang tải model dịch… ${Math.round(done / 1e6)}/${Math.round(total / 1e6)} MB"
}
