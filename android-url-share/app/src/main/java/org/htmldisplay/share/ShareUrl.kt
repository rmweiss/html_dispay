package org.htmldisplay.share

import java.net.URI

/** Extract a web URL from Android's shared text. No YouTube knowledge. */
object ShareUrl {
    private val link = Regex("""https?://[^\s<>"']+""", RegexOption.IGNORE_CASE)
    fun extract(text: String?): String? {
        if (text.isNullOrBlank()) return null
        return link.findAll(text).map { it.value.trimEnd('.', ',', ';', ')', ']', '}', '!') }
            .firstOrNull { isWebUrl(it) }
    }
    fun isWebUrl(value: String): Boolean = try {
        val uri = URI(value)
        (uri.scheme.equals("http", true) || uri.scheme.equals("https", true)) &&
            !uri.host.isNullOrBlank() && uri.userInfo == null
    } catch (_: Exception) { false }
    fun validEndpoint(value: String): Boolean = try {
        val uri = URI(value)
        isWebUrl(value) && uri.fragment == null && !uri.rawPath.isNullOrBlank()
    } catch (_: Exception) { false }
}
