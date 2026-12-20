package org.htmldisplay.share

import java.net.URI

/** Accept a server base address or migrate the legacy full play endpoint. */
object ServerAddress {
    fun normalize(value: String): String? = try {
        val uri = URI(value.trim())
        if (uri.scheme?.lowercase() !in setOf("http", "https") ||
            uri.host.isNullOrBlank() || uri.userInfo != null ||
            uri.rawQuery != null || uri.rawFragment != null ||
            uri.port !in -1..65535 || uri.port == 0 ||
            uri.rawPath !in setOf("", "/", "/api/player/play")) {
            null
        } else {
            URI(uri.scheme.lowercase(), null, uri.host, uri.port, null, null, null).toASCIIString()
        }
    } catch (_: Exception) {
        null
    }
}
