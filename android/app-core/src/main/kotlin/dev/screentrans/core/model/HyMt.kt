package dev.screentrans.core.model

/** Hy-MT3 on this phone (docs/superpowers/specs/2026-12-30-hy-mt3-design.md): downloaded when asked for, one-shot only. */
object HyMt {
    const val PROVIDER = "hy-mt3"
    /** Names its translations, as on Windows. */
    const val MODEL_ID = "hy-mt3-1.8b-q4_k_m"
    const val FILE = "Hy-MT3-1.8B-Q4_K_M.gguf"
    /** As its model card says; the text comes after it. */
    const val PROMPT = "Translate the following text into Vietnamese. Note that you should only output the translated result " +
        "without any additional explanation:\n\n"

    /** A phone sold with 6 GB reports a little less. */
    private const val MIN_RAM = 5_200_000_000

    val model = ManifestModel(PROVIDER, "bae6e591", providerName(PROVIDER), listOf(ManifestFile(FILE,
        "https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/main/$FILE",
        "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942", 1_348_432_160)))

    /** Why this phone cannot run it, "" when it can. [hasRuntime]: the APK was built with llama.cpp. */
    fun unsupported(abis: List<String>, totalRam: Long, hasRuntime: Boolean): String = when {
        !hasRuntime || "arm64-v8a" !in abis -> "Máy này không chạy được Hy-MT3"
        totalRam < MIN_RAM -> "Máy này cần ít nhất 6 GB RAM"
        else -> ""
    }

    /** Why it cannot translate now, "" when it can; [unsupported] as above, [installed]: its file is here. */
    fun unusable(unsupported: String, installed: Boolean): String = unsupported.ifEmpty { if (installed) "" else NOT_DOWNLOADED }

    /** Its row on the Model page, beside those of the Marian models; [started]: a download of it broke off. */
    fun row(installed: Boolean, started: Boolean) = ModelRow(PROVIDER, model.label.orEmpty(), if (installed) "installed" else "missing",
        version = null, latest = null, download = if (installed) 0 else model.files.sumOf { it.size },
        deletable = installed || started, active = false)

    /** [fallback]: the Marian model Live uses in its place. */
    fun liveNote(fallback: String) = "Live dùng $fallback, vì Hy-MT3 chưa đủ nhanh cho Live trên điện thoại."
}
