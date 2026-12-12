package screentrans.mt

import com.google.gson.JsonParser
import org.junit.jupiter.api.Assumptions.assumeTrue
import org.junit.jupiter.api.Test
import java.io.File
import kotlin.test.assertContentEquals
import kotlin.test.assertEquals
import kotlin.test.assertTrue

class GoldenTest {
    private val modelDir = File(System.getProperty("mt.modelDir") ?: "")
    private val goldenFile = File(System.getProperty("mt.golden") ?: "")

    private data class Golden(
        val text: String,
        val srcIds: IntArray,
        val outIds: IntArray,
        val outText: String,
        val beamIds: IntArray?,
    )

    private fun golden(): List<Golden> {
        assumeTrue(goldenFile.isFile && File(modelDir, "decoder_model_merged.onnx").isFile, "model/golden not exported; skipping")
        return JsonParser.parseString(goldenFile.readText()).asJsonArray.map { e ->
            val o = e.asJsonObject
            Golden(
                o["text"].asString,
                o["src_ids"].asJsonArray.map { it.asInt }.toIntArray(),
                o["out_ids"].asJsonArray.map { it.asInt }.toIntArray(),
                o["out_text"].asString,
                o.getAsJsonArray("beam_ids")?.map { it.asInt }?.toIntArray(),
            )
        }
    }

    private fun norm(s: String) = s.split(Regex("\\s+")).filter { it.isNotEmpty() }.joinToString(" ")

    @Test
    fun `tokenizer matches python ids`() {
        val items = golden()
        val sp = SentencePieceUnigram(File(modelDir, "sp_source.json").readText())
        val vocab = MarianVocab(File(modelDir, "vocab.json").readText())
        val mismatched = items.filter { !vocab.ids(sp.encode(it.text)).contentEquals(it.srcIds) }
        mismatched.firstOrNull()?.let {
            println("first mismatch: '${it.text}'\n  kotlin=${vocab.ids(sp.encode(it.text)).toList()}\n  python=${it.srcIds.toList()}")
        }
        assertEquals(0, mismatched.size, "${mismatched.size}/${items.size} sentences tokenized differently")
    }

    @Test
    fun `tokenizer matches spm on tricky characters`() {
        golden()
        val cases = File(goldenFile.parentFile, "golden_tokenizer.json")
        assumeTrue(cases.isFile, "golden_tokenizer.json not exported; skipping")
        val sp = SentencePieceUnigram(File(modelDir, "sp_source.json").readText())
        val vocab = MarianVocab(File(modelDir, "vocab.json").readText())
        val bad = JsonParser.parseString(cases.readText()).asJsonArray.map { it.asJsonObject }.filter { c ->
            val text = c["text"].asString
            val want = c["src_ids"].asJsonArray.map { it.asInt }.toIntArray()
            val got = vocab.ids(sp.encode(text))
            if (!got.contentEquals(want)) println("mismatch ${text.map { "%04x".format(it.code) }}: kotlin=${got.toList()} python=${want.toList()}")
            !got.contentEquals(want)
        }
        assertEquals(0, bad.size, "${bad.size} tricky cases tokenized differently")
    }

    @Test
    fun `source is capped at 512 ids ending with eos`() {
        val vocab = MarianVocab("""{"</s>": 0, "<unk>": 1, "<pad>": 2, "▁a": 3}""")
        val ids = vocab.ids(List(900) { "▁a" })
        assertEquals(MarianVocab.MAX_SRC, ids.size)
        assertEquals(0, ids.last())
    }

    @Test
    fun `overlong input translates without crashing`() {
        golden()
        Translator(modelDir).use { tr ->
            val out = tr.translate("The cat sat on the mat. ".repeat(120), maxLen = 20)
            assertTrue(out.isNotBlank())
        }
    }

