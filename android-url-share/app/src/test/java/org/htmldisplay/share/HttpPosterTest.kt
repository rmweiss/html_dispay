package org.htmldisplay.share

import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.*
import org.junit.Test
import java.util.concurrent.TimeUnit

/**
 * MockWebServer is a test-only local HTTP server.
 * It lets these JVM tests inspect the real POST without Android or MPV.
 */
class HttpPosterTest {
    @Test fun postsJsonToEndpoint() {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(204))
        server.start()
        try {
            val endpoint = server.url("/play").toString()
            assertEquals(204, HttpPoster.send(endpoint, "https://youtu.be/abc123?a=1&b=2"))

            val request = server.takeRequest(2, TimeUnit.SECONDS)
            assertNotNull("Expected an HTTP POST", request)
            assertEquals("POST", request!!.method)
            assertEquals("/play", request.path)
            assertTrue(request.getHeader("Content-Type")!!.startsWith("application/json"))
            assertEquals("{\"source\":\"https://youtu.be/abc123?a=1&b=2\"}", request.body.readUtf8())
        } finally {
            server.shutdown()
        }
    }

    @Test fun returnsErrorStatus() {
        val server = MockWebServer()
        server.enqueue(MockResponse().setResponseCode(422))
        server.start()
        try {
            assertEquals(422, HttpPoster.send(
                server.url("/reject").toString(), "https://youtube.com/watch?v=test"
            ))
        } finally {
            server.shutdown()
        }
    }

    @Test fun supportsOtherPayloadFieldNames() {
        assertEquals("{\"url\":\"https://example.com\"}",
            HttpPoster.jsonBody("https://example.com", "url"))
    }

    @Test fun escapesJson() {
        assertEquals("{\"source\":\"a\\\"b\\\\c\\n\"}", HttpPoster.jsonBody("a\"b\\c\n"))
    }
}
