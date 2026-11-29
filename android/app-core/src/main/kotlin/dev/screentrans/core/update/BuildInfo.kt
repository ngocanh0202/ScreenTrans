package dev.screentrans.core.update

import com.google.gson.JsonParser

/** Build identity recorded by CI in build_info.json. */
data class BuildInfo(val sha: String, val build: Int, val signed: Boolean, val version: String = "dev")

/** Parse the CI stamp; anything missing/broken means a local dev build (no update check). */
fun parseBuildInfo(json: String?): BuildInfo = try {
    val o = JsonParser.parseString(json).asJsonObject
    BuildInfo(o["sha"].asString, o["build"].asInt, o["signed"].asBoolean, o["version"]?.asString ?: "dev")
} catch (e: Exception) {
    BuildInfo("dev", 0, false)
}
