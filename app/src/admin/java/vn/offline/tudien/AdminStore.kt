package vn.offline.tudien

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteConstraintException
import org.json.JSONArray
import org.json.JSONObject
import java.io.FileOutputStream
import java.io.Reader
import java.io.Writer

/** Private writable workspace; the initial base and first-touch originals survive APK updates. */
class AdminStore private constructor(private val db: SQLiteDatabase, val base: JSONObject) {
    data class Row(val entry: AdminEntry, val changed: Boolean)
    data class Stats(val entries: Long, val changed: Int, val canUndo: Boolean, val canRedo: Boolean,
        val now: Int = 0, val later: Int = 0, val unreviewed: Int = 0, val reviewed: Int = 0)

    fun find(id: String): AdminEntry? = db.rawQuery("SELECT $FIELDS FROM entries WHERE uid=?", arrayOf(id)).use {
        if (it.moveToFirst()) entry(it) else null
    }

    fun search(query: String, modifiedOnly: Boolean = false, inBody: Boolean = false, offset: Int = 0,
               noteOnly: Boolean = false, queue: String = "all"): List<Row> {
        val args = mutableListOf<String>()
        val key = WordLogic.folded(query)
        val where = mutableListOf<String>()
        if (modifiedOnly) where.add("uid IN (SELECT uid FROM admin_original WHERE active=1)")
        if (noteOnly) where.add("TRIM(COALESCE(admin_note,'')) <> ''")
        queueWhere(queue)?.let { where.add(it) }
        if (key.isNotEmpty()) {
            args.addAll(listOf(key, key + '\uFFFF'))
            var clause = "(search_key>=? AND search_key<?)"
            val match = WordLogic.ftsQuery(query)
            if (inBody && match.isNotEmpty()) { clause += " OR id IN (SELECT docid FROM entries_fts WHERE entries_fts MATCH ?)"; args.add(match) }
            where.add("($clause)")
        }
        args.addAll(listOf(WordLogic.normalized(query), key))
        return db.rawQuery("SELECT $FIELDS,EXISTS(SELECT 1 FROM admin_original a WHERE a.uid=entries.uid AND a.active=1) FROM entries " +
            (if (where.isEmpty()) "" else "WHERE ${where.joinToString(" AND ")} ") +
            "ORDER BY CASE WHEN normalized=? THEN 0 WHEN search_key=? THEN 1 ELSE 2 END,priority,normalized,homonym,uid LIMIT 81 OFFSET ${offset.coerceAtLeast(0)}",
            args.toTypedArray()).use { cursor -> buildList { while (cursor.moveToNext()) add(Row(entry(cursor), cursor.getInt(12) == 1)) } }
    }

    fun random(queue: String = "now"): AdminEntry? {
        val condition = queueWhere(queue) ?: "1=1"
        return db.rawQuery("SELECT $FIELDS FROM entries WHERE $condition ORDER BY RANDOM() LIMIT 1", null).use {
            if (it.moveToFirst()) entry(it) else null
        }
    }

    private fun queueWhere(queue: String): String? = when (queue) {
        "now" -> "admin_reviewed=0 AND priority<4"
        "later" -> "admin_reviewed=0 AND priority>=4"
        "unreviewed" -> "admin_reviewed=0"
        "reviewed" -> "admin_reviewed=1"
        "changed" -> "uid IN (SELECT uid FROM admin_original WHERE active=1)"
        else -> null
    }

    fun neighbor(id: String, direction: Int): AdminEntry? {
        val current = find(id) ?: return null
        val sign = if (direction < 0) "<" else ">"
        val order = if (direction < 0) "DESC" else "ASC"
        val key = WordLogic.normalized(current.headword)
        return db.rawQuery("SELECT $FIELDS FROM entries WHERE normalized $sign ? OR " +
            "(normalized=? AND homonym $sign ?) OR (normalized=? AND homonym=? AND uid $sign ?) " +
            "ORDER BY normalized $order,homonym $order,uid $order LIMIT 1",
            arrayOf(key, key, current.homonym.toString(), key, current.homonym.toString(), id)).use {
            if (it.moveToFirst()) entry(it) else null
        }
    }

