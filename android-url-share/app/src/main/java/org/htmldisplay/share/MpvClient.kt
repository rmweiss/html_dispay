package org.htmldisplay.share

import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject

/** REST client for the independent MPV controller on port 8081. Blocking: use a worker thread. */
class MpvClient(private val baseUrl: String) {
    init { require(ServerAddress.normalize(baseUrl) == baseUrl) { "Invalid MPV server address" } }

    data class Status(
        val state: String,
        val source: String,
        val position: Double,
        val duration: Double,
        val bufferPercent: Double?,
        val bufferSeconds: Double?,
        val error: String
    ) {
        val active get() = state in setOf("starting", "playing", "paused", "buffering", "stopping")
        val canSeek get() = state in setOf("playing", "paused", "buffering") && duration.isFinite() && duration > 0 && duration <= 86400
    }

    fun status(): Status {
        val json = JSONObject(request("GET", "/api/player"))
        return Status(
            state = json.optString("state", "unknown"),
            source = json.optString("source", ""),
            position = json.optDouble("position", 0.0).finiteOrZero(),
            duration = json.optDouble("duration", 0.0).finiteOrZero(),
            bufferPercent = json.optionalNumber("buffer_percent"),
            bufferSeconds = json.optionalNumber("buffer_seconds"),
            error = json.optString("error", "")
        )
    }

    fun play(source: String) {
        require(ShareUrl.isWebUrl(source)) { "Enter a valid HTTP(S) video URL" }
        command("/api/player/play", JSONObject().put("source", source).toString())
    }

    fun pause() = command("/api/player/pause")
    fun resume() = command("/api/player/resume")
    fun stop() = command("/api/player/stop")
    fun seek(seconds: Double) {
        require(seconds.isFinite() && seconds >= 0 && seconds <= 86400) { "Invalid seek position" }
        command("/api/player/seek", JSONObject().put("position", seconds).toString())
    }

    private fun command(path: String, body: String? = null) {
        request("POST", path, body)
    }

    private fun request(method: String, path: String, body: String? = null): String {
        val conn = URL(baseUrl + path).openConnection() as HttpURLConnection
        conn.requestMethod = method
        conn.connectTimeout = 5000
        conn.readTimeout = 10000
        conn.instanceFollowRedirects = false
        conn.setRequestProperty("Accept", "application/json")
        try {
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                conn.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            }
            val code = conn.responseCode
            val response = (if (code in 200..299) conn.inputStream else conn.errorStream)
                ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val message = runCatching { JSONObject(response).optString("error") }
                    .getOrNull()?.takeIf { it.isNotBlank() } ?: response.take(180)
                throw IllegalStateException("HTTP $code: $message")
            }
            return response
        } finally {
            conn.disconnect()
        }
    }

    private fun Double.finiteOrZero() = if (isFinite() && this >= 0) this else 0.0

    private fun JSONObject.optionalNumber(key: String): Double? {
        if (isNull(key)) return null
        val number = optDouble(key, Double.NaN)
        return number.takeIf { it.isFinite() && it >= 0 }
    }
}
