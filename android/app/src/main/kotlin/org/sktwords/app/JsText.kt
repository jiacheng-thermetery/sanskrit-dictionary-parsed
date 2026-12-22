package org.sktwords.app

/**
 * [text] as a JavaScript string literal, quotes included. Everything but plain ASCII is
 * escaped, so that no character (quotes, backslashes, U+2028, half a surrogate pair)
 * can end the literal or be changed on the way.
 */
internal fun jsString(text: String): String = buildString(text.length + text.length / 8 + 2) {
    append('"')
    for (c in text) {
        when {
            c == '"' || c == '\\' -> append('\\').append(c)
            c in ' '..'~' && c != '<' -> append(c)
            else -> append("\\u").append(c.code.toString(16).padStart(4, '0'))
        }
    }
    append('"')
}

private val LINK = Regex("""https?://\S+""")

/** What to analyse of a text sent by another app: browsers add the address of the page. */
internal fun sharedText(raw: String): String {
    val text = raw.replace(LINK, " ").trim()
    return text.ifEmpty { raw.trim() }.take(MAX_SHARED)
}

/** Far more than the engine takes at once (it says so itself), and no burden for the page. */
private const val MAX_SHARED = 20_000