    @Test
    fun `greedy decode matches python`() {
        val items = golden()
        OrtSeq2Seq(modelDir).use { model ->
            for (g in items) {
                val out = greedyDecode(model, g.srcIds, model.startId, model.eosId, model.padId)
                assertContentEquals(g.outIds, out, "decode differs for '${g.text}'")
            }
        }
    }

    @Test
    fun `beam decode matches python`() {
        val items = golden()
        OrtSeq2Seq(modelDir).use { model ->
            for (item in items) {
                val expected = checkNotNull(item.beamIds) {
                    "Regenerate the model fixture with python -m models.onnx_ref golden"
                }
                val actual = beamDecode(model, item.srcIds, model.startId, model.eosId, model.padId)
                assertContentEquals(expected, actual, "beam decode differs for '${item.text}'")
            }
        }
    }

    @Test
    fun `decode text matches python`() {
        val items = golden()
        val vocab = MarianVocab(File(modelDir, "vocab.json").readText())
        for (g in items) assertEquals(norm(g.outText), norm(vocab.decode(g.outIds)))
    }

    @Test
    fun `translator end to end`() {
        val items = golden()
        Translator(modelDir).use { tr ->
            assertEquals(norm(items[0].outText), norm(tr.translate(items[0].text, beamSize = 1)))
        }
    }

    @Test
    fun `count tokens equals source ids length`() {
        val items = golden()
        Translator(modelDir).use { tr ->
            for (g in items) assertEquals(g.srcIds.size, tr.countTokens(g.text), g.text)
        }
    }

    @Test
    fun `beam finds a better sequence and closes shared states`() {
        var opened = 0
        var closed = 0
        fun state(): DecoderState {
            opened++
            return object : DecoderState {
                private var active = true
                override fun close() {
                    check(active)
                    active = false
                    closed++
                }
            }
        }
        val model = object : Seq2SeqModel {
            override fun start(srcIds: IntArray) = state()
            override fun step(state: DecoderState, lastToken: Int): Pair<FloatArray, DecoderState> {
                val logits = when (lastToken) {
                    3 -> floatArrayOf(-8f, 2f, 1.9f, 10f, Float.NaN)
                    1 -> floatArrayOf(0f, 0f, 0f, 10f, Float.NaN)
                    else -> floatArrayOf(9f, 0f, 0f, 10f, Float.NaN)
                }
                return logits to state()
            }
        }
        assertContentEquals(intArrayOf(2, 0), beamDecode(model, intArrayOf(0), 3, 0, 3, beamSize = 2, maxLen = 2))
        assertEquals(opened, closed)
    }

    @Test
    fun `fake model stops at maxLen`() {
        val fake = object : Seq2SeqModel {
            override fun start(srcIds: IntArray): DecoderState = DecoderState.NONE
            override fun step(state: DecoderState, lastToken: Int): Pair<FloatArray, DecoderState> =
                FloatArray(10).also { it[5] = 1f } to DecoderState.NONE
        }
        val out = greedyDecode(fake, intArrayOf(1, 0), startId = 9, eosId = 0, padId = 9, maxLen = 7)
        assertEquals(7, out.size)
        assertEquals(listOf(5), out.distinct())
    }

    @Test
    fun `pad token is never generated`() {
        val fake = object : Seq2SeqModel {
            override fun start(srcIds: IntArray): DecoderState = DecoderState.NONE
            override fun step(state: DecoderState, lastToken: Int): Pair<FloatArray, DecoderState> =
                FloatArray(10).also { it[9] = 5f; it[0] = 1f } to DecoderState.NONE
        }
        assertContentEquals(intArrayOf(0), greedyDecode(fake, intArrayOf(1, 0), startId = 9, eosId = 0, padId = 9))
    }

    @Test
    fun `empty input is not sent to the model`() {
        assertEquals("", Translator.blankOrNull(""))
        assertEquals("", Translator.blankOrNull("   "))
        assertEquals(null, Translator.blankOrNull("Hi"))
    }
}