    fun save(before: AdminEntry?, after: AdminEntry) = change(mapOf(after.id to before), mapOf(after.id to after.checked()))

    fun change(expected: Map<String, AdminEntry?>, after: Map<String, AdminEntry?>) {
        require(expected.keys == after.keys && after.isNotEmpty())
        after.forEach { (id, value) -> require(value == null || value.id == id); value?.checked() }
        db.beginTransaction()
        try {
            expected.forEach { (id, value) -> check(find(id) == value) { "Mục đã đổi. Mở lại mục trước khi sửa tiếp." } }
            if (expected != after) {
                expected.forEach { (id, value) ->
                    db.execSQL("INSERT OR IGNORE INTO admin_original(uid,record) VALUES(?,?)", arrayOf(id, value?.let { json(it).toString() }))
                }
                write(after)
                db.execSQL("DELETE FROM admin_history WHERE undone=1")
                db.execSQL("INSERT INTO admin_history(before_json,after_json) VALUES(?,?)",
                    arrayOf(snapshot(expected).toString(), snapshot(after).toString()))
                bumpRevision()
            }
            db.setTransactionSuccessful()
        } catch (_: SQLiteConstraintException) {
            throw IllegalArgumentException("Đã có đầu mục này với cùng số đồng âm. Chọn số đồng âm khác (1, 2…).")
        } finally { db.endTransaction() }
    }

    private fun write(values: Map<String, AdminEntry?>) {
        values.keys.forEach { id ->
            db.execSQL("DELETE FROM entries_fts WHERE docid IN (SELECT id FROM entries WHERE uid=?)", arrayOf(id))
            db.delete("entries", "uid=?", arrayOf(id))
        }
        values.values.filterNotNull().forEach { item ->
            val data = ContentValues().apply {
                put("uid", item.id); put("headword", item.headword); put("normalized", WordLogic.normalized(item.headword))
                put("search_key", WordLogic.folded(item.headword)); put("body", item.body)
                if (item.page == null) putNull("page") else put("page", item.page)
                put("source", item.source); put("homonym", item.homonym); put("eligible", if (item.eligible) 1 else 0)
                put("admin_note", item.adminNote); put("admin_reviewed", if (item.reviewed) 1 else 0)
                put("priority", item.priority); put("review_flags", JSONArray(item.reviewFlags).toString())
            }
            val row = db.insertOrThrow("entries", null, data)
            db.execSQL("INSERT INTO entries_fts(docid,search_key,body_key) VALUES(?,?,?)",
                arrayOf<Any>(row, WordLogic.folded(item.headword), WordLogic.folded(item.body)))
        }
        values.forEach { (id, current) ->
            db.rawQuery("SELECT record FROM admin_original WHERE uid=?", arrayOf(id)).use {
                if (it.moveToFirst()) {
                    val original = if (it.isNull(0)) null else parse(JSONObject(it.getString(0)))
                    db.execSQL("UPDATE admin_original SET active=? WHERE uid=?", arrayOf<Any>(if (original == current) 0 else 1, id))
                }
            }
        }
    }

    fun undo(redo: Boolean = false): Boolean {
        db.beginTransaction()
        try {
            val action = db.rawQuery("SELECT id,before_json,after_json FROM admin_history WHERE undone=? ORDER BY id " +
                (if (redo) "ASC" else "DESC") + " LIMIT 1", arrayOf(if (redo) "1" else "0")).use {
                if (!it.moveToFirst()) null else Triple(it.getLong(0), it.getString(1), it.getString(2))
            } ?: return false
            write(parseSnapshot(JSONObject(if (redo) action.third else action.second)))
            db.execSQL("UPDATE admin_history SET undone=? WHERE id=?", arrayOf<Any>(if (redo) 0 else 1, action.first))
            bumpRevision()
            db.setTransactionSuccessful()
            return true
        } finally { db.endTransaction() }
    }

