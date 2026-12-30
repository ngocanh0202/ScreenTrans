package dev.screentrans.core.ui

import dev.screentrans.core.EngineState
import dev.screentrans.core.LoadingText
import dev.screentrans.core.Step
import dev.screentrans.core.history.HistoryEntry
import dev.screentrans.core.profile.Profile
import kotlin.math.ceil

/** What the home page shows and says; the views only draw it. Same words as the Windows home page where both have them. */
data class HomeState(
    /** The game's name; "": not read yet, like everything below [engine]. */
    val game: String = "",
    /** Its profile's id. */
    val gameId: String = "",
    val step: Step = Step.OVERLAY,
    val notificationsOk: Boolean = false,
    /** A source is captured. */
    val running: Boolean = false,
    val live: Boolean = false,
    /** null while nothing is captured. */
    val engine: EngineState? = null,
    val screenScope: Boolean = false,
    /** A region is to be translated, and none is chosen yet. */
    val needsRegion: Boolean = false,
    /** The style "Dễ đọc"; false: "Giống game". */
    val readable: Boolean = false,
    /** The darkness of the "Dễ đọc" background. */
    val dim: Float = 1f,
    val textScale: Float = 1f,
    /** Mode (Profile.ONE_SHOT / LIVE) to its chosen OCR and the "Đang dùng: …" line. */
    val ocr: Map<String, Pair<String, String>> = emptyMap(),
    /** The newest sentences of the game; while nothing is captured: of the game played last. */
    val recent: List<HistoryEntry> = emptyList(),
    /** The captured game [recent] was read for; null: read while nothing was captured. */
    val recentFor: String? = null,
    /** That game's name. */
    val recentGame: String = "",
) {
    val canTranslate: Boolean get() = step == Step.RUNNING

    val steps: List<SetupStep> get() = homeSteps(step, notificationsOk, running)

    /** The label of the one button for the next step; null: nothing is left to do. */
    val nextStep: String?
        get() = when (step) {
            Step.OVERLAY -> "Cho phép hiện trên ứng dụng khác"
            Step.NOTIFICATIONS -> "Cho phép thông báo"
            Step.CAPTURE -> "Chọn nguồn chụp…"
            Step.RUNNING -> null
        }

    val status: HomeStatus
        get() = when {
            !running -> HomeStatus("Chưa chọn nguồn chụp")
            !canTranslate -> HomeStatus("Cần quyền hiện trên ứng dụng khác", Tone.PROBLEM)
            engine is EngineState.Loading -> HomeStatus(engine.stage, busy = true)
            engine is EngineState.Failed ->
                HomeStatus("Lỗi: ${engine.message.replace('\n', ' ').take(ERROR_LENGTH)}", Tone.PROBLEM, canRetry = true)
            live -> HomeStatus("Live đang chạy", Tone.LIVE)
            else -> HomeStatus(LoadingText.READY)
        }

    /** [recent] belongs to what the page shows now; else the right sentences are still being read. */
    private val recentRead: Boolean get() = recentFor == if (running) gameId else null

    /** What stands under [recentTitle]. */
    val sentences: List<HistoryEntry> get() = if (recentRead) recent else emptyList()

    val recentTitle: String
        get() = when {
            running -> "Vừa dịch"
            !recentRead -> ""
            else -> if (recent.isNotEmpty()) "Lần chơi trước, $recentGame" else "Bắt đầu"
        }

    val recentNote: String? get() = if (running && showGuide) "Chưa có câu nào của game này." else null

    /** [GUIDE] stands where the sentences will be. */
    val showGuide: Boolean get() = recentRead && recent.isEmpty()

    companion object {
        /** Sentences under "Vừa dịch". */
        const val RECENT = 5
        private const val ERROR_LENGTH = 80
        val GUIDE = listOf("Chọn nguồn chụp rồi mở game.", "Chọn vùng có lời thoại, hoặc dịch toàn màn hình.",
            "Bấm nút nổi ScreenTrans để dịch một lần, hoặc bật Live để tự dịch.")
    }
}

enum class Tone { PLAIN, LIVE, PROBLEM }

data class HomeStatus(val text: String, val tone: Tone = Tone.PLAIN, val busy: Boolean = false, val canRetry: Boolean = false)

enum class StepState { DONE, SKIPPED, NEXT, LATER }

data class SetupStep(val title: String, val note: String, val state: StepState)

