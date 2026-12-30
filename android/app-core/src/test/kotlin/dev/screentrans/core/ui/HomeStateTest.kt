package dev.screentrans.core.ui

import dev.screentrans.core.EngineState
import dev.screentrans.core.LoadingText
import dev.screentrans.core.Step
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.profile.Profile
import dev.screentrans.core.ui.StepState.DONE
import dev.screentrans.core.ui.StepState.LATER
import dev.screentrans.core.ui.StepState.NEXT
import dev.screentrans.core.ui.StepState.SKIPPED
import kotlin.test.Test
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertTrue

class HomeStateTest {
    private val sentence = HistoryEntry(1.0, "g", "The gate is shut.", "Cổng đã đóng.")
    private val ready = HomeState(step = Step.RUNNING, running = true, engine = EngineState.Ready, game = "Lantern Road",
        gameId = "g", recentFor = "g")

    private fun states(steps: List<SetupStep>) = steps.map { it.title to it.state }

    // ---- the steps before the first picture --------------------------------------------------------------------
    @Test
    fun `without the overlay permission it is the first of three steps`() {
        assertEquals(listOf("Hiện trên ứng dụng khác" to NEXT, "Thông báo" to LATER, "Chọn nguồn chụp" to LATER),
            states(homeSteps(Step.OVERLAY)))
        assertEquals(listOf(NEXT, DONE, LATER), homeSteps(Step.OVERLAY, notificationsOk = true).map { it.state })
    }

    @Test
    fun `then the notifications`() {
        assertEquals(listOf(DONE, NEXT, LATER), homeSteps(Step.NOTIFICATIONS).map { it.state })
    }

    @Test
    fun `with both permissions the first two steps are one line`() {
        assertEquals(listOf("Quyền hiển thị và thông báo" to DONE, "Chọn nguồn chụp" to NEXT), states(homeSteps(Step.CAPTURE)))
    }

    @Test
    fun `refused notifications do not hold up the next step, and nobody says they are allowed`() {
        val steps = homeSteps(Step.CAPTURE, notificationsOk = false)
        assertEquals(listOf(DONE, SKIPPED, NEXT), steps.map { it.state })
        assertEquals("Chưa cho phép. Vẫn dịch được.", steps[1].note)
    }

    @Test
    fun `nothing is left to do while a source is captured`() {
        assertEquals(emptyList(), homeSteps(Step.RUNNING))
    }

    @Test
    fun `the overlay permission taken back during a capture`() {
        val state = HomeState(step = Step.OVERLAY, running = true, notificationsOk = true)
        assertEquals(listOf(NEXT, DONE, DONE), state.steps.map { it.state })
        assertEquals(HomeStatus("Cần quyền hiện trên ứng dụng khác", Tone.PROBLEM), state.status)
        assertFalse(state.canTranslate)
        assertEquals("Cho phép hiện trên ứng dụng khác", state.nextStep)
    }

    @Test
    fun `one button does the next step`() {
        assertEquals(listOf("Cho phép hiện trên ứng dụng khác", "Cho phép thông báo", "Chọn nguồn chụp…", null),
            Step.entries.map { HomeState(step = it).nextStep })
    }

    // ---- the status line ---------------------------------------------------------------------------------------
    @Test
    fun `what the app is doing`() {
        assertEquals(HomeStatus("Chưa chọn nguồn chụp"), HomeState(step = Step.CAPTURE).status)
        assertEquals(HomeStatus("Sẵn sàng"), ready.status)
        assertEquals(HomeStatus("Live đang chạy", Tone.LIVE), ready.copy(live = true).status)
    }

    @Test
    fun `loading comes before Live and moves the bar`() {
        val loading = ready.copy(live = true, engine = EngineState.Loading(LoadingText.OCR))
        assertEquals(HomeStatus(LoadingText.OCR, busy = true), loading.status)
    }

    @Test
    fun `a failed start says why, on one short line, and can be tried again`() {
        val status = ready.copy(live = true, engine = EngineState.Failed("line one\n" + "x".repeat(200))).status
        assertTrue(status.text.startsWith("Lỗi: line one x"), status.text)
        assertEquals("Lỗi: ".length + 80, status.text.length)
        assertEquals(Tone.PROBLEM, status.tone)
        assertTrue(status.canRetry)
    }

    // ---- the sentences below -----------------------------------------------------------------------------------
    @Test
    fun `the sentences are those of this game, or of the last time`() {
        assertEquals("Vừa dịch", ready.copy(recent = listOf(sentence)).recentTitle)
        val before = HomeState(step = Step.CAPTURE, recent = listOf(sentence), recentGame = "Lantern Road")
        assertEquals("Lần chơi trước, Lantern Road", before.recentTitle)
        assertFalse(before.showGuide)
        assertNull(before.recentNote)
    }

