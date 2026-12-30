package dev.screentrans.core.update

/** Pure UI state machine for a release update: idle → available → downloading → ready. */
class UpdateFlow {
    var phase = "idle"
        private set
    var info: UpdateInfo? = null
        private set
    var percent = 0
        private set
    var error: String? = null
        private set

    /** The update to ask the user about now; null: none, or it was asked about, or put off ([deferred]). */
    fun toAsk(deferred: String?): UpdateInfo? = info?.takeIf { phase == "available" && it.version != deferred && it.version != askedVersion }

    /** The user saw the question (or the page that says the same); [answered] false: the screen was turned under it. */
    fun asked(answered: Boolean = true) {
        askedVersion = info?.version?.takeIf { answered }
    }

    private var askedVersion: String? = null

    val canInstall: Boolean get() = phase == "ready" && info != null

    /** A check found [info]. What is on its way, or here already in the same version, stays. */
    fun onFound(info: UpdateInfo) {
        if (phase == "downloading" || (phase == "ready" && this.info?.version == info.version)) return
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
