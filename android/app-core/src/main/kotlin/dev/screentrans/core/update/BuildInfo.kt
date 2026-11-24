package dev.screentrans.core.update

import com.google.gson.JsonParser

/** The build's identity for nightly update checks (asset build_info.json, CI-stamped). */
data class BuildInfo(val sha: String, val build: Int, val signed: Boolean)

/** Parse the CI stamp; anything missing/broken means a local dev build (no update check). */
fun parseBuildInfo(json: String?): BuildInfo = try {
    val o = JsonParser.parseString(json).asJsonObject
    BuildInfo(o["sha"].asString, o["build"].asInt, o["signed"].asBoolean)
} catch (e: Exception) {
    BuildInfo("dev", 0, false)
}
