package vn.offline.tudien

/** Prevents an old engine callback from reviving or finishing a newer reading. */
class SpeechSession {
    enum class Part { WORD, DEFINITION }
    data class Ticket(val generation: Long, val key: String, val part: Part)

    private var generation = 0L
    var current: Ticket? = null
        private set

    fun begin(key: String, part: Part): Ticket = Ticket(++generation, key, part).also { current = it }
    fun cancel() { generation++; current = null }
    fun isCurrent(ticket: Ticket) = current == ticket
    fun matches(key: String, part: Part) = current?.let { it.key == key && it.part == part } == true
    fun complete(expected: Long): Boolean {
        if (current?.generation != expected) return false
        current = null
        return true
    }
}
