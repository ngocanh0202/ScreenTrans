package dev.screentrans.core

import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * One download at a time, in a [scope] that lives as long as the process: it goes on, and its result is not lost, when the
 * screen that started it is turned or closed, and every screen shows the same one.
 */
class OneDownload(private val scope: CoroutineScope, private val io: CoroutineDispatcher) {
    /**
     * [of]: what is, or was last, downloaded; [message]: how far it is or how it ended, "": nothing to tell; [failed]: those
     * whose last download failed; [shown]: a page has told the result.
     */
    data class State(val of: String = "", val running: Boolean = false, val percent: Int = 0, val message: String = "",
                     val failed: Set<String> = emptySet(), val shown: Boolean = false)

    private val _state = MutableStateFlow(State())
    val state: StateFlow<State> = _state

    /**
     * [work] downloads (and saves) on [io], tells how far it is and returns what to tell the user; [failed] makes that of an
     * error's message. False: another one still runs.
     */
    fun start(of: String, doing: String, failed: (String) -> String, work: (progress: (done: Long, total: Long) -> Unit) -> String): Boolean {
        val before = _state.value
        if (before.running || !_state.compareAndSet(before, State(of, true, 0, "$doing…", before.failed - of))) return false
        scope.launch {
            val result = withContext(io) {
                runCatching {
                    work { done, total ->
                        val percent = if (total > 0) (done * 100 / total).toInt() else 0
                        _state.update { it.copy(percent = percent, message = if (percent == 0) "$doing…" else "$doing: $percent%") }
                    }
                }
            }
            _state.update {
                it.copy(running = false, message = result.getOrElse { e -> failed(e.message ?: e.javaClass.simpleName) },
                    failed = if (result.isSuccess) it.failed else it.failed + of)
            }
        }
        return true
    }

    /** A page shows the result: one that is opened later need not. */
    fun shown() = _state.update { if (it.running) it else it.copy(shown = true) }

    /** The result is of no interest any more. */
    fun forget() = _state.update { if (it.running) it else it.copy(message = "") }
}
