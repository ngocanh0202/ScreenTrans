package dev.screentrans.core.model

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertIs

/** "Chọn bộ dịch" in shared/fixtures/translator_catalog/README.md; same cases as windows/tests/test_translator_choice.py. */
class TranslatorSetupTest {
    private val gemini = "gemini" to ""
    private val setup = TranslatorSetup(installed = setOf("opus-vi", "opus-ja"), defaultModel = "opus-vi", keys = setOf("gemini"))

    private fun items(s: TranslatorSetup, choice: Pair<String, String>) = TranslatorCatalog.build(
        listOf("opus-vi", "opus-ja", "opus-ko").map {
            ModelRow(it, it, if (it in s.installed) "installed" else "missing", null, null, 1, false, false)
        }, emptyList(),
        listOf("gemini" to "Gemini", "claude" to "Claude", "kaggle" to "Custom server").map { (id, name) ->
            OnlineProvider(id, name, id in s.keys, id == "kaggle", s.hasUrl)
        }, emptyMap(), emptySet(), s.named(choice))

    private fun picker(s: TranslatorSetup, choice: Pair<String, String>, f: TranslatorFailure? = null) =
        s.picker("g", items(s, choice), choice, f)

    @Test
    fun `what can be used now`() {
        assertEquals("", setup.unusable("local" to ""))
        assertEquals("", setup.unusable("local" to "opus-ja"))
        assertEquals(NOT_DOWNLOADED, setup.unusable("local" to "opus-ko"))
        assertEquals("", setup.unusable(gemini))
        assertEquals(NO_KEY, setup.unusable("claude" to ""))
        assertEquals(NO_ADDRESS, setup.copy(keys = setOf("kaggle")).unusable("kaggle" to ""))
        assertEquals(WINDOWS_ONLY, setup.unusable("hy-mt" to ""))
        assertEquals(CANNOT_START, setup.unusable("google" to ""))
    }

    @Test
    fun `an unusable choice changes nothing and opens its setup`() {
        for (wanted in listOf("local" to "opus-ko", "claude" to "", "kaggle" to "", "hy-mt" to "", "google" to "")) {
            assertEquals(TranslatorChoice.SetUp(wanted.first, wanted.second), setup.choose("local" to "", wanted))
        }
    }

    @Test
    fun `the app-wide model is stored as an empty name, the same choice again is no change`() {
        val s = setup.copy(models = mapOf("gemini" to "pro"))
        assertEquals("", assertIs<TranslatorChoice.Use>(s.choose("local" to "", "gemini" to "pro")).model)
        assertEquals("lite", assertIs<TranslatorChoice.Use>(s.choose("local" to "", "gemini" to "lite")).model)
        assertEquals(TranslatorChoice.Same, s.choose(gemini, "gemini" to "pro"))
        assertEquals(TranslatorChoice.Same, s.choose("local" to "", "local" to "opus-vi"))
    }

    @Test
    fun `each side of the switch leads back to its last choice`() {
        val use = assertIs<TranslatorChoice.Use>(setup.choose("local" to "opus-ja", gemini))
        assertEquals(mapOf(OFFLINE to ("local" to "opus-ja"), ONLINE to gemini, LastTranslators.MARIAN to ("local" to "opus-ja")), use.last)
        val s = setup.copy(last = LastTranslators.parse(LastTranslators.dump(use.last)))
        assertEquals("local" to "opus-ja", picker(s, gemini).targets[OFFLINE])
        assertEquals("gemini" to "gemini-2.5-flash", picker(s, "local" to "opus-ja").targets[ONLINE])
    }

    @Test
    fun `targets without a usable last choice`() {
        val gone = setup.copy(last = mapOf(OFFLINE to ("local" to "opus-ko"), ONLINE to ("claude" to "")))
        assertEquals("local" to "opus-vi", picker(gone, gemini).targets[OFFLINE])
        assertEquals("gemini", picker(gone, "local" to "").targets[ONLINE]?.first)          // the first one ready
        val noKeys = gone.copy(keys = emptySet())
        assertEquals("claude", picker(noKeys, "local" to "").targets[ONLINE]?.first)        // none: the last one's key field
        assertEquals("gemini", picker(noKeys.copy(last = emptyMap()), "local" to "").targets[ONLINE]?.first)
        assertIs<TranslatorChoice.SetUp>(noKeys.choose("local" to "", picker(noKeys, "local" to "").targets.getValue(ONLINE)))
    }

    @Test
    fun `broken last translators are ignored`() {
        for (text in listOf("", "{", "[]", "null", """{"offline":"local"}""", """{"offline":["local"]}""", """{"offline":["local",1]}""",
            """{"offline":["gemini",""]}""", """{"online":["nope",""]}""", """{"online":["gemini","",""]}""", """{"online":[null,""]}"""))
            assertEquals(emptyMap(), LastTranslators.parse(text), text)
        assertEquals(mapOf(ONLINE to gemini), LastTranslators.parse("""{"offline":[],"online":["gemini",""]}"""))
    }

    @Test
    fun `the stand-in is the on-device model chosen last if it is here`() {
        assertEquals("opus-vi", setup.fallbackModel)
        assertEquals("opus-ja", setup.copy(last = mapOf(OFFLINE to ("local" to "opus-ja"))).fallbackModel)
        assertEquals("opus-vi", setup.copy(last = mapOf(OFFLINE to ("local" to "opus-ko"))).fallbackModel)
        assertEquals("opus-vi", setup.copy(last = mapOf(OFFLINE to ("hy-mt" to ""))).fallbackModel)
    }