    @Test
    fun `without a sentence there is something to read`() {
        assertEquals("Vừa dịch" to "Chưa có câu nào của game này.", ready.recentTitle to ready.recentNote)
        assertTrue(ready.showGuide)
        val first = HomeState()
        assertEquals("Bắt đầu" to null, first.recentTitle to first.recentNote)
        assertTrue(first.showGuide)
        assertEquals(3, HomeState.GUIDE.size)
    }

    @Test
    fun `sentences read for something else are not shown`() {
        // the list of the last time, when a source was just chosen; one of another game; and one of a capture that ended
        val lastTime = ready.copy(recent = listOf(sentence), recentFor = null, recentGame = "Ashfall")
        val otherGame = ready.copy(recent = listOf(sentence), recentFor = "other")
        val ended = HomeState(step = Step.CAPTURE, gameId = "g", recent = listOf(sentence), recentFor = "g", recentGame = "Lantern Road")
        for (state in listOf(lastTime, otherGame, ended)) {
            assertEquals(emptyList(), state.sentences)
            assertNull(state.recentNote)  // whether there are any is not known yet
            assertFalse(state.showGuide)
        }
        assertEquals("Vừa dịch", lastTime.recentTitle)
        assertEquals("", ended.recentTitle)
        assertEquals(listOf(sentence), ready.copy(recent = listOf(sentence)).sentences)
        assertEquals(listOf(sentence), HomeState(step = Step.CAPTURE, recent = listOf(sentence)).sentences)
    }

    // ---- the picture -------------------------------------------------------------------------------------------
    @Test
    fun `the note of the picture`() {
        assertEquals("Mở game rồi bấm nút nổi ScreenTrans để dịch. Hình của lần dịch sẽ hiện ở đây.",
            previewNote(hasPicture = false, needsRegion = false))
        assertEquals("Hình lần dịch gần nhất", previewNote(hasPicture = true, needsRegion = false))
        assertEquals("Hình lần dịch gần nhất. Chưa có vùng dịch. Hãy chọn phần có lời thoại.",
            previewNote(hasPicture = true, needsRegion = true))
        assertEquals("Chưa có vùng dịch. Hãy chọn phần có lời thoại. Hình của lần dịch sẽ hiện ở đây.",
            previewNote(hasPicture = false, needsRegion = true))
    }

    @Test
    fun `the picture is as high as its shape, within limits`() {
        assertEquals(180, PreviewFit.height(320, 1280, 720, lowest = 120, highest = 400))
        assertEquals(400, PreviewFit.height(320, 591, 1280, lowest = 120, highest = 400))  // a phone held upright
        assertEquals(120, PreviewFit.height(320, 1280, 100, lowest = 120, highest = 400))
        assertEquals(120, PreviewFit.height(320, 0, 0, lowest = 120, highest = 400))
        assertEquals(120, PreviewFit.height(320, 1280, 720, lowest = 120, highest = 90))  // a very low window
    }

    @Test
    fun `the whole picture lies in the middle`() {
        assertContentEquals(floatArrayOf(0f, 0f, 0.25f), PreviewFit.place(320, 180, 1280, 720))
        assertContentEquals(floatArrayOf(110f, 0f, 0.25f), PreviewFit.place(320, 100, 400, 400))
        assertContentEquals(floatArrayOf(0f, 40f, 1f), PreviewFit.place(100, 100, 100, 20))
    }

    // ---- the choice of the game --------------------------------------------------------------------------------
    @Test
    fun `the games to choose from`() {
        val saved = listOf("a.game" to "Ashfall", Profile.DEFAULT_ID to "cũ")
        assertEquals(listOf(
            GameChoice(GameAction.AUTO, "Tự nhận game", current = true),
            GameChoice(GameAction.GRANT, "Cho phép tự nhận game…"),
            GameChoice(GameAction.GAME, "Mặc định", Profile.DEFAULT_ID),
            GameChoice(GameAction.GAME, "Ashfall", "a.game"),
        ), gameChoices(manual = "", access = false, saved))
    }

    @Test
    fun `with the permission and a choice made by hand`() {
        val choices = gameChoices(manual = "a.game", access = true, listOf("a.game" to "Ashfall"))
        assertEquals(listOf("Tự nhận game", "Mặc định", "Ashfall"), choices.map { it.label })
        assertEquals(listOf("Ashfall"), choices.filter { it.current }.map { it.label })
    }
}
