package dev.screentrans.core.subtitles

import screentrans.text.Kind
import screentrans.text.Paragraph
import screentrans.text.Segment

/** The passage the text blocks of a read show: joined (reading order) with "\n", drawn as one block over them. */
class SubtitleFound(
    val match: SubtitleMatch,
    val source: String,
    val box: FloatArray,  // l, t, r, b around every text block
    val lineHeight: Float,
    val linePitch: Float,
    val angle: Float,
)

/** Same as windows/app/subtitles/screen.py `find`. */
fun findSubtitle(index: SubtitleIndex?, paragraphs: List<Paragraph>): SubtitleFound? {
    if (index == null) return null
    val texts = paragraphs.filter { it.kind == Kind.TEXT }
    if (texts.isEmpty()) return null
    val source = texts.joinToString("\n") { it.text }
    val m = index.match(source) ?: return null
    val first = texts.first()
    val box = floatArrayOf(texts.minOf { it.left }, texts.minOf { it.top }, texts.maxOf { it.right }, texts.maxOf { it.bottom })
    return SubtitleFound(m, source, box, first.lineHeight, first.linePitch, first.angle)
}

/** Dịch một lần: the name lines as they are plus the passage's Vietnamese over the text, or null. */
fun prebuiltSegments(index: SubtitleIndex?, paragraphs: List<Paragraph>): List<Segment>? {
    val found = findSubtitle(index, paragraphs) ?: return null
    val names = paragraphs.filter { it.kind == Kind.NAME }
        .map { Segment(Kind.NAME, it.text, null, it.left, it.top, it.right, it.bottom, it.angle, it.lineHeight, it.linePitch) }
    val b = found.box
    val entry = index!!.file.entries[found.match.entry]  // found != null: there is an index
    return names + Segment(Kind.TEXT, found.source, found.match.text, b[0], b[1], b[2], b[3], found.angle,
        found.lineHeight, found.linePitch, passage = entry.en to entry.vi)
}
