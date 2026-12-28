package dev.screentrans.core.model

import dev.screentrans.core.llm.LlmSettings

/** A game and where its text goes, as the settings say now. */
data class EngineGame(val id: String, val translator: ResolvedTranslator, val llm: LlmSettings)

/** What the engine was told last. Asked before every job, so that screen and engine never disagree for long. One thread. */
class EngineGames {
    enum class Change { OTHER_GAME, OTHER_TRANSLATOR, SAME_AGAIN }

    private var told: EngineGame? = null  // null: the engine must be told again, whatever it is
    private var last: EngineGame? = null

    /** The game the engine was told last. */
    val gameId: String? get() = last?.id

    /** Something else the engine keeps (corrections, terms, a key) changed, or its translator was taken back. */
    fun forget() {
        told = null
    }

    /** null: the engine has [now] already; else it must be told now, and this is what is new about it. */
    fun update(now: EngineGame): Change? {
        if (now == told) return null
        val before = last
        told = now
        last = now
        return when {
            before?.id != now.id -> Change.OTHER_GAME
            before != now -> Change.OTHER_TRANSLATOR
            else -> Change.SAME_AGAIN
        }
    }
}