/**
 * What stands between the user and the first translation, in the order of nextStep. Both permissions given: one line.
 * [running]: a source is captured already, only the overlay permission was taken back.
 */
fun homeSteps(step: Step, notificationsOk: Boolean = step == Step.CAPTURE, running: Boolean = false): List<SetupStep> {
    if (step == Step.RUNNING) return emptyList()
    val source = when {
        running -> SetupStep(SOURCE, "Đang chụp", StepState.DONE)
        step == Step.CAPTURE -> SetupStep(SOURCE, SOURCE_NOTE, StepState.NEXT)
        else -> SetupStep(SOURCE, SOURCE_NOTE, StepState.LATER)
    }
    if (step == Step.CAPTURE && notificationsOk) {
        return listOf(SetupStep("Quyền hiển thị và thông báo", ALLOWED, StepState.DONE), source)
    }
    val overlay = if (step == Step.OVERLAY) SetupStep(OVERLAY, "Để nút nổi và bản dịch hiện trên game.", StepState.NEXT)
        else SetupStep(OVERLAY, ALLOWED, StepState.DONE)
    val notifications = when {
        notificationsOk -> SetupStep(NOTIFICATIONS, ALLOWED, StepState.DONE)
        step == Step.CAPTURE -> SetupStep(NOTIFICATIONS, "Chưa cho phép. Vẫn dịch được.", StepState.SKIPPED)
        else -> SetupStep(NOTIFICATIONS, "Để dừng chụp từ thanh thông báo.",
            if (step == Step.NOTIFICATIONS) StepState.NEXT else StepState.LATER)
    }
    return listOf(overlay, notifications, source)
}

private const val OVERLAY = "Hiện trên ứng dụng khác"
private const val NOTIFICATIONS = "Thông báo"
private const val SOURCE = "Chọn nguồn chụp"
private const val SOURCE_NOTE = "Một ứng dụng hoặc cả màn hình."
private const val ALLOWED = "Đã cấp quyền"

/** The line under the home page's picture, or in its place. */
fun previewNote(hasPicture: Boolean, needsRegion: Boolean): String {
    val noRegion = "Chưa có vùng dịch. Hãy chọn phần có lời thoại."
    val label = "Hình lần dịch gần nhất"
    return when {
        hasPicture -> if (needsRegion) "$label. $noRegion" else label
        needsRegion -> "$noRegion Hình của lần dịch sẽ hiện ở đây."
        else -> "Mở game rồi bấm nút nổi ScreenTrans để dịch. Hình của lần dịch sẽ hiện ở đây."
    }
}

/** Where the picture of a frame lies on the home page. All sizes in pixels. */
object PreviewFit {
    /** As high as the frame is at this [width]; [lowest] wins over [highest]. */
    fun height(width: Int, frameW: Int, frameH: Int, lowest: Int, highest: Int): Int {
        val own = if (frameW <= 0) 0 else ceil(width.toDouble() * frameH / frameW).toInt()
        return maxOf(lowest, minOf(own, highest))
    }

    /** (left, top, scale) of the whole frame in the middle of the view. */
    fun place(width: Int, height: Int, frameW: Int, frameH: Int): FloatArray {
        val scale = minOf(width.toFloat() / frameW, height.toFloat() / frameH)
        return floatArrayOf((width - frameW * scale) / 2, (height - frameH * scale) / 2, scale)
    }
}

enum class GameAction { AUTO, GRANT, GAME }

/** A row of the list behind the game's name; [game]: a profile's id, for [GameAction.GAME]. */
data class GameChoice(val action: GameAction, val label: String, val game: String = "", val current: Boolean = false)

/**
 * [manual]: the id chosen by hand, "" = the app finds the game itself, which needs the Usage Access permission
 * ([access]); [saved]: (id, name) of the profiles.
 */
fun gameChoices(manual: String, access: Boolean, saved: List<Pair<String, String>>): List<GameChoice> = buildList {
    add(GameChoice(GameAction.AUTO, "Tự nhận game", current = manual.isEmpty()))
    if (!access) add(GameChoice(GameAction.GRANT, "Cho phép tự nhận game…"))
    val games = listOf(Profile.DEFAULT_ID to "Mặc định") + saved.filter { it.first != Profile.DEFAULT_ID }
    for ((id, name) in games) add(GameChoice(GameAction.GAME, name, id, current = id == manual))
}
