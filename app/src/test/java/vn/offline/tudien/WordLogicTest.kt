package vn.offline.tudien

import org.junit.Assert.*
import org.junit.Test
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.Random
import java.util.TimeZone

class WordLogicTest {
    @Test fun alphabetKeepsVietnameseLettersDistinct() {
        assertEquals(33, WordLogic.alphabet.size)
        assertEquals(33, WordLogic.alphabet.toSet().size)
        for (letter in listOf("A", "Ă", "Â", "D", "Đ", "O", "Ô", "Ơ", "U", "Ư")) {
            assertTrue(letter in WordLogic.alphabet)
        }
        assertNotEquals(WordLogic.normalized("a"), WordLogic.normalized("ă"))
        assertTrue("á" in WordLogic.indexPrefixes("A"))
        assertFalse("ắ" in WordLogic.indexPrefixes("A"))
        assertTrue("ắ" in WordLogic.indexPrefixes("Ă"))
        assertTrue("ậ" in WordLogic.indexPrefixes("Â"))
        assertTrue("ợ" in WordLogic.indexPrefixes("Ơ"))
        assertTrue("ự" in WordLogic.indexPrefixes("Ư"))
        assertEquals(listOf("đ"), WordLogic.indexPrefixes("Đ"))
    }

    @Test fun speechIsChunkedWithoutDroppingWordsOrSplittingSurrogates() {
        val original = List(150) { "ngôn ngữ tiếng Việt" }.joinToString(" ")
        val chunks = WordLogic.speechChunks(original, 100)
        assertTrue(chunks.all { it.length <= 100 && it.isNotBlank() })
        assertEquals(original, chunks.joinToString(" "))
        assertEquals(emptyList<String>(), WordLogic.speechChunks("  "))
        val emoji = "a".repeat(9) + "\uD83D\uDE00" + "b".repeat(5)
        val pieces = WordLogic.speechChunks(emoji, 10)
        assertEquals(emoji, pieces.joinToString(""))
        assertTrue(pieces.none { Character.isHighSurrogate(it.last()) })
    }

    @Test fun vietnameseSearchNormalizesCombiningMarksAndCrossedD() {
        assertEquals("dien thoai", WordLogic.folded("  ĐIỆN\u00a0thoại "))
        assertEquals("hòa bình", WordLogic.normalized("hòa bình"))
        assertEquals("ngon ngu", WordLogic.folded("Ngôn Ngữ"))
    }

    @Test fun ftsInputIsTokenizedInsteadOfExecutingUserSyntax() {
        assertEquals("\"dien*\" AND \"thoai*\"", WordLogic.ftsQuery("ĐIỆN / thoại\"*"))
        assertEquals("", WordLogic.ftsQuery("\"* - ()"))
    }

    @Test fun shuffledDeckCanBeRestoredAndDoesNotRepeatWithinARound() {
        val keys = listOf("an", "ám", "am", "án", "an")
        val first = WordLogic.shuffled(keys, 123L)
        assertEquals(keys.toSet(), first.toSet())
        assertEquals(keys.toSet().size, first.size)
        assertEquals(first, WordLogic.shuffled(keys.reversed(), 123L))
        assertEquals(first[2], WordLogic.shuffled(keys, 123L)[2])
        assertNotEquals(first[0], WordLogic.shuffled(keys, 123L, first[0])[0])
    }

    @Test fun dailyWordAvoidsRecentWordsAndHandlesTinyOrEmptyDatasets() {
        assertEquals("c", WordLogic.dailyCandidate(listOf("a", "b", "c"), setOf("a", "b"), Random(1)))
        assertEquals("a", WordLogic.dailyCandidate(listOf("a"), setOf("a"), Random(1)))
        assertNull(WordLogic.dailyCandidate(emptyList(), emptySet(), Random(1)))
    }

    @Test fun dailyBoundaryUsesThePhonesTimezone() {
        val utc = TimeZone.getTimeZone("UTC")
        val date = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.ROOT).apply { timeZone = utc }
            .parse("2026-11-19 18:00")!!
        assertEquals("2026-11-19", WordLogic.dayKey(date, utc))
        assertEquals("2026-11-20", WordLogic.dayKey(date, TimeZone.getTimeZone("Asia/Ho_Chi_Minh")))
    }
}
