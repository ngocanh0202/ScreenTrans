package dev.screentrans.live

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Color
import android.os.SystemClock
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import dev.screentrans.OwnScreen
import dev.screentrans.capture.ScreenCapturer
import dev.screentrans.core.CaptureProbe
import dev.screentrans.core.EngineEvent
import dev.screentrans.core.EngineJob
import dev.screentrans.core.SUPERSEDED
import dev.screentrans.core.TranslationEngine
import dev.screentrans.core.live.BlockStyle
import dev.screentrans.core.live.LiveHost
import dev.screentrans.core.live.LiveParams
import dev.screentrans.core.live.LiveSession
import dev.screentrans.core.live.Thumb
import dev.screentrans.core.profile.ProfileLogic
import dev.screentrans.ui.Overlays
import dev.screentrans.ui.dp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import screentrans.text.Kind
import screentrans.text.Paragraph
import screentrans.text.Segment

/**
 * Android Live (4b): every tick compares small gray thumbnails of the watched regions (read straight
 * from the held frame) and feeds [LiveSession]; translations are drawn over each text block, sentence by
 * sentence. Once per capture session a probe checks whether our overlays end up in the frames:
 * single-app capture (Android 14+) → no; full-screen capture → yes, then the layer is hidden for each
 * OCR capture and our own redraws are ignored. Main thread only.
 */
