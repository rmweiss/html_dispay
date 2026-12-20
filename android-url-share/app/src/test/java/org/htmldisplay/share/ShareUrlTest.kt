package org.htmldisplay.share
import org.junit.Assert.*
import org.junit.Test

class ShareUrlTest {
 @Test fun youtubeWatchLink() {
  assertEquals("https://www.youtube.com/watch?v=abc123&t=4",
   ShareUrl.extract("Look: https://www.youtube.com/watch?v=abc123&t=4"))
 }
 @Test fun youtubeShortLink() {
  assertEquals("https://youtu.be/abc123", ShareUrl.extract("https://youtu.be/abc123"))
 }
 @Test fun punctuation() {
  assertEquals("https://example.org/page", ShareUrl.extract("(https://example.org/page)."))
 }
 @Test fun invalidLinks() {
  assertNull(ShareUrl.extract(null))
  assertNull(ShareUrl.extract("javascript:alert(1)"))
  assertNull(ShareUrl.extract("ftp://example.org/file"))
  assertNull(ShareUrl.extract("https://user:pass@example.org/video"))
 }
 @Test fun endpointValidation() {
  assertTrue(ShareUrl.validEndpoint("http://html-display:8081/api/play"))
  assertTrue(ShareUrl.validEndpoint("http://192.168.1.12:8080/api/display/url"))
  assertFalse(ShareUrl.validEndpoint("http://html-display"))
  assertFalse(ShareUrl.validEndpoint("https://example.org/send#fragment"))
 }
}
