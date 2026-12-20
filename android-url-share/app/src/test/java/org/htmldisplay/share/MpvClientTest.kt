package org.htmldisplay.share

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.TimeUnit

class MpvClientTest {
    @Test fun normalizesLegacyEndpoint() {
        assertEquals("http://html-display:8081",
            ServerAddress.normalize("http://html-display:8081/api/player/play"))
        assertEquals("http://html-display:8081",
            ServerAddress.normalize(" http://html-display:8081/ "))
        assertNull(ServerAddress.normalize("http://example.com:8081/other"))
        assertNull(ServerAddress.normalize("http://example.com:8081/?foo=bar"))
        assertNull(ServerAddress.normalize("file:///etc/passwd"))
    }

    @Test fun readsStatusIncludingOptionalBuffering() {
        val server = MockWebServer()
        server.enqueue(MockResponse().setBody("""
            {"state":"buffering","source":"https://youtu.be/abc",
             "position":13.5,"duration":120.0,"buffer_percent":47,
             "buffer_seconds":null}
        """.trimIndent()))
        server.start()
        try {
            val status = MpvClient(server.url("/").toString().trimEnd('/')).status()
            assertEquals("buffering", status.state)
            assertEquals("https://youtu.be/abc", status.source)
            assertEquals(13.5, status.position, 0.0001)
            assertEquals(120.0, status.duration, 0.0001)
            assertEquals(47.0, status.bufferPercent!!, 0.0001)
            assertNull(status.bufferSeconds)
            assertTrue(status.canSeek)
            assertEquals("/api/player", server.takeRequest(2, TimeUnit.SECONDS)!!.path)
        } finally {
            server.shutdown()
        }
    }

    @Test fun sendsPauseResumeStopAndSeek() {
        val server = MockWebServer()
        repeat(4) { server.enqueue(MockResponse().setBody("""{"state":"playing"}""")) }
        server.start()
        try {
            val client = MpvClient(server.url("/").toString().trimEnd('/'))
            client.pause()
            client.resume()
            client.stop()
            client.seek(42.25)
            val paths = (1..4).map {
                val request = server.takeRequest(2, TimeUnit.SECONDS)!!
                assertEquals("POST", request.method)
                if (it == 4) {
                    assertEquals("application/json; charset=utf-8", request.getHeader("Content-Type"))
                    assertEquals("""{"position":42.25}""", request.body.readUtf8())
                }
                request.path
            }
            assertEquals(listOf("/api/player/pause", "/api/player/resume",
                "/api/player/stop", "/api/player/seek"), paths)
        } finally {
            server.shutdown()
        }
    }

    @Test fun playsPastedUrlAndRejectsInvalidInput() {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(200).setBody("""{"state":"starting"}"""))
        server.start()
        try {
            val client = MpvClient(server.url("/").toString().trimEnd('/'))
            val url = "https://www.youtube.com/watch?v=abc123&list=xyz"
            client.play(url)
            val request = server.takeRequest(2, TimeUnit.SECONDS)!!
            assertEquals("POST", request.method)
            assertEquals("/api/player/play", request.path)
            assertEquals("application/json; charset=utf-8", request.getHeader("Content-Type"))
            assertEquals("""{"source":"https://www.youtube.com/watch?v=abc123&list=xyz"}""",
                request.body.readUtf8())
            assertTrue(runCatching { client.play("file:///etc/passwd") }.isFailure)
            assertEquals(1, server.requestCount)
        } finally {
            server.shutdown()
        }
    }

    @Test fun exposesHttpError() {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(409)
            .setBody("""{"error":"player is already active"}"""))
        server.start()
        try {
            val message = runCatching {
                MpvClient(server.url("/").toString().trimEnd('/')).pause()
            }.exceptionOrNull()?.message
            assertTrue(message.orEmpty().contains("HTTP 409"))
            assertTrue(message.orEmpty().contains("player is already active"))
        } finally {
            server.shutdown()
        }
    }
}
