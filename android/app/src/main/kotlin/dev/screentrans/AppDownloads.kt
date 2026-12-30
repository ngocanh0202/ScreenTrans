package dev.screentrans

import dev.screentrans.core.OneDownload
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

/** The downloads of the process, the same for the app's own pages and those over the game (as UpdateCenter for the app itself). */
object AppDownloads {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)

    /** Of a model; OneDownload.State.of is its id. */
    val models = OneDownload(scope, Dispatchers.IO)

    /** Of subtitles, or a file of them that is read; OneDownload.State.of is the game. */
    val subtitles = OneDownload(scope, Dispatchers.IO)
}
