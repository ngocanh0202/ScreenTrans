package dev.screentrans.core

import java.io.File
import java.io.FileOutputStream
import java.nio.file.Files
import java.nio.file.StandardCopyOption

/**
 * [file] holds [data] now, or on an exception what it held before: also when the app is killed meanwhile, and nobody who
 * reads it finds it missing or half written.
 */
internal fun replaceFile(file: File, data: ByteArray, move: (File, File) -> Unit = ::moveOver) {
    val tmp = File(file.path + ".tmp")
    Files.createDirectories(file.parentFile.toPath())
    try {
        FileOutputStream(tmp).use {
            it.write(data)
            it.fd.sync()  // the old file goes away next: the new one must really be on the disk
        }
        move(tmp, file)
    } catch (e: Exception) {
        tmp.delete()
        throw e
    }
}

/** The JSON file of a game in [folder]. The id can come from a file somebody else made: it never leads to another folder. */
internal fun gameFile(folder: File, id: String) =
    File(folder, id.map { if (it.isLetterOrDigit() || it in "._-") it else '_' }.joinToString("") + ".json")

/** In one step: without ATOMIC_MOVE the old file may be removed first. */
internal fun moveOver(from: File, to: File) {
    Files.move(from.toPath(), to.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
}