class LiveController(
    private val context: Context,
    private val scope: CoroutineScope,
    private val capturer: ScreenCapturer,
    private val engine: TranslationEngine<Bitmap>,
    private val overlays: Overlays,
    private val newId: () -> Int,
    /** Show a message to the user (a result card). */
    private val notify: (String) -> Unit,
    /** Hide / show our other windows (the bubble) around an OCR capture when overlays are captured. */
    private val hideOthers: (Boolean) -> Unit,
) : LiveHost {
    enum class CaptureMode { UNKNOWN, HIDDEN, CAPTURED }

    private companion object {
        const val THUMB_W = Thumb.WIDTH
    }

    var captureMode = CaptureMode.UNKNOWN
        private set
    private var session: LiveSession? = null
    private var loop: Job? = null
    private var events: Job? = null
    private var ocrCapture: Job? = null
    private var regions: List<IntArray> = emptyList()
    private var prev: Array<FloatArray?> = emptyArray()
    private var ignore: List<IntArray> = emptyList()
    private var masks: Array<BooleanArray?> = emptyArray()
    private var style = "match"
    private val frames = HashMap<Int, Bitmap>()      // OCR job -> the frame it reads (to sample colours)
    private var lastOcrFrame: Bitmap? = null
    private var shown: (Bitmap) -> Unit = {}
    private var game: String? = null
    private var beforeTranslate: () -> Unit = {}
    private val styles = HashMap<String, BlockStyle>()
    private val drawnStyles = HashMap<String, BlockStyle>()
    private val regionStyles = HashMap<Int, BlockStyle>()
    private val cellStyles = HashMap<String, BlockStyle>()  // region cell + kind -> its remembered "match" colours
    private val cellFonts = HashMap<String, Float>()  // region cell + kind -> its remembered font size (px)
    private var blackTicks = 0
    private var blackReported = false
    private var sawGame = false  // a non-black frame since Live started: later black frames are scene fades
    private var layer: LiveAreaLayer? = null
    private var capturing = false
    private var startedAt = 0L
    private var hintShown = false

    /** Our menu / one-shot results are on screen: they would end up in the Live frames, so wait. */
    var paused = false
        set(value) {
            if (field == value) return
            field = value
            if (!value) {
                resetReference()
                session?.overlayChanged()
            }
        }

    val running: Boolean get() = session?.running == true

    // ---- debug log (bubble menu "Lưu nhật ký Live") ----------------------------------------------------
    private val logLines = ArrayDeque<String>()

    private fun log(line: String) {
        val t = (SystemClock.uptimeMillis() - startedAt) / 1000.0
        logLines.addLast("%8.2f  %s".format(t, line))
        while (logLines.size > 400) logLines.removeFirst()
    }

    /** The last 400 Live events (OCR text, translation requests and results, failures). */
    fun logText(): String = logLines.joinToString("\n")

    /** Every translated sentence Live shows now (for "edit the last translation"). */
    fun shownSegments(): List<Segment> = session?.shownSegments().orEmpty()

    /** The game's subtitles changed while Live runs (imported, downloaded or removed). */
    fun setSubtitles(index: dev.screentrans.core.subtitles.SubtitleIndex?) {
        session?.subtitles = index
    }

    /** No game is in front (see [LiveSession.away]). */
    fun setAway(away: Boolean) {
        val s = session ?: return
        if (s.away == away) return
        log(if (away) "no game in front: waiting" else "a game is in front")
        s.away = away
        if (!away) {
            resetReference()
            s.overlayChanged()
        }
    }

    fun applyCorrection(source: String, corrected: String) {
        session?.applyCorrection(source, corrected)
    }

    private fun now(): Int = (SystemClock.uptimeMillis() - startedAt).toInt()

    /**
     * [scopeName]: "screen" ([regionsPx] = the whole screen) or "region"; [ignorePx]: parts left out of the
     * change detection (blinking arrow, animated HUD); [params]: from the game profile; [onSentence]: see
     * [LiveSession]; [onShown]: the frame read last (nobody changes it) and what is drawn over it, after every change.
     */
    fun start(regionsPx: List<IntArray>, scopeName: String, ignorePx: List<IntArray> = emptyList(),
              params: LiveParams = LiveParams(partialIntervalMs = 500), styleName: String = "match",
              textScale: Float = 1f, growLong: Boolean = true, dim: Float = dev.screentrans.core.Layout.DEFAULT_DIM,
              subtitles: dev.screentrans.core.subtitles.SubtitleIndex? = null,
              /** Every translation belongs to [game]; [beforeTranslate] makes sure the engine has it. */
              game: String? = null, beforeTranslate: () -> Unit = {},
              onSentence: (source: String, translation: String, kind: String, translator: String) -> Unit = { _, _, _, _ -> },
              onShown: (frame: Bitmap, segments: List<Segment>, regions: List<IntArray>) -> Unit = { _, _, _ -> }) {
        stop()
        style = styleName
        regions = regionsPx
        ignore = ignorePx
        prev = arrayOfNulls(regionsPx.size)
        masks = arrayOfNulls(regionsPx.size)
        blackTicks = 0
        blackReported = false
        sawGame = false
        startedAt = SystemClock.uptimeMillis()
        this.game = game
        this.beforeTranslate = beforeTranslate
        val s = LiveSession(params, scopeName, regionsPx.size, host = this, onSentence = onSentence, own = OwnScreen)
        s.subtitles = subtitles  // phụ đề dịch sẵn: passages of the game's subtitles are drawn, not translated
        session = s
        shown = { frame ->
            // not a picture of ScreenTrans itself (whole-screen capture)
            val drawn = if (s.showsGame && !OwnScreen.open) s.drawnSegments() else emptyList()
            if (drawn.any { it.translation != null }) onShown(frame, drawn, if (scopeName == "screen") emptyList() else regionsPx)
        }
        val l = LiveAreaLayer(context)
        overlays.add(l, overlays.params(MATCH_PARENT, MATCH_PARENT, touchable = false))
        l.scale = textScale
        l.growLong = growLong
        l.dim = dim
        layer = l
        events = scope.launch { engine.events.collect(::onEvent) }
        loop = scope.launch {
            if (captureMode == CaptureMode.UNKNOWN) probe()
            // Unknown (the probe saw no frame): hide while capturing, never OCR our own translations.
            s.overlaysInCapture = captureMode != CaptureMode.HIDDEN
            log("start scope=$scopeName style=$styleName capture=$captureMode regions=${regions.size} ignore=${ignore.size}")
            if (s.overlaysInCapture && !hintShown) {
                hintShown = true
                notify("Bản dịch Live sẽ nháy nhẹ khi chụp. Để hết nháy: Dừng ScreenTrans, bật lại và chọn " +
                    "\"Một ứng dụng\" → game khi Android hỏi quyền ghi màn hình.")
            }
            while (isActive && s.running) {
                if (!capturing && !paused && !s.away) tick(s)
                delay(s.nextDelayMs().toLong())
            }
        }
    }

    fun stop() {
        session?.stop()
        session = null
        loop?.cancel()
        events?.cancel()
        ocrCapture?.cancel()
        loop = null
        events = null
        ocrCapture = null
        overlays.remove(layer)
        layer = null
        frames.clear()
        styles.clear()
        drawnStyles.clear()
        cellStyles.clear()
        regionStyles.clear()
        cellFonts.clear()
        lastOcrFrame = null
        shown = {}
        if (capturing) hideOthers(false)
        capturing = false
    }

    /** One-shot translations hide Live windows so they are not captured. */
    fun setVisible(visible: Boolean) {
        layer?.visibility = if (visible) View.VISIBLE else View.INVISIBLE
        if (visible) resetReference()
    }

    private fun resetReference() {
        prev = arrayOfNulls(regions.size)
    }

    /** Draw a small magenta square in a corner, capture, and see whether it shows up in the frame. */
    private suspend fun probe() {
        val size = context.dp(24)
        val x = capturer.width - size - context.dp(8)
        val y = context.dp(8)
        val v = View(context).apply { setBackgroundColor(Color.MAGENTA) }
        overlays.add(v, overlays.params(size, size, touchable = false).apply { this.x = x; this.y = y })
        val shownAt = SystemClock.uptimeMillis()
        delay(300)
        val frame = capturer.capture(newerThan = shownAt)
        overlays.remove(v)
        if (frame == null) return  // try again next time Live starts
        val inset = size / 4
        val w = (size - 2 * inset).coerceAtMost(frame.width - x - inset).coerceAtLeast(1)
        val h = (size - 2 * inset).coerceAtMost(frame.height - y - inset).coerceAtLeast(1)
        val px = IntArray(w * h)
        frame.getPixels(px, 0, w, (x + inset).coerceIn(0, frame.width - 1), (y + inset).coerceIn(0, frame.height - 1), w, h)
        captureMode = when (CaptureProbe.verdict(px, Color.MAGENTA)) {
            CaptureProbe.Verdict.OVERLAY_CAPTURED -> CaptureMode.CAPTURED
            CaptureProbe.Verdict.OVERLAY_HIDDEN -> CaptureMode.HIDDEN
            CaptureProbe.Verdict.BLACK -> CaptureMode.UNKNOWN  // chosen app not on screen yet: decide later
        }
        resetReference()
    }

    private fun tick(s: LiveSession) {
        val thumbs = regions.map { capturer.thumbnail(it) }
        if (thumbs.all { it == null }) return  // no frame yet
        if (thumbs.all { it == null || it.average() < 2.0 }) {
            // Only a black WHOLE frame means the game is not visible (an empty dark dialogue box is fine).
            val whole = capturer.thumbnail(intArrayOf(0, 0, capturer.width, capturer.height)) ?: return
            if (whole.average() < 2.0) {
                if (++blackTicks == 1) log("black frames start (frame age ${SystemClock.uptimeMillis() - capturer.lastFrameAt} ms)")
                // a fade to black after the game was seen: nothing of the old scene may float over it
                if (sawGame && blackTicks == 3) s.clearBlocks()
                // Only before the game was ever seen: afterwards a black screen is a fade / loading screen,
                // and the warning used to linger over the next scene.
                if (blackTicks >= 10 && !blackReported && !sawGame) {  // ~3 s of black frames
                    blackReported = true
                    notify("Không thấy hình game (game chặn chụp màn hình, hoặc bạn đang ở ứng dụng khác) — Live chờ tới khi thấy lại hình.")
                }
                return
            }
        }
        if (blackTicks > 0) log("black frames end after $blackTicks ticks")
        blackTicks = 0
        blackReported = false
        sawGame = true
        var worst = 0f
        thumbs.forEachIndexed { i, thumb ->
            if (thumb == null) return@forEachIndexed
            prev[i]?.let { worst = maxOf(worst, Thumb.diff(it, thumb, mask(i, regions[i], thumb.size))) }
            prev[i] = thumb
        }
        s.onFrame(now(), worst)
    }

    /** Thumbnails are THUMB_W wide (narrower regions are rare: no mask then). */
    private fun mask(i: Int, region: IntArray, size: Int): BooleanArray? {
        if (ignore.isEmpty() || size % THUMB_W != 0) return null
        val m = masks[i]
        if (m != null && m.size == size) return m
        return ProfileLogic.ignoreMask(region, ignore, THUMB_W, size / THUMB_W).also { masks[i] = it }
    }

    // ---- LiveHost -----------------------------------------------------------------------------------
    override fun requestOcr(final: Boolean): Int {
        val id = newId()
        log("request ocr $id final=$final")
        val s = session ?: return id
        ocrCapture = scope.launch {
            val frame = if (s.overlaysInCapture) {
                capturing = true
                layer?.visibility = View.INVISIBLE
                hideOthers(true)
                val hiddenAt = SystemClock.uptimeMillis()
                delay(50)
                val f = capturer.capture(newerThan = hiddenAt)
                hideOthers(false)
                if (session === s) {
                    layer?.visibility = View.VISIBLE
                    delay(120)  // let a frame with our layer back arrive: it becomes the new reference
                    resetReference()
                    s.overlayChanged()
                }
                capturing = false
                f
            } else {
                capturer.capture()
            }
            if (session !== s || s.away) return@launch
            if (frame == null) {
                s.onJobFailed(id)
                return@launch
            }
            frames[id] = frame
            engine.submit(EngineJob(id, fullScreen = false, image = frame, regions = regions, liveOcr = true))
        }
        return id
    }

    override fun requestTranslate(paragraphs: List<List<Paragraph>>, speaker: String?): Int {
        val id = newId()
        log("translate $id: " + paragraphs.flatten().joinToString(" | ") { "\"${it.text}\"" })
        beforeTranslate()
        val s = session
        engine.submit(EngineJob<Bitmap>(id, fullScreen = false, image = null, liveParagraphs = paragraphs, liveSpeaker = speaker,
            game = game, wanted = { s?.running == true && !s.away }))  // stopped or no game: what waits is not sent
        return id
    }

    override fun setBlock(region: Int, key: String, text: String, box: FloatArray, kind: Kind, lineHeight: Float, angle: Float,
                          linePitch: Float) {
        val k = "$region:$key"
        val cell = styleCell(region, box, kind)
        val colors = blockStyle(region, k, cell, box, lineHeight, angle)
        if (colors == null) drawnStyles.remove(k) else drawnStyles[k] = colors
        // the OCR line height depends on the letters ("Thy" vs "ace"): a change under 30 % keeps the cell's size
        val read = BlockStyle.fontPxFor(lineHeight)
        val old = cellFonts[cell]
        val fontPx = if (read == null) old else if (old != null && kotlin.math.abs(read - old) <= 0.30f * old) old else read
        if (fontPx != null) cellFonts[cell] = fontPx
        // the drawn rows keep the steady font's line (OCR heights jitter), on the source's row distance
        val rowHeight = fontPx?.let { it / BlockStyle.FONT_PER_LINE } ?: lineHeight
        layer?.set(k, text, box, kind, fontPx, colors, angle, rowHeight, linePitch)  // whole text, never cut
    }

    override fun hasNewBlockStyle(region: Int, key: String, box: FloatArray, kind: Kind, lineHeight: Float, angle: Float): Boolean {
        if (style != "match") return false
        val k = "$region:$key"
        return blockStyle(region, k, styleCell(region, box, kind), box, lineHeight, angle) != drawnStyles[k]
    }

    private fun styleCell(region: Int, box: FloatArray, kind: Kind): String {
        val r = regions.getOrNull(region)
        return "$region:" + if (r == null) "" else
            BlockStyle.styleCell(box[0] - r[0], box[1] - r[1], r[2] - r[0], r[3] - r[1], kind.name.lowercase())
    }

    private fun blockStyle(region: Int, key: String, cell: String, box: FloatArray, lineHeight: Float, angle: Float): BlockStyle? {
        if (style != "match") return null
        return styles[key] ?: run {
            val sampled = cellStyles[cell] ?: lastOcrFrame?.sampleStyle(box, lineHeight, angle)?.also {
                cellStyles[cell] = it
                regionStyles[region] = it
            }
            sampled?.also { styles[key] = it } ?: regionStyles[region]
        }
    }

    override fun removeBlock(region: Int, key: String) {
        styles.remove("$region:$key")
        drawnStyles.remove("$region:$key")
        layer?.remove("$region:$key")
    }

    private fun onEvent(e: EngineEvent) {
        val s = session ?: return
        when (e) {
            is EngineEvent.OcrDone -> {
                if (s.owns(e.jobId)) log("ocr ${e.jobId}: " + e.paragraphs.joinToString(" | ") { r ->
                    r.joinToString(" / ") { "${it.kind} \"${it.text}\" @${it.left.toInt()},${it.top.toInt()}-${it.right.toInt()},${it.bottom.toInt()} h${it.lineHeight.toInt()}" }
                })
                frames.remove(e.jobId)?.let { lastOcrFrame = it }
                val mine = s.owns(e.jobId)
                s.onOcrDone(e.jobId, e.paragraphs)
                if (mine) lastOcrFrame?.let(shown)
            }
            is EngineEvent.Partial -> {
                if (s.owns(e.jobId)) log("partial ${e.jobId}: " + e.segments.flatten().joinToString(" | ") { "\"${it.source}\" → \"${it.translation}\"" })
                s.onPartial(e.jobId, e.segments, e.translator)
                if (s.owns(e.jobId)) lastOcrFrame?.let(shown)
            }
            is EngineEvent.Done -> s.onJobEnded(e.jobId)
            is EngineEvent.JobFailed -> {
                frames.remove(e.jobId)
                if (s.owns(e.jobId)) log("job ${e.jobId} failed: ${e.why}")
                s.onJobFailed(e.jobId, superseded = e.why == SUPERSEDED)
            }
            is EngineEvent.SegmentReady, is EngineEvent.SoFar -> Unit
            is EngineEvent.Notice, is EngineEvent.Used, is EngineEvent.Fallback, is EngineEvent.Translator -> Unit  // shown by Controller
        }
    }
}
