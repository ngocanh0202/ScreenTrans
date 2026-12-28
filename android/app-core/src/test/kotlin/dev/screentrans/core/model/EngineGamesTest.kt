package dev.screentrans.core.model

import dev.screentrans.core.llm.LlmSettings
import dev.screentrans.core.model.EngineGames.Change
import kotlin.test.Test
import kotlin.test.assertEquals

class EngineGamesTest {
    private val gemini = EngineGame("g", ResolvedTranslator("gemini", "opus-vi"), LlmSettings(model = "m1"))
    private val games = EngineGames()

    @Test
    fun `the engine is told once, and again after forget`() {
        assertEquals(Change.OTHER_GAME, games.update(gemini))
        assertEquals("g", games.gameId)
        assertEquals(null, games.update(gemini.copy()))
        games.forget()
        assertEquals("g", games.gameId)
        assertEquals(Change.SAME_AGAIN, games.update(gemini))
        assertEquals(null, games.update(gemini))
    }

    @Test
    fun `whatever changed the settings, the engine hears of it`() {
        games.update(gemini)
        val offline = EngineGame("g", ResolvedTranslator("local", "opus-vi"), LlmSettings())  // e.g. the profile is unreadable
        val changes = listOf(offline, gemini, gemini.copy(llm = LlmSettings(model = "m2")),
            gemini.copy(translator = ResolvedTranslator("kaggle", "opus-vi"), llm = LlmSettings(url = "https://a.invalid")),
            gemini.copy(translator = ResolvedTranslator("kaggle", "opus-vi"), llm = LlmSettings(url = "https://b.invalid")))
        for (now in changes) assertEquals(Change.OTHER_TRANSLATOR to null, games.update(now) to games.update(now), "$now")
        assertEquals(Change.OTHER_GAME, games.update(gemini.copy(id = "other")))
        games.forget()
        assertEquals(Change.OTHER_GAME, games.update(gemini))
    }
}
