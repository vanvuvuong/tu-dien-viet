package vn.offline.tudien

import org.junit.Assert.*
import org.junit.Test
import java.util.Random

class WordNavigatorTest {
    private val lastChoice = object : Random() { override fun nextInt(bound: Int) = bound - 1 }

    @Test fun nextIsOrderedWhileRandomJumpsAndBackRestoresHistory() {
        val nav = WordNavigator(listOf("a", "b", "c", "d", "e"), initial = "b", random = lastChoice)
        assertTrue(nav.next()); assertEquals("c", nav.current)
        assertTrue(nav.jumpRandom()); assertEquals("e", nav.current)
        assertTrue(nav.back()); assertEquals("c", nav.current)
        assertTrue(nav.next()); assertEquals("e", nav.current)
        assertTrue(nav.next()); assertEquals("a", nav.current)
    }

    @Test fun restoreKeepsTheBackAndForwardBranch() {
        val nav = WordNavigator(listOf("a", "b", "c", "d", "e"), initial = "b", random = lastChoice)
        nav.next(); nav.jumpRandom(); nav.back()
        val saved = nav.snapshot()
        val restored = WordNavigator(listOf("a", "b", "c", "d", "e"), saved.history, saved.position)
        assertEquals("c", restored.current)
        assertTrue(restored.next()); assertEquals("e", restored.current)
        assertTrue(restored.back()); assertEquals("c", restored.current)
        assertTrue(restored.back()); assertEquals("b", restored.current)
    }

    @Test fun newRandomJumpAfterBackReplacesTheForwardBranch() {
        val nav = WordNavigator(listOf("a", "b", "c", "d", "e"), initial = "b", random = lastChoice)
        nav.next(); nav.jumpRandom(); nav.back(); nav.back()
        nav.jumpRandom()
        assertEquals(listOf("b", "e"), nav.snapshot().history)
    }

    @Test fun changedDatasetFiltersRemovedWordsWithoutLosingValidHistory() {
        val nav = WordNavigator(listOf("a", "c"), listOf("a", "b", "c"), 2)
        assertEquals("c", nav.current)
        assertTrue(nav.back()); assertEquals("a", nav.current)
        val removedCurrent = WordNavigator(listOf("a", "c"), listOf("a", "b", "c"), 1)
        assertEquals("a", removedCurrent.current)
    }

    @Test fun emptyAndSingleWordDatasetsDoNotLoopOrInventHistory() {
        val empty = WordNavigator(emptyList())
        assertNull(empty.current)
        assertFalse(empty.next()); assertFalse(empty.back()); assertFalse(empty.jumpRandom())
        val single = WordNavigator(listOf("a"), initial = "a")
        assertFalse(single.next()); assertFalse(single.jumpRandom()); assertFalse(single.back())
        assertEquals(listOf("a"), single.snapshot().history)
    }

    @Test fun browsingHistoryIsBoundedAndRandomDoesNotRepeatCurrentWord() {
        val nav = WordNavigator(listOf("a", "b", "c"), initial = "a", random = Random(12))
        repeat(500) {
            val previous = nav.current
            assertTrue(nav.jumpRandom())
            assertNotEquals(previous, nav.current)
        }
        assertEquals(WordNavigator.HISTORY_LIMIT, nav.snapshot().history.size)
        assertTrue(nav.canBack)
    }
}
