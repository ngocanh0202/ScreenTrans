package screentrans.mt

import java.util.Collections
import java.util.IdentityHashMap
import kotlin.math.exp
import kotlin.math.ln

const val MARIAN_BEAM_SIZE = 2

private data class Hypothesis(val tokens: IntArray, val score: Double, val state: DecoderState?) {
    val rank: Double get() = score / maxOf(1, tokens.size)
}

fun beamDecode(
    model: Seq2SeqModel,
    srcIds: IntArray,
    startId: Int,
    eosId: Int,
    padId: Int,
    beamSize: Int = MARIAN_BEAM_SIZE,
    maxLen: Int = 256,
): IntArray {
    require(beamSize > 0 && maxLen >= 0)
    if (beamSize == 1) return greedyDecode(model, srcIds, startId, eosId, padId, maxLen)

    val owned = Collections.newSetFromMap(IdentityHashMap<DecoderState, Boolean>())
    val initial = model.start(srcIds).also { owned.add(it) }
    var beam = listOf(Hypothesis(intArrayOf(), 0.0, initial))
    try {
        repeat(maxLen) {
            val candidates = mutableListOf<Hypothesis>()
            for (entry in beam) {
                val state = entry.state
                if (state == null) {
                    candidates.add(entry)
                    continue
                }
                val (logits, next) = model.step(state, entry.tokens.lastOrNull() ?: startId)
                owned.add(next)
                val tokens = topTokens(logits, padId, beamSize)
                if (tokens.isEmpty()) continue
                val max = logits[tokens.first()].toDouble()
                val logTotal = max + ln(logits.indices.sumOf { token ->
                    if (token == padId || !logits[token].isFinite()) 0.0 else exp(logits[token].toDouble() - max)
                })
                for (token in tokens) {
                    candidates.add(Hypothesis(entry.tokens + token, entry.score + logits[token] - logTotal,
                        next.takeUnless { token == eosId }))
                }
            }
            if (candidates.isEmpty()) return beam.first().tokens
            beam = candidates.sortedByDescending { it.rank }.take(beamSize)
            val obsolete = owned.iterator()
            while (obsolete.hasNext()) {
                val state = obsolete.next()
                if (beam.none { it.state === state }) {
                    obsolete.remove()
                    state.close()
                }
            }
            if (beam.all { it.state == null }) return beam.first().tokens
        }
        return beam.first().tokens
    } finally {
        owned.forEach { it.close() }
    }
}

private fun topTokens(logits: FloatArray, padId: Int, beamSize: Int): List<Int> {
    val tokens = mutableListOf<Int>()
    for (token in logits.indices) {
        if (token == padId || !logits[token].isFinite()) continue
        val index = tokens.indexOfFirst { logits[token] > logits[it] }
        if (index >= 0) tokens.add(index, token)
        else if (tokens.size < beamSize) tokens.add(token)
        if (tokens.size > beamSize) tokens.removeAt(beamSize)
    }
    return tokens
}
