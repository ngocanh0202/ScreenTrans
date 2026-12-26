package dev.screentrans.core

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Runs [work] with the newest value offered, one at a time and at most once per [intervalMs]; a value replaced while it
 * waits is dropped, the last one never is. Use it on [scope]'s single thread; [work] must not throw.
 */
class LatestOnly<T : Any>(
    private val scope: CoroutineScope,
    private val intervalMs: Long,
    private val clock: () -> Long,
    private val work: suspend (T) -> Unit,
) {
    private var waiting: T? = null
    private var nextAt = Long.MIN_VALUE
    private var job: Job? = null

    fun offer(value: T) {
        waiting = value
        if (job?.isActive == true) return
        job = scope.launch {
            while (waiting != null) {
                val now = clock()
                if (nextAt > now) delay(nextAt - now)
                runNewest()
            }
        }
    }

    private suspend fun runNewest() {
        val value = waiting ?: return
        waiting = null
        nextAt = clock() + intervalMs
        work(value)
    }
}