    private fun edits(): List<Triple<String, AdminEntry?, AdminEntry?>> = db.rawQuery("SELECT uid,record FROM admin_original WHERE active=1 ORDER BY uid", null).use {
        buildList {
            while (it.moveToNext()) {
                val id = it.getString(0)
                val before = if (it.isNull(1)) null else parse(JSONObject(it.getString(1)))
                val after = find(id)
                if (before != after) add(Triple(id, before, after))
            }
        }
    }

    fun stats() = Stats(db.rawQuery("SELECT COUNT(*) FROM entries", null).use { it.moveToFirst(); it.getLong(0) },
        db.rawQuery("SELECT COUNT(*) FROM admin_original WHERE active=1", null).use { it.moveToFirst(); it.getInt(0) },
        exists("SELECT 1 FROM admin_history WHERE undone=0 LIMIT 1"), exists("SELECT 1 FROM admin_history WHERE undone=1 LIMIT 1"),
        count("admin_reviewed=0 AND priority<4"), count("admin_reviewed=0 AND priority>=4"),
        count("admin_reviewed=0"), count("admin_reviewed=1"))

    private fun count(where: String) = db.rawQuery("SELECT COUNT(*) FROM entries WHERE $where", null).use {
        it.moveToFirst(); it.getInt(0)
    }

    private fun exists(sql: String) = db.rawQuery(sql, null).use { it.moveToFirst() }
    private fun meta(key: String) = db.rawQuery("SELECT value FROM admin_meta WHERE key=?", arrayOf(key)).use { it.moveToFirst(); it.getString(0) }
    private fun bumpRevision() = db.execSQL("UPDATE admin_meta SET value=CAST(value AS INTEGER)+1 WHERE key='revision'")

    fun exportPatch(writer: Writer): Int {
        val changes = edits()
        writer.write("{\"format\":\"tu-dien-viet-corrections\",\"schema_version\":1,\"workspace_id\":")
        writer.write(JSONObject.quote(meta("workspace_id"))); writer.write(",\"revision\":" + meta("revision") + ",\"base\":")
        writer.write(base.toString()); writer.write(",\"changes\":[")
        changes.forEachIndexed { index, (id, before, after) ->
            if (index > 0) writer.write(",")
            writer.write(JSONObject().put("id", id).put("before", before?.let(::json) ?: JSONObject.NULL)
                .put("after", after?.let(::json) ?: JSONObject.NULL).toString())
        }
        writer.write("]}\n"); writer.flush()
        return changes.size
    }

    fun exportDictionary(writer: Writer): Int {
        var count = 0
        db.rawQuery("SELECT $FIELDS FROM entries ORDER BY normalized,homonym,uid", null).use {
            while (it.moveToNext()) { writer.write(json(entry(it)).toString()); writer.write("\n"); count++ }
        }
        writer.flush()
        return count
    }

