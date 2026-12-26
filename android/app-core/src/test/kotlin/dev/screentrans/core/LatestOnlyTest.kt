package dev.screentrans.core

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancel
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Test
import kotlin.test.assertEquals

@OptIn(ExperimentalCoroutinesApi::class)
class LatestOnlyTest {
    @Test
    fun `the newest value runs at most once per interval and the last one is never lost`() = runTest {
        val ran = mutableListOf<Pair<Long, Int>>()
        val latest = LatestOnly<Int>(this, 2000, { currentTime }) { ran += currentTime to it }
        latest.offer(1)
        runCurrent()
        assertEquals(listOf(0L to 1), ran)  // the first one does not wait
        for (n in 2..11) {
            advanceTimeBy(100)
            latest.offer(n)
        }
        advanceUntilIdle()
        assertEquals(listOf(0L to 1, 2000L to 11), ran)
        advanceTimeBy(5000)
        latest.offer(12)  // idle for long: at once
        runCurrent()
        assertEquals(12, ran.last().second)
        assertEquals(currentTime, ran.last().first)
        advanceUntilIdle()
    }

    @Test
    fun `a value offered while the work runs is next, never beside it`() = runTest {
        val gate = CompletableDeferred<Unit>()
        val log = mutableListOf<String>()
        val latest = LatestOnly<Int>(this, 2000, { currentTime }) { log += "start $it"; if (it == 1) gate.await(); log += "end $it" }
        latest.offer(1)
        runCurrent()
        latest.offer(2)
        advanceTimeBy(10_000)
        assertEquals(listOf("start 1"), log)
        gate.complete(Unit)
        advanceUntilIdle()
        assertEquals(listOf("start 1", "end 1", "start 2", "end 2"), log)
    }

    @Test
    fun `nothing runs after the scope is cancelled`() = runTest {
        val scope = CoroutineScope(StandardTestDispatcher(testScheduler) + Job())
        val ran = mutableListOf<Int>()
        val latest = LatestOnly<Int>(scope, 2000, { currentTime }) { ran += it }
        latest.offer(1)
        runCurrent()
        latest.offer(2)
        scope.cancel()
        latest.offer(3)
        advanceUntilIdle()
        assertEquals(listOf(1), ran)
    }
}