    @Test
    fun `the stand-in survives another offline translator`() {
        val hyMt = setup.copy(helpers = mapOf("hy-mt3" to ""))
        val first = assertIs<TranslatorChoice.Use>(hyMt.choose("local" to "opus-ja", "hy-mt3" to ""))
        assertEquals(mapOf(OFFLINE to ("hy-mt3" to ""), "local" to ("local" to "opus-ja")), first.last)
        assertEquals("opus-ja", setup.copy(last = first.last).fallbackModel)
        assertEquals(first.last, LastTranslators.parse(LastTranslators.dump(first.last)))
        assertEquals(emptyMap(), LastTranslators.parse("""{"local":["gemini",""]}"""))
        assertEquals(emptyMap(), LastTranslators.parse("""{"local":["hy-mt3",""]}"""))
    }

    @Test
    fun `Hy-MT3 is used when the phone has it and says why when not`() {
        val last = mapOf(OFFLINE to ("local" to "opus-ja"))
        val hyMt = "hy-mt3" to ""
        val ready = setup.copy(helpers = mapOf("hy-mt3" to ""), last = last)
        assertEquals("", ready.unusable(hyMt))
        assertEquals(ResolvedTranslator("hy-mt3", "opus-ja"), ready.resolve(hyMt))
        assertEquals(TranslatorStatus(OFFLINE, "Tencent Hy-MT3-1.8B"), ready.status("g", hyMt))
        val missing = setup.copy(helpers = mapOf("hy-mt3" to NOT_DOWNLOADED), last = last)
        assertEquals(ResolvedTranslator("local", "opus-ja"), missing.resolve(hyMt))
        assertEquals(TranslatorStatus(OFFLINE, "Tencent Hy-MT3-1.8B", "opus-ja", NOT_DOWNLOADED), missing.status("g", hyMt))
        assertEquals(TranslatorChoice.SetUp("hy-mt3", ""), missing.choose("local" to "", hyMt))
    }

    @Test
    fun `the engine never gets a translator that cannot be used`() {
        val s = setup.copy(last = mapOf(OFFLINE to ("local" to "opus-ja")))
        assertEquals(ResolvedTranslator("gemini", "opus-ja"), s.resolve(gemini))
        assertEquals(ResolvedTranslator("local", "opus-vi"), s.resolve("local" to ""))
        assertEquals(ResolvedTranslator("local", "opus-ja"), s.resolve("claude" to ""))
        assertEquals(ResolvedTranslator("local", "opus-ja"), s.resolve("google" to ""))
        assertEquals(ResolvedTranslator("local", "opus-ja"), s.resolve("local" to "opus-ko"))
    }

    @Test
    fun `status before anything ran`() {
        assertEquals(TranslatorStatus(OFFLINE, "opus-vi"), setup.status("g", "local" to ""))
        assertEquals(TranslatorStatus(ONLINE, "Gemini"), setup.status("g", gemini))
        assertEquals(TranslatorStatus(ONLINE, "Claude", "opus-vi", NO_KEY), setup.status("g", "claude" to ""))
        assertEquals(TranslatorStatus(OFFLINE, "opus-ko", "opus-vi", NOT_DOWNLOADED), setup.status("g", "local" to "opus-ko"))
        assertEquals("Tạm dùng ngoại tuyến", setup.status("g", "google" to "").label)
    }

    @Test
    fun `a failure counts for its game and translator only`() {
        val f = TranslatorFailure("g", "Gemini", "opus-vi", "quá thời gian")
        assertEquals("quá thời gian", setup.status("g", gemini, f).reason)
        assertEquals("", setup.status("other", gemini, f).fallback)
        assertEquals("", setup.status("g", "local" to "", f).fallback)
    }

    @Test
    fun `the daily limit is known before anything runs and ends with the day`() {
        val f = TranslatorFailure("g", "Gemini", "opus-vi", DAILY_LIMIT)
        assertEquals(DAILY_LIMIT, setup.copy(limitReached = true).status("g", gemini).reason)
        assertEquals("", setup.status("g", gemini, f).fallback)  // another day
        assertEquals("", setup.copy(limitReached = true).status("g", "local" to "").fallback)
    }

    @Test
    fun `the picker lists one kind, names the choice and says where the text goes`() {
        val off = picker(setup, "local" to "")
        assertEquals(OFFLINE, off.kind)
        assertEquals("opus-vi" to listOf("opus-vi", "opus-ja", "opus-ko"), off.currentLabel to off.rows.map { it.label })
        assertEquals(listOf("opus-vi"), off.rows.filter { it.inUse }.map { it.model })
        val on = picker(setup.copy(models = mapOf("gemini" to "typed")), gemini)
        assertEquals("Gemini · typed", on.currentLabel)
        assertEquals(listOf("Gemini · typed"), on.rows.filter { it.inUse }.map { it.label })
        assertEquals(1, on.rows.count { it.provider == "claude" })  // no key: one row
        assertEquals(on.rows.filter { it.provider == "gemini" }.map { it.model }.distinct().size, on.rows.count { it.provider == "gemini" })
        assertEquals("Chữ trong game được gửi tới Gemini.", on.status.line)
    }

    @Test
    fun `a translator this phone lacks is named and nothing is in use`() {
        val state = picker(setup, "hy-mt" to "")
        assertEquals("Tencent Hy-MT2-1.8B", state.currentLabel)
        assertFalse(state.rows.any { it.inUse })
        assertEquals("Đang dùng opus-vi. Tencent Hy-MT2-1.8B: chỉ có trên Windows.", state.status.note)
    }
}