    fun importPatch(reader: Reader): Int {
        val text = StringBuilder()
        val buffer = CharArray(8192)
        while (true) {
            val size = reader.read(buffer)
            if (size < 0) break
            require(text.length + size <= 16 * 1024 * 1024) { "Tệp hiệu đính quá lớn; dùng các tệp xuất nhỏ hơn 16 MiB." }
            text.append(buffer, 0, size)
        }
        val root = JSONObject(text.toString().removePrefix("\uFEFF"))
        require(root.getString("format") == "tu-dien-viet-corrections" && root.getInt("schema_version") == 1) { "Không phải tệp hiệu đính Admin." }
        require(root.getJSONObject("base").getString("dataset_id") == base.getString("dataset_id")) { "Tệp thuộc một bộ từ điển khác." }
        val changes = root.getJSONArray("changes")
        val before = linkedMapOf<String, AdminEntry?>()
        val after = linkedMapOf<String, AdminEntry?>()
        val seen = mutableSetOf<String>()
        for (i in 0 until changes.length()) {
            val item = changes.getJSONObject(i)
            val id = item.getString("id")
            require(seen.add(id)) { "Tệp chứa ID lặp." }
            require(item.has("before") && item.has("after") && (item.isNull("before") || item.opt("before") is JSONObject) &&
                (item.isNull("after") || item.opt("after") is JSONObject)) { "Bản trước/sau không hợp lệ." }
            val old = item.optJSONObject("before")?.let(::parse)
            val next = item.optJSONObject("after")?.let(::parse)
            require((old != null || next != null) && (old == null || old.id == id) && (next == null || next.id == id)) { "ID hiệu đính không hợp lệ." }
            val current = find(id)
            if (current == next) continue
            require(current == old) { "Xung đột ở ${old?.headword ?: next?.headword}: bản trên máy đã được sửa khác." }
            before[id] = current; after[id] = next
        }
        if (before.isNotEmpty()) change(before, after)
        return before.size
    }

    fun close() = db.close()

