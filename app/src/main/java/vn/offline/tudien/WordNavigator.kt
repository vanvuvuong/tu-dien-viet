package vn.offline.tudien

import java.util.Random

/** Ordered next/forward, true back history, and a separate random jump. */
class WordNavigator(
    keys: List<String>,
    restored: List<String> = emptyList(),
    restoredPosition: Int = restored.lastIndex,
    initial: String? = null,
    private val random: Random = Random(),
) {
    data class Snapshot(val history: List<String>, val position: Int)

    private val catalog = keys.distinct()
    private val indices = catalog.withIndex().associate { it.value to it.index }
    private val visits = mutableListOf<String>()
    private var cursor = 0
    val size get() = catalog.size
    val current: String? get() = visits.getOrNull(cursor)
    val catalogPosition: Int get() = indices[current] ?: 0
    val canBack get() = cursor > 0
    val canNext get() = cursor < visits.lastIndex || catalog.size > 1
    val canRandom get() = catalog.size > 1

    init {
        val oldCursor = restoredPosition.coerceIn(-1, maxOf(-1, restored.lastIndex))
        val valid = restored.filter { it in indices }
        if (valid.isNotEmpty()) {
            val selected = (restored.take(oldCursor + 1).count { it in indices } - 1).coerceAtLeast(0)
            val start = (selected - HISTORY_LIMIT + 1).coerceAtLeast(0)
            visits.addAll(valid.drop(start).take(HISTORY_LIMIT))
            cursor = (selected - start).coerceIn(visits.indices)
        } else if (catalog.isNotEmpty()) {
            visits.add(initial?.takeIf { it in indices } ?: catalog[random.nextInt(catalog.size)])
        }
    }

    fun back(): Boolean {
        if (!canBack) return false
        cursor--
        return true
    }

    fun next(): Boolean {
        if (!canNext) return false
        if (cursor < visits.lastIndex) cursor++
        else append(catalog[(catalogPosition + 1) % catalog.size])
        return true
    }

    fun jumpRandom(): Boolean {
        if (!canRandom) return false
        val recent = visits.take(cursor + 1).takeLast(30).toSet()
        val choices = catalog.filter { it != current && it !in recent }
            .ifEmpty { catalog.filter { it != current } }
        append(choices[random.nextInt(choices.size)])
        return true
    }

    private fun append(key: String) {
        while (visits.lastIndex > cursor) visits.removeAt(visits.lastIndex)
        visits.add(key)
        if (visits.size > HISTORY_LIMIT) visits.removeAt(0)
        cursor = visits.lastIndex
    }

    fun snapshot() = Snapshot(visits.toList(), cursor)

    companion object { const val HISTORY_LIMIT = 200 }
}
