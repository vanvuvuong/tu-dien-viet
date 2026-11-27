package vn.offline.tudien

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.net.Uri
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest

/** Imports user-selected text data through Android's document picker, without storage permissions. */
object DictionaryImporter {
    fun restoreBundled(context: Context) {
        context.getSharedPreferences("dictionary", Context.MODE_PRIVATE).edit().remove("override").apply()
    }

    fun importJsonl(context: Context, uri: Uri): JSONObject {
        val directory = context.getDatabasePath("dictionary-import.tmp").parentFile!!
        directory.mkdirs()
        val temporary = File.createTempFile("dictionary-import-", ".tmp", directory)
        var count = 0
        var totalCharacters = 0L
        try {
            val db = SQLiteDatabase.openOrCreateDatabase(temporary, null)
            try {
                db.execSQL("CREATE TABLE entries(id INTEGER PRIMARY KEY,uid TEXT NOT NULL UNIQUE,headword TEXT NOT NULL," +
                    "normalized TEXT NOT NULL,search_key TEXT NOT NULL,body TEXT NOT NULL,page INTEGER,source TEXT NOT NULL," +
                    "homonym INTEGER NOT NULL DEFAULT 0,eligible INTEGER NOT NULL DEFAULT 1,UNIQUE(normalized,homonym))")
                db.execSQL("CREATE VIRTUAL TABLE entries_fts USING fts4(search_key,body_key,tokenize=unicode61)")
                db.version = 1
                db.beginTransaction()
                try {
                    context.contentResolver.openInputStream(uri)!!.bufferedReader(Charsets.UTF_8).useLines { lines ->
                        lines.forEachIndexed { index, raw ->
                            totalCharacters += raw.length
                            require(totalCharacters <= 256L * 1024 * 1024 && raw.length <= 1_000_000) { "Tệp quá lớn." }
                            val line = if (index == 0) raw.removePrefix("\uFEFF") else raw
                            if (line.isNotBlank()) {
                                require(++count <= 250_000) { "Bộ từ điển vượt quá 250.000 mục." }
                                val item = try { JSONObject(line) } catch (_: Exception) {
                                    throw IllegalArgumentException("Dòng ${index + 1} không phải JSONL hợp lệ.")
                                }
                                require(item.opt("headword") is String && item.opt("body") is String) {
                                    "Dòng ${index + 1}: đầu mục và nghĩa phải là văn bản."
                                }
                                val headword = item.optString("headword").trim()
                                val body = item.optString("body").trim()
                                require(headword.isNotEmpty() && headword.length <= 300 && body.isNotEmpty() && body.length <= 500_000) {
                                    "Dòng ${index + 1}: thiếu đầu mục hoặc giải nghĩa."
                                }
                                val homonym = item.optInt("homonym", 0)
                                require(homonym >= 0) { "Dòng ${index + 1}: số đồng âm không hợp lệ." }
                                val key = WordLogic.normalized(headword)
                                val values = ContentValues().apply {
                                    put("uid", item.optString("id", "$key:$homonym"))
                                    put("headword", headword)
                                    put("normalized", key)
                                    put("search_key", WordLogic.folded(headword))
                                    put("body", body)
                                    if (!item.isNull("page")) {
                                        val page = item.optInt("page", 0)
                                        require(page > 0) { "Dòng ${index + 1}: số trang không hợp lệ." }
                                        put("page", page)
                                    }
                                    put("source", item.optString("source", "Dữ liệu do người dùng nhập"))
                                    put("homonym", homonym)
                                    put("eligible", if (item.optBoolean("eligible", true)) 1 else 0)
                                }
                                val id = try { db.insertOrThrow("entries", null, values) } catch (_: android.database.SQLException) {
                                    throw IllegalArgumentException("Dòng ${index + 1}: trùng ID hoặc đầu mục/số đồng âm.")
                                }
                                db.execSQL("INSERT INTO entries_fts(docid,search_key,body_key) VALUES(?,?,?)",
                                    arrayOf<Any>(id, WordLogic.folded(headword), WordLogic.folded(body)))
                            }
                        }
                    }
                    require(count > 0) { "Tệp không có mục từ." }
                    db.execSQL("CREATE INDEX entries_search ON entries(search_key)")
                    db.execSQL("CREATE INDEX entries_headword ON entries(normalized)")
                    db.setTransactionSuccessful()
                } finally { db.endTransaction() }
                db.rawQuery("PRAGMA quick_check", null).use { check(it.moveToFirst() && it.getString(0) == "ok") }
            } finally { db.close() }
            val digest = MessageDigest.getInstance("SHA-256")
            temporary.inputStream().use { stream ->
                val buffer = ByteArray(32768)
                while (true) { val size = stream.read(buffer); if (size < 0) break; digest.update(buffer, 0, size) }
            }
            val hash = digest.digest().joinToString("") { "%02x".format(it) }
            val target = context.getDatabasePath("dictionary-$hash.sqlite")
            check(temporary.renameTo(target)) { "Không lưu được bộ từ điển." }
            val metadata = JSONObject().put("schema_version", 1).put("dataset_id", "user-import")
                .put("name", "Từ điển đã nhập").put("sample", false).put("entries", count).put("sha256", hash)
                .put("license", "Dữ liệu riêng do người dùng cung cấp")
            context.getSharedPreferences("dictionary", Context.MODE_PRIVATE).edit().putString("override", metadata.toString()).commit()
            return metadata
        } finally { temporary.delete() }
    }
}
