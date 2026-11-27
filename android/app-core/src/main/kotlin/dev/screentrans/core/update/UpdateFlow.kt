package dev.screentrans.core.update

/** Pure UI state machine for the one-tap nightly update: idle → available → downloading → ready. */
class UpdateFlow {
    var phase = "idle"
        private set
    var info: UpdateInfo? = null
        private set
    var percent = 0
        private set
    var error: String? = null
        private set

    val canInstall: Boolean get() = phase == "ready" && info != null

    fun onFound(info: UpdateInfo) {
        this.info = info
        phase = "available"
        percent = 0
        error = null
    }

    fun onProgress(done: Long, total: Long) {
        phase = "downloading"
        percent = if (total > 0) (done * 100 / total).toInt() else 0
    }

    fun onDownloaded() {
        phase = "ready"
        percent = 100
    }

    /** A failed download: back to "available" so the user can try again (the tile used to vanish for a day). */
    fun onError(message: String) {
        phase = if (info != null) "available" else "idle"
        percent = 0
        error = message
    }
}
