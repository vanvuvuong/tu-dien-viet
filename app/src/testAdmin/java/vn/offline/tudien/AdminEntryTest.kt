package vn.offline.tudien

import org.junit.Assert.*
import org.junit.Test

class AdminEntryTest {
    @Test fun splitCreatesIndependentEntryAndKeepsAllNumberedSenses() {
        val old = AdminEntry("a", "cậu", "d. Người thân.\n\ncây d. 1 Thực vật. 2 Đơn vị. 3 Gỗ. 4 Người giỏi. 5 Cây số. 6 Lạng vàng.", 144, "Sách", eligible = true)
        val (parent, child) = old.split(old.body.indexOf("cây"), "cây", "new")
        assertEquals("d. Người thân.", parent.body)
        assertEquals("cây", child.headword)
        assertTrue(child.body.startsWith("d. 1"))
        assertTrue(child.body.endsWith("6 Lạng vàng."))
        assertEquals(144, child.page)
        assertFalse(child.eligible)
        assertEquals("new", child.id)
    }

    @Test fun reviewPriorityAndFlagsSurviveEdits() {
        val entry = AdminEntry("a", "từ", "Nghĩa", priority = 1,
            reviewFlags = listOf("low_headword_confidence"))
        assertEquals(1, entry.checked().priority)
        assertEquals(listOf("low_headword_confidence"), entry.checked().reviewFlags)
        assertThrows(IllegalArgumentException::class.java) {
            AdminEntry("a", "từ", "Nghĩa", priority = 6).checked()
        }
    }

    @Test fun missingOcrHeadwordDoesNotRemoveTheBeginningOfItsDefinition() {
        val old = AdminEntry("a", "cậu", "d. Nghĩa cũ. d. Từ thời trước gọi con trai nhà quan.")
        val (_, child) = old.split(old.body.indexOf("d. Từ"), "cậu ấm", "new")
        assertEquals("d. Từ thời trước gọi con trai nhà quan.", child.body)
    }

    @Test fun mergeRetainsBothTextsAndClearsReviewedFlag() {
        val target = AdminEntry("a", "ăn", "đg. Đưa thức ăn vào cơ thể.", reviewed = true)
        val other = AdminEntry("b", "ăn bám", "đg. Sống nhờ người khác.")
        val merged = target.mergeFrom(other)
        assertEquals("đg. Đưa thức ăn vào cơ thể.\n\năn bám đg. Sống nhờ người khác.", merged.body)
        assertFalse(merged.reviewed)
        assertEquals("a", merged.id)
    }

    @Test fun invalidInputCannotBecomeAnEntry() {
        for (entry in listOf(AdminEntry("x", "", "Nghĩa"), AdminEntry("x", "từ", ""),
            AdminEntry("x", "từ", "Nghĩa", page = 0), AdminEntry("x", "từ", "Nghĩa", homonym = -1))) {
            assertThrows(IllegalArgumentException::class.java) { entry.checked() }
        }
        val old = AdminEntry("x", "từ", "Nghĩa")
        assertThrows(IllegalArgumentException::class.java) { old.split(0, "mục") }
        assertThrows(IllegalArgumentException::class.java) { old.mergeFrom(old) }
    }
}
