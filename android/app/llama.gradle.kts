import java.net.URI
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest

// llama.cpp's own Android build, which runs Hy-MT3 in a process of its own (the same release as the Windows app,
// windows/app/translate/assets.py). Never in git: downloaded here, checked, and packed as native libraries.
val llamaRelease = "b12359"
val llamaSha256 = "a2a0a953dfd671c3067f3979b62ce07fc875363a014e16612fee64ff9a044d7b"
val llamaLibraries = listOf("libllama-server-impl.so", "libllama-common.so", "libmtmd.so", "libllama.so", "libggml.so", "libggml-base.so")

/**
 * Without debug symbols, 30 MB instead of 200: everything the program loads stays byte for byte; the sections that are not
 * loaded become empty ones, because Android wants the section table with its numbers unchanged.
 */
fun stripped(elf: ByteArray): ByteArray {
    val b = ByteBuffer.wrap(elf).order(ByteOrder.LITTLE_ENDIAN)
    check(b.getInt(0) == 0x464c457f && elf[4].toInt() == 2) { "not a 64-bit ELF file" }
    val programs = b.getLong(32).toInt()
    val sections = b.getLong(40).toInt()
    val sectionCount = b.getShort(60).toInt()
    val names = sections + 64 * b.getShort(62).toInt()
    val loaded = (0 until b.getShort(56).toInt()).maxOf { i -> (b.getLong(programs + 56 * i + 8) + b.getLong(programs + 56 * i + 32)).toInt() }
    val nameBytes = elf.copyOfRange(b.getLong(names + 24).toInt(), (b.getLong(names + 24) + b.getLong(names + 32)).toInt())
    val table = (loaded + nameBytes.size + 7) / 8 * 8
    val out = ByteBuffer.wrap(elf.copyOf(loaded).copyOf(table + 64 * sectionCount)).order(ByteOrder.LITTLE_ENDIAN)
    nameBytes.copyInto(out.array(), loaded)
    for (i in 0 until sectionCount) {
        val from = sections + 64 * i
        val to = table + 64 * i
        val kept = b.getLong(from + 8) and 2L != 0L  // SHF_ALLOC
        if (kept || from == names) elf.copyInto(out.array(), to, from, from + 64)  // the others stay zero: SHT_NULL
        if (from == names) out.putLong(to + 24, loaded.toLong())
    }
    out.putLong(40, table.toLong())
    return out.array()
}

val fetchLlama by tasks.registering {
    val archive = layout.buildDirectory.file("llama/llama-$llamaRelease-bin-android-arm64.tar.gz").get().asFile
    val out = layout.buildDirectory.dir("generated/llamaLibs/arm64-v8a").get().asFile
    val offline = gradle.startParameter.isOffline
    inputs.property("sha256", llamaSha256)
    inputs.property("libraries", llamaLibraries)
    outputs.dir(out)
    outputs.upToDateWhen { File(out, "libllama-server.so").isFile }
    doLast {
        out.deleteRecursively()
        out.mkdirs()
        fun sha256(f: File) = MessageDigest.getInstance("SHA-256").digest(f.readBytes()).joinToString("") { "%02x".format(it) }
        if (!archive.isFile || sha256(archive) != llamaSha256) {
            try {
                if (offline) throw java.io.IOException("Gradle runs offline")
                archive.parentFile.mkdirs()
                val c = URI("https://github.com/ggml-org/llama.cpp/releases/download/$llamaRelease/${archive.name}").toURL().openConnection()
                c.connectTimeout = 30_000
                c.readTimeout = 60_000
                c.getInputStream().use { input -> archive.outputStream().use { input.copyTo(it) } }
            } catch (e: java.io.IOException) {
                archive.delete()
                logger.warn("w: llama.cpp was not downloaded (${e.message}): this APK says that the phone cannot run Hy-MT3.")
                return@doLast
            }
            if (sha256(archive) != llamaSha256) {
                archive.delete()
                throw GradleException("${archive.name}: SHA-256 does not match")
            }
        }
        val wanted = llamaLibraries + "llama-server"
        val found = mutableSetOf<String>()
        tarTree(resources.gzip(archive)).visit {
            if (!isDirectory && (name in wanted || name.startsWith("libggml-cpu-android_") && name.endsWith(".so"))) {
                found += name
                File(out, if (name == "llama-server") "libllama-server.so" else name).writeBytes(stripped(file.readBytes()))
            }
        }
        check(found.containsAll(wanted) && found.size > wanted.size) { "llama.cpp $llamaRelease lacks ${wanted - found}" }
    }
}