    companion object {
        private const val FIELDS = "uid,headword,body,page,source,homonym,eligible,admin_note,admin_reviewed,id,priority,review_flags"
        private fun entry(cursor: android.database.Cursor) = AdminEntry(cursor.getString(0), cursor.getString(1), cursor.getString(2),
            if (cursor.isNull(3)) null else cursor.getInt(3), cursor.getString(4), cursor.getInt(5), cursor.getInt(6) == 1,
            cursor.getString(7), cursor.getInt(8) == 1, cursor.getInt(10), flags(cursor.getString(11)))
        private fun flags(raw: String?): List<String> = if (raw.isNullOrBlank()) emptyList() else
            runCatching { JSONArray(raw).let { array -> (0 until array.length()).map { array.getString(it) } } }.getOrDefault(emptyList())
        fun json(item: AdminEntry) = JSONObject().put("id", item.id).put("headword", item.headword).put("body", item.body)
            .put("page", item.page ?: JSONObject.NULL).put("source", item.source).put("homonym", item.homonym)
            .put("eligible", item.eligible).put("admin_note", item.adminNote).put("admin_reviewed", item.reviewed)
            .put("priority", item.priority).put("review_flags", JSONArray(item.reviewFlags))
        fun parse(item: JSONObject): AdminEntry {
            require(item.opt("id") is String && item.opt("headword") is String && item.opt("body") is String)
            require(item.opt("source") is String && item.opt("eligible") is Boolean && item.opt("admin_reviewed") is Boolean)
            val homonym = item.get("homonym")
            val page = item.opt("page")
            require(homonym is Int && (page == null || page == JSONObject.NULL || page is Int))
            val flags = item.optJSONArray("review_flags")?.let { array ->
                (0 until array.length()).map { array.getString(it) }
            } ?: emptyList()
            return AdminEntry(item.getString("id"), item.getString("headword"), item.getString("body"),
                if (item.isNull("page")) null else item.getInt("page"), item.getString("source"), item.getInt("homonym"),
                item.getBoolean("eligible"), item.optString("admin_note", ""), item.getBoolean("admin_reviewed"),
                item.optInt("priority", 5), flags).checked()
        }
        private fun snapshot(values: Map<String, AdminEntry?>) = JSONObject().apply {
            values.forEach { (key, value) -> put(key, value?.let(::json) ?: JSONObject.NULL) }
        }
        private fun parseSnapshot(json: JSONObject) = json.keys().asSequence().associateWith { id -> json.optJSONObject(id)?.let(::parse) }

        @Synchronized fun open(context: Context): AdminStore {
            val target = context.getDatabasePath("admin-workspace.sqlite")
            if (!target.exists()) {
                val bundled = DictionaryDb.open(context)
                val info = bundled.info.toString()
                val source = context.getDatabasePath("dictionary-${bundled.fingerprint}.sqlite")
                bundled.close()
                val temporary = java.io.File(target.path + ".tmp")
                try {
                    FileOutputStream(temporary).use { output -> source.inputStream().use { it.copyTo(output) }; output.fd.sync() }
                    SQLiteDatabase.openDatabase(temporary.path, null, SQLiteDatabase.OPEN_READWRITE).use { db ->
                        db.beginTransaction()
                        try {
                            val columns = mutableSetOf<String>()
                            db.rawQuery("PRAGMA table_info(entries)", null).use {
                                while (it.moveToNext()) columns.add(it.getString(1))
                            }
                            if ("admin_note" !in columns)
                                db.execSQL("ALTER TABLE entries ADD COLUMN admin_note TEXT NOT NULL DEFAULT ''")
                            if ("admin_reviewed" !in columns)
                                db.execSQL("ALTER TABLE entries ADD COLUMN admin_reviewed INTEGER NOT NULL DEFAULT 0")
                            if ("priority" !in columns)
                                db.execSQL("ALTER TABLE entries ADD COLUMN priority INTEGER NOT NULL DEFAULT 5")
                            if ("review_flags" !in columns)
                                db.execSQL("ALTER TABLE entries ADD COLUMN review_flags TEXT NOT NULL DEFAULT '[]'")
                            db.execSQL("CREATE TABLE admin_meta(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
                            db.execSQL("INSERT INTO admin_meta VALUES('base',?)", arrayOf(info))
                            db.execSQL("INSERT INTO admin_meta VALUES('workspace_id',?)", arrayOf(java.util.UUID.randomUUID().toString()))
                            db.execSQL("INSERT INTO admin_meta VALUES('revision','0')")
                            db.execSQL("CREATE TABLE admin_original(uid TEXT PRIMARY KEY,record TEXT,active INTEGER NOT NULL DEFAULT 1)")
                            db.execSQL("CREATE TABLE admin_history(id INTEGER PRIMARY KEY AUTOINCREMENT,before_json TEXT NOT NULL,after_json TEXT NOT NULL,undone INTEGER NOT NULL DEFAULT 0)")
                            db.setTransactionSuccessful()
                        } finally { db.endTransaction() }
                    }
                    check(temporary.renameTo(target)) { "Không tạo được bản làm việc Admin." }
                } finally { temporary.delete() }
            }
            val db = SQLiteDatabase.openDatabase(target.path, null, SQLiteDatabase.OPEN_READWRITE or SQLiteDatabase.NO_LOCALIZED_COLLATORS)
            try {
                val columns = mutableSetOf<String>()
                db.rawQuery("PRAGMA table_info(entries)", null).use {
                    while (it.moveToNext()) columns.add(it.getString(1))
                }
                if ("admin_note" !in columns)
                    db.execSQL("ALTER TABLE entries ADD COLUMN admin_note TEXT NOT NULL DEFAULT ''")
                if ("admin_reviewed" !in columns)
                    db.execSQL("ALTER TABLE entries ADD COLUMN admin_reviewed INTEGER NOT NULL DEFAULT 0")
                if ("priority" !in columns)
                    db.execSQL("ALTER TABLE entries ADD COLUMN priority INTEGER NOT NULL DEFAULT 5")
                if ("review_flags" !in columns)
                    db.execSQL("ALTER TABLE entries ADD COLUMN review_flags TEXT NOT NULL DEFAULT '[]'")
                val base = db.rawQuery("SELECT value FROM admin_meta WHERE key='base'", null).use { it.moveToFirst(); JSONObject(it.getString(0)) }
                return AdminStore(db, base)
            } catch (error: Exception) { db.close(); throw error }
        }
    }
}
