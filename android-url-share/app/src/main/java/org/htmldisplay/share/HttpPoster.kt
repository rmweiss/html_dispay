package org.htmldisplay.share

import java.net.HttpURLConnection
import java.net.URL

/** Synchronous HTTP. Call from a worker thread, never Android's UI thread. */
object HttpPoster {
    fun jsonBody(url: String, field: String = "source"): String {
        require(field.matches(Regex("[A-Za-z][A-Za-z0-9_]*"))) { "Invalid JSON field name" }
        return "{\"" + field + "\":\"" + escape(url) + "\"}"
    }

    private fun escape(value: String): String = buildString {
        for (char in value) {
            when (char) {
                '"' -> append("\\\"")
                '\\' -> append("\\\\")
                '\b' -> append("\\b")
                '\u000c' -> append("\\f")
                '\n' -> append("\\n")
                '\r' -> append("\\r")
                '\t' -> append("\\t")
                else -> if (char.code < 32) append("\\u%04x".format(char.code)) else append(char)
            }
        }
    }

    /** HTTP 2xx indicates acceptance, not necessarily actual playback. */
    fun send(endpoint: String, sharedUrl: String): Int {
        require(ShareUrl.validEndpoint(endpoint)) { "Invalid HTTP endpoint" }
        require(ShareUrl.isWebUrl(sharedUrl)) { "Invalid shared URL" }
        val connection = URL(endpoint).openConnection() as HttpURLConnection
        connection.requestMethod = "POST"
        connection.instanceFollowRedirects = false
        connection.connectTimeout = 5000
        connection.readTimeout = 10000
        connection.doOutput = true
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        try {
            connection.outputStream.use {
                it.write(jsonBody(sharedUrl).toByteArray(Charsets.UTF_8))
            }
            return connection.responseCode
        } finally { connection.disconnect() }
    }
}
