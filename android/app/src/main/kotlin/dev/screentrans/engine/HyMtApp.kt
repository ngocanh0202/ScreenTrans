package dev.screentrans.engine

import android.app.ActivityManager
import android.content.Context
import android.os.Build
import dev.screentrans.core.model.HyMt
import dev.screentrans.core.model.LlamaServer
import dev.screentrans.core.model.ModelStore
import java.io.File
import java.io.IOException

/**
 * Hy-MT3 on this phone (rules: core/model/HyMt.kt). llama.cpp's server is packed as a native library (gradle/llama.gradle.kts):
 * Android runs a program only from there.
 */
object HyMtApp {
    private const val THREADS = 4

    private fun server(context: Context) = File(context.applicationInfo.nativeLibraryDir, "libllama-server.so")

    /** Apart from the Marian models, and in no backup (res/xml/backup_rules.xml). */
    fun store(context: Context) = ModelStore(File(context.filesDir, "providers"), ModelStore::httpResume, File::getUsableSpace)

    /** Why it never runs on this phone, "" when it does. */
    fun unsupported(context: Context): String {
        return HyMt.unsupported(Build.SUPPORTED_ABIS.toList(), memory(context).totalMem, server(context).isFile)
    }

    private fun memory(context: Context) =
        ActivityManager.MemoryInfo().also { context.getSystemService(ActivityManager::class.java).getMemoryInfo(it) }

    /** Starts nothing yet; null where it cannot run. */
    fun helper(context: Context): LlamaServer? {
        if (unsupported(context).isNotEmpty()) return null
        val app = context.applicationContext
        return LlamaServer({ port, key ->
            val model = store(app).dirFor(HyMt.PROVIDER)?.let { File(it, HyMt.FILE) } ?: throw IOException("not downloaded")
            val server = server(app)
            ProcessBuilder(server.path, "--host", "127.0.0.1", "--port", "$port", "--model", model.path, "--threads", "$THREADS",
                "--ctx-size", "2048", "--parallel", "1", "--no-webui", "--offline")
                .directory(app.cacheDir)
                .redirectErrorStream(true)
                .redirectOutput(File("/dev/null"))  // it would hold game text, and a full pipe stops the server
                .apply {
                    environment()["LD_LIBRARY_PATH"] = server.parent
                    environment()["LLAMA_API_KEY"] = key  // not in the arguments, which other programs may read
                }
                .start()
        }, lowMemory = { memory(app).lowMemory })
    }
}
