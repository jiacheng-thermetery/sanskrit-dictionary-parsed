package org.sktwords.app

import org.junit.Assert.assertEquals
import org.junit.Test

class JsTextTest {
    @Test
    fun plainAsciiExceptWhatCouldEndTheString() {
        assertEquals("\"\"", jsString(""))
        assertEquals("\"a'b\"", jsString("a'b"))
        assertEquals("\"\\\"\\\\n\\u003c/script>\"", jsString("\"\\n</script>"))
        assertEquals("\"\\u000a\\u2028\\u2029\\u0000\\u007f\"", jsString("\n\u2028\u2029\u0000\u007f"))
        assertEquals("\"\\u0930\\u0101\\ud83d\\ude00\\ud83d\"", jsString("र\u0101\uD83D\uDE00\uD83D"))
    }

    @Test
    fun sharedTextLosesTheAddressOfThePage() {
        assertEquals("\"dharmakṣetre\"", sharedText("\"dharmakṣetre\"\n https://example.org/a#:~:text=dharma"))
        assertEquals("rāmaḥ", sharedText("  rāmaḥ\n"))
        assertEquals("https://example.org", sharedText("https://example.org "))
        assertEquals("", sharedText(" \n"))
    }
}
