package dev.screentrans.core.llm

/**
 * Which online translators have a saved key that can be read. Knows only the encrypted text it was asked about, never a
 * key. Any thread.
 */
class KeyPresence {
    private val readable = HashMap<String, String>()

    /** [stored]: the encrypted key, null when there is none. [opens]: can it be decrypted? Asked once for each text. */
    fun has(engine: String, stored: String?, opens: () -> Boolean): Boolean {
        if (stored == null) return false
        synchronized(readable) { if (readable[engine] == stored) return true }
        if (!opens()) return false
        synchronized(readable) { readable[engine] = stored }
        return true
    }

    /** It could not be decrypted when it was needed. */
    fun failed(engine: String) {
        synchronized(readable) { readable.remove(engine) }
    }
}
