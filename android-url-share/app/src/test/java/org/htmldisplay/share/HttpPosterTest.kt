package org.htmldisplay.share

import com.sun.net.httpserver.HttpServer
import java.net.InetSocketAddress
import java.util.concurrent.atomic.AtomicReference
import org.junit.Assert.*
import org.junit.Test

class HttpPosterTest {
    @Test fun postsJsonToEndpoint() {
        val method = AtomicReference<String>()
        val contentType = AtomicReference<String>()
        val body = AtomicReference<String>()
        val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.createContext("/play") { exchange ->
            method.set(exchange.requestMethod)
            contentType.set(exchange.requestHeaders.getFirst("Content-Type"))
            body.set(exchange.requestBody.bufferedReader().readText())
            exchange.sendResponseHeaders(204, -1)
            exchange.close()
        }
        server.start()
        try {
            val endpoint = "http://127.0.0.1:" + server.address.port + "/play"
            assertEquals(204, HttpPoster.send(endpoint, "https://youtu.be/abc123?a=1&b=2"))
            assertEquals("POST", method.get())
            assertTrue(contentType.get().startsWith("application/json"))
            assertEquals("{\"url\":\"https://youtu.be/abc123?a=1&b=2\"}", body.get())
        } finally { server.stop(0) }
    }

    @Test fun returnsErrorStatus() {
        val server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.createContext("/reject") { exchange ->
            exchange.sendResponseHeaders(422, -1)
            exchange.close()
        }
        server.start()
        try {
            val endpoint = "http://127.0.0.1:" + server.address.port + "/reject"
            assertEquals(422, HttpPoster.send(endpoint, "https://youtube.com/watch?v=test"))
        } finally { server.stop(0) }
    }

    @Test fun escapesJson() {
        assertEquals("{\"url\":\"a\\\"b\\\\c\\n\"}", HttpPoster.jsonBody("a\"b\\c\n"))
    }
}
