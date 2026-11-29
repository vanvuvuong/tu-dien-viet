package vn.offline.tudien

import java.util.UUID

/** A single entry, including individual homonyms rather than a combined display. */
data class AdminEntry(
    val id: String,
    val headword: String,
    val body: String,
    val page: Int? = null,
    val source: String = "",
    val homonym: Int = 0,
    val eligible: Boolean = false,
    val adminNote: String = "",
    val reviewed: Boolean = false,
    val priority: Int = 5,
    val reviewFlags: List<String> = emptyList(),
) {
    fun checked(): AdminEntry {
        require(id.isNotBlank() && id.length <= 300) { "ID mục từ không hợp lệ." }
        require(headword.isNotBlank() && headword.length <= 300) { "Cần đầu mục, tối đa 300 ký tự." }
        require(body.isNotBlank() && body.length <= 500_000) { "Cần phần giải nghĩa, tối đa 500.000 ký tự." }
        require(page == null || page > 0) { "Số trang phải lớn hơn 0 hoặc để trống." }
        require(homonym >= 0) { "Số đồng âm không được âm." }
        require(priority in 0..5) { "Mức ưu tiên phải từ 0 đến 5." }
        require(source.length <= 20_000 && adminNote.length <= 20_000) { "Nguồn/ghi chú quá dài." }
        return copy(headword = headword.trim(), body = body.trim(), source = source.trim(), adminNote = adminNote.trim())
    }

    fun split(offset: Int, newHeadword: String, newId: String = newId()): Pair<AdminEntry, AdminEntry> {
        require(offset in 1 until body.length) { "Đặt con trỏ trong phần nghĩa, ngay trước mục cần tách." }
        require(newHeadword.isNotBlank()) { "Nhập đầu mục của phần tách ra." }
        val title = newHeadword.trim()
        var rest = body.substring(offset).trim()
        if (rest.startsWith(title) && rest.getOrNull(title.length)?.isWhitespace() == true) rest = rest.substring(title.length).trim()
        return copy(body = body.substring(0, offset), reviewed = false).checked() to
            copy(id = newId, headword = title, body = rest, homonym = 0, eligible = false,
                adminNote = "Tách từ $headword ($id)", reviewed = false).checked()
    }

    fun mergeFrom(other: AdminEntry): AdminEntry {
        require(id != other.id) { "Chọn một mục khác để ghép." }
        return copy(body = body.trimEnd() + "\n\n" + other.headword + " " + other.body,
            reviewed = false).checked()
    }

    companion object { fun newId() = "admin-" + UUID.randomUUID().toString() }
}
