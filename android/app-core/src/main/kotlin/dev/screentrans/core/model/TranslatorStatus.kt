package dev.screentrans.core.model

import dev.screentrans.core.llm.NAMES

const val OFFLINE = "offline"
const val ONLINE = "online"

private val ON_DEVICE = setOf("local", "firefox", "hy-mt", "hy-mt3")

/** What the user reads for each translator but the Marian models, those only Windows has too (a profile may name one). */
private val PROVIDER_NAMES = NAMES +
    mapOf("firefox" to "Firefox Translations", "google" to "Google Dịch", "hy-mt" to "Tencent Hy-MT2-1.8B",
        "hy-mt3" to "Tencent Hy-MT3-1.8B")

/** [OFFLINE]: the text stays on this phone; [ONLINE]: it is sent to that provider (or Custom server). */
fun translatorKind(provider: String): String = if (provider in ON_DEVICE) OFFLINE else ONLINE

fun providerName(provider: String): String = PROVIDER_NAMES[provider] ?: provider

/** Why a translator cannot be used. With the first five nothing is sent; with any other the next sentence is tried again. */
const val NO_KEY = "chưa có khóa API"
const val NO_ADDRESS = "chưa có địa chỉ server"
const val WRONG_KEY = "sai khóa API"
const val DAILY_LIMIT = "đã tới giới hạn hôm nay"
const val CANNOT_START = "không bật được"
const val LIMIT_TOO_SMALL = "phần còn lại của giới hạn hôm nay không đủ"
const val NOT_DOWNLOADED = "chưa tải xong"
const val CANNOT_LOAD = "không nạp được"
const val WINDOWS_ONLY = "chỉ có trên Windows"
private val NOT_SENT = setOf(NO_KEY, NO_ADDRESS, WRONG_KEY, DAILY_LIMIT, CANNOT_START)

/** Where the game's text goes: on the phone by the user's own choice; not sent for now; sent, though the last try failed; sent. */
enum class Sending { ON_DEVICE, STOPPED, TRYING, SENT }

/**
 * What the game chose and what really translates (port of TranslatorStatus in windows/app/translate/providers.py; rules:
 * shared/fixtures/translator_catalog/status.json).
 */
data class TranslatorStatus(
    /** Of the chosen translator. */
    val kind: String,
    /** The chosen translator: the provider when online, else the model. */
    val name: String,
    /** The on-device model working in its place; "": the chosen one works. */
    val fallback: String = "",
    /** Why: always one of our own fixed texts. */
    val reason: String = "",
) {
    /** The chosen translator is online, but nothing is sent now. */
    val stopped: Boolean get() = kind == ONLINE && fallback.isNotEmpty() && reason in NOT_SENT

    /** Decides the icon, the same one wherever the app says where the text goes. */
    val sending: Sending
        get() = when {
            kind == OFFLINE -> Sending.ON_DEVICE
            stopped -> Sending.STOPPED
            fallback.isNotEmpty() -> Sending.TRYING
            else -> Sending.SENT
        }

    val label: String
        get() = when {
            kind == OFFLINE -> "Ngoại tuyến"
            fallback.isNotEmpty() -> "Tạm dùng ngoại tuyến"
            else -> "Trực tuyến · $name"
        }

    /** Where the game's text goes at this moment. */
    val line: String
        get() = when {
            kind == OFFLINE -> "Dịch ngay trên máy, chữ không gửi đi đâu."
            fallback.isEmpty() -> "Chữ trong game được gửi tới $name."
            stopped -> "Hiện chưa gửi: $reason."
            else -> "App vẫn thử gửi chữ tới $name ở câu sau; lỗi thì dịch trên máy."
        }

    /** The small line of the label, "" while the chosen translator works. */
    val note: String
        get() = when {
            fallback.isEmpty() -> ""
            stopped -> "Đang dùng $fallback thay cho $name. $line"
            kind == OFFLINE -> "Đang dùng $fallback. $name: $reason."
            else -> "Đang dùng $fallback. $name: $reason. $line"
        }

    /** The label and its note for a screen reader. */
    val spoken: String get() = listOf("Bộ dịch: $label.", note).filter { it.isNotEmpty() }.joinToString(" ")
}
