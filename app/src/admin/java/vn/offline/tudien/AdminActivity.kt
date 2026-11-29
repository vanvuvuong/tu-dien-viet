package vn.offline.tudien

import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Typeface
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.Editable
import android.text.InputFilter
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.InputMethodManager
import android.widget.*
import android.window.OnBackInvokedDispatcher
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

/** Phone-first offline editing, with a separate app ID and persistent workspace. */
class AdminActivity : Activity() {
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private val prefs by lazy { getSharedPreferences("admin", MODE_PRIVATE) }
    private var store: AdminStore? = null
    private lateinit var root: LinearLayout
    private lateinit var listPane: LinearLayout
    private lateinit var editorPane: LinearLayout
    private lateinit var query: EditText
    private lateinit var modified: CheckBox
    private lateinit var inBody: CheckBox
    private lateinit var noted: CheckBox
    private lateinit var queueButton: Button
    private lateinit var list: ListView
    private lateinit var status: TextView
    private lateinit var saveStatus: TextView
    private lateinit var headword: EditText
    private lateinit var body: EditText
    private lateinit var page: EditText
    private lateinit var homonym: EditText
    private lateinit var source: EditText
    private lateinit var note: EditText
    private lateinit var eligible: CheckBox
    private lateinit var reviewed: CheckBox
    private lateinit var editorMeta: TextView
    private var queueMode = "now"
    private val rows = mutableListOf<AdminStore.Row>()
    private val adapter = RowsAdapter()
    private var editing = false
    private var opened: AdminEntry? = null
    private var draftId = ""
    private var filling = false
    private var saving = false
    private var saveRequested = false
    private var afterSave: (() -> Unit)? = null
    private var request = 0
    private var loading = false
    private var hasMore = false
    private val searchTask = Runnable { search() }
    private val autoSave = Runnable { save(reportErrors = false) }

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        root = column(12)
        root.setBackgroundColor(color(R.attr.pageBackground))
        root.setOnApplyWindowInsetsListener { view, insets ->
            view.setPadding(dp(12) + insets.systemWindowInsetLeft, dp(8) + insets.systemWindowInsetTop,
                dp(12) + insets.systemWindowInsetRight, dp(8) + insets.systemWindowInsetBottom)
            insets.consumeSystemWindowInsets()
        }
        setContentView(root)
        root.requestApplyInsets()
        if (Build.VERSION.SDK_INT >= 33) onBackInvokedDispatcher.registerOnBackInvokedCallback(
            OnBackInvokedDispatcher.PRIORITY_DEFAULT) { goBack() }
        val header = row()
        header.addView(label("TỪ ĐIỂN VIỆT · ADMIN", 18f).apply { setTypeface(typeface, Typeface.BOLD) }, weight())
        header.addView(button("Xuất") { saveThen { exportPicker(false) } })
        header.addView(button("⋮") { menu(it) }.apply { contentDescription = "Công cụ Admin"; minWidth = dp(48) })
        root.addView(header)
        status = label("Đang mở bản làm việc…", 12f)
        root.addView(status)
        listPane = column(0)
        query = input("Tìm từ có dấu hoặc không dấu", 300).apply { maxLines = 1 }
        query.setText(state?.getString("query") ?: prefs.getString("query", ""))
        listPane.addView(query)
        queueMode = state?.getString("queue") ?: prefs.getString("queue", "now") ?: "now"
        val modes = row()
        queueButton = button("Cần rà bây giờ") { queueMenu(it) }
        modes.addView(queueButton, weight())
        modes.addView(button("Ngẫu nhiên") { randomEntry() }, weight())
        modes.addView(button("+ Thêm") { saveThen { showEditor(null) } }, weight())
        listPane.addView(modes)
        val filters = row()
        modified = CheckBox(this).apply { text = "Đã sửa"; isChecked = state?.getBoolean("modified") ?: false }
        inBody = CheckBox(this).apply { text = "Tìm cả nghĩa"; isChecked = state?.getBoolean("inBody") ?: false }
        noted = CheckBox(this).apply { text = "Có ghi chú"; isChecked = state?.getBoolean("noted") ?: false }
        filters.addView(modified); filters.addView(inBody); filters.addView(noted)
        listPane.addView(filters)
        list = ListView(this).apply { adapter = this@AdminActivity.adapter }
        listPane.addView(list, LinearLayout.LayoutParams(-1, 0, 1f))
        root.addView(listPane, LinearLayout.LayoutParams(-1, 0, 1f))
        editorPane = column(0).apply { visibility = View.GONE }
        root.addView(editorPane, LinearLayout.LayoutParams(-1, 0, 1f))
        makeEditor()
        list.setOnItemClickListener { _, _, index, _ -> open(rows[index].entry.id) }
        list.setOnScrollListener(object : AbsListView.OnScrollListener {
            override fun onScrollStateChanged(view: AbsListView?, state: Int) = Unit
            override fun onScroll(view: AbsListView?, first: Int, visible: Int, total: Int) {
                if (!editing && hasMore && !loading && total > 0 && first + visible >= total - 4) search(false)
            }
        })
        query.addTextChangedListener(watcher { request++; main.removeCallbacks(searchTask); main.postDelayed(searchTask, 200) })
        modified.setOnCheckedChangeListener { _, _ -> search() }
        inBody.setOnCheckedChangeListener { _, _ -> search() }
        noted.setOnCheckedChangeListener { _, _ -> search() }
        background({ AdminStore.open(applicationContext).also { store = it } }, { loaded ->
            store = loaded
            refreshStats()
            val id = state?.getString("editing_id") ?: prefs.getString("last_entry", null)
            val draft = state?.getString("draft")
            if (state?.getBoolean("editing") == true && id != null) {
                background({ store!!.find(id) }, { showEditor(it, id, draft?.let(::JSONObject)) })
            } else if (state == null && id != null) open(id) else search()
        })
    }

    private fun makeEditor() {
        val controls = row()
        controls.addView(button("←") { goBack() }.apply { contentDescription = "Về danh sách" })
        controls.addView(button("Trước") { move(-1) }, weight())
        controls.addView(button("Tiếp") { move(1) }, weight())
        controls.addView(button("Lưu") { save() }, weight())
        editorPane.addView(controls)
        saveStatus = label("", 12f).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
        editorPane.addView(saveStatus)
        val fields = column(0)
        headword = field(fields, "Đầu mục", 300)
        body = field(fields, "Giải nghĩa / mô tả", 500_000, 10).apply {
            typeface = Typeface.SERIF; textSize = 20f; setLineSpacing(dp(3).toFloat(), 1f)
        }
        val numbers = row()
        val left = column(0); val right = column(0)
        homonym = field(left, "Số đồng âm · 0 nếu không có", 8).apply { inputType = android.text.InputType.TYPE_CLASS_NUMBER }
        page = field(right, "Trang PDF · có thể để trống", 8).apply { inputType = android.text.InputType.TYPE_CLASS_NUMBER }
        numbers.addView(left, weight()); numbers.addView(right, weight()); fields.addView(numbers)
        source = field(fields, "Nguồn", 20_000, 2)
        note = field(fields, "Ghi chú hiệu đính", 20_000, 2)
        editorMeta = label("", 12f)
        fields.addView(editorMeta)
        reviewed = CheckBox(this).apply { text = "Đã rà mục này" }
        eligible = CheckBox(this).apply { text = "Cho phép chọn làm từ của ngày / thẻ ngẫu nhiên" }
        fields.addView(reviewed); fields.addView(eligible)
        editorPane.addView(ScrollView(this).apply { addView(fields) }, LinearLayout.LayoutParams(-1, 0, 1f))
        val actions = row()
        actions.addView(button("Tách tại con trỏ") { split() }, weight())
        actions.addView(button("Ghép…") { saveThen { chooseMerge() } }, weight())
        actions.addView(button("Hoàn tác") { history(false) }, weight())
        editorPane.addView(actions)
        listOf(headword, body, page, homonym, source, note).forEach { it.addTextChangedListener(watcher(::edited)) }
        reviewed.setOnCheckedChangeListener { _, _ -> edited() }
        eligible.setOnCheckedChangeListener { _, _ -> edited() }
    }

    private fun edited() {
        if (filling || !editing) return
        saveStatus.text = "Đang sửa · tự lưu trên điện thoại"
        main.removeCallbacks(autoSave)
        main.postDelayed(autoSave, 1000)
    }

    private fun draft(): AdminEntry {
        val number = homonym.text.toString().toIntOrNull()
        require(number != null) { "Số đồng âm phải là số nguyên không âm." }
        val rawPage = page.text.toString().trim()
        val pageNumber = if (rawPage.isEmpty()) null else rawPage.toIntOrNull()
        require(rawPage.isEmpty() || pageNumber != null) { "Số trang không hợp lệ." }
        return AdminEntry(draftId, headword.text.toString(), body.text.toString(), pageNumber, source.text.toString(),
            number, eligible.isChecked, note.text.toString(), reviewed.isChecked,
            opened?.priority ?: 5, opened?.reviewFlags ?: emptyList()).checked()
    }

    private fun save(then: (() -> Unit)? = null, reportErrors: Boolean = true) {
        if (!editing || store == null) { then?.invoke(); return }
        main.removeCallbacks(autoSave)
        if (then != null) afterSave = then
        if (saving) { saveRequested = true; return }
        if (opened == null && headword.text.isBlank() && body.text.isBlank()) {
            val action = afterSave; afterSave = null; action?.invoke(); return
        }
        val value = try { draft() } catch (error: Exception) {
            afterSave = null; saveStatus.text = "Chưa lưu: ${error.message}"
            if (reportErrors) toast(error.message.orEmpty())
            return
        }
        if (value == opened) {
            saveStatus.text = "Đã lưu trên điện thoại"
            val action = afterSave; afterSave = null; action?.invoke(); return
        }
        val before = opened
        saving = true; saveRequested = false
        saveStatus.text = "Đang lưu…"
        background({ store!!.save(before, value); value }, { saved ->
            opened = saved; saving = false
            val more = saveRequested || runCatching { draft() != saved }.getOrDefault(false)
            if (more) save(reportErrors = false)
            else {
                saveStatus.text = "Đã lưu trên điện thoại"
                val action = afterSave; afterSave = null; action?.invoke()
            }
        }, { error ->
            saving = false; saveRequested = false; afterSave = null
            saveStatus.text = "Chưa lưu: ${error.message}"
            if (reportErrors) toast(error.message ?: "Không lưu được mục.")
        })
    }

    private fun saveThen(action: () -> Unit) {
        if (store == null) { toast("Đang mở bản làm việc…"); return }
        save(action)
    }

    private fun showEditor(entry: AdminEntry?, id: String = entry?.id ?: AdminEntry.newId(), restored: JSONObject? = null) {
        request++; loading = false; main.removeCallbacks(autoSave)
        opened = entry; draftId = id; editing = true; filling = true
        listPane.visibility = View.GONE; editorPane.visibility = View.VISIBLE
        val value = entry ?: AdminEntry(id, "", "")
        headword.setText(restored?.optString("headword") ?: value.headword)
        body.setText(restored?.optString("body") ?: value.body)
        source.setText(restored?.optString("source") ?: value.source)
        note.setText(restored?.optString("note") ?: value.adminNote)
        homonym.setText(restored?.optString("homonym") ?: value.homonym.toString())
        page.setText(restored?.optString("page") ?: value.page?.toString().orEmpty())
        reviewed.isChecked = restored?.optBoolean("reviewed") ?: value.reviewed
        eligible.isChecked = restored?.optBoolean("eligible") ?: value.eligible
        filling = false
        saveStatus.text = if (entry == null) "Mục mới · nhập đầu mục và nghĩa để tự lưu" else "Đã lưu · $id"
        editorMeta.text = "Ưu tiên P${value.priority}" +
            (if (value.reviewFlags.isEmpty()) "" else " · Cờ: ${value.reviewFlags.joinToString(", ")}")
        prefs.edit().putString("last_entry", id).apply()
        (body.parent.parent as? ScrollView)?.scrollTo(0, 0)
        if (restored != null) edited()
        refreshStats()
    }

    private fun open(id: String) {
        hideKeyboard()
        background({ store?.find(id) }, { entry ->
            if (entry != null) showEditor(entry) else { toast("Mục này không còn trong bản làm việc."); showList() }
        })
    }

    private fun showList() {
        editing = false; opened = null; afterSave = null
        main.removeCallbacks(autoSave)
        editorPane.visibility = View.GONE; listPane.visibility = View.VISIBLE
        prefs.edit().remove("last_entry").apply()
        hideKeyboard(); search(); refreshStats()
    }

    private fun randomEntry() = saveThen {
        background({ store!!.random(queueMode) }, { entry ->
            if (entry == null) toast("Không còn mục trong danh sách này.") else showEditor(entry)
        })
    }

    private fun queueMenu(anchor: View) {
        val names = listOf(
            "now" to "Cần rà bây giờ",
            "later" to "Rà sau",
            "unreviewed" to "Tất cả chưa rà",
            "reviewed" to "Đã rà",
            "changed" to "Đã sửa",
            "all" to "Mọi mục",
        )
        PopupMenu(this, anchor).apply {
            names.forEachIndexed { index, (_, label) -> menu.add(0, index, index, label) }
            setOnMenuItemClickListener {
                queueMode = names[it.itemId].first
                prefs.edit().putString("queue", queueMode).apply()
                search(); true
            }
            show()
        }
    }

    private fun move(direction: Int) = saveThen {
        val id = opened?.id ?: return@saveThen
        hideKeyboard()
        background({ store!!.neighbor(id, direction) }, { entry ->
            if (entry == null) toast("Đã hết danh sách ở hướng này.") else showEditor(entry)
        })
    }

    private fun split() {
        if (!editing) return
        main.removeCallbacks(autoSave)
        val offset = body.selectionStart - (body.text.length - body.text.toString().trimStart().length)
        if (offset !in 1 until body.text.length) { toast("Đặt con trỏ ngay trước phần cần tách trong giải nghĩa."); return }
        val title = input("Đầu mục mới", 300)
        val dialog = AlertDialog.Builder(this).setTitle("Tách thành mục riêng").setView(column(12).apply { addView(title) })
            .setPositiveButton("Tách", null).setNegativeButton("Hủy", null).create()
        dialog.setOnShowListener { dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
            saveThen {
                try {
                    val before = opened ?: throw IllegalArgumentException("Lưu mục trước khi tách.")
                    val (first, second) = before.split(offset, title.text.toString())
                    background({ store!!.change(mapOf(before.id to before, second.id to null), mapOf(first.id to first, second.id to second)); second }, {
                        dialog.dismiss(); showEditor(it); toast("Đã tách. Có thể sửa tiếp hoặc Hoàn tác.")
                    })
                } catch (error: Exception) { toast(error.message.orEmpty()) }
            }
        } }
        dialog.show()
    }

    private fun chooseMerge() {
        val from = opened ?: return
        val container = column(12)
        val search = input("Tìm mục nhận phần ghép", 300)
        val options = ListView(this)
        container.addView(search)
        container.addView(options, LinearLayout.LayoutParams(-1, (resources.displayMetrics.heightPixels * .4).toInt()))
        var candidates = emptyList<AdminEntry>()
        var sequence = 0
        val dialog = AlertDialog.Builder(this).setTitle("Ghép “${from.headword}” vào mục…").setView(container)
            .setNegativeButton("Hủy", null).create()
        fun update() {
            val expected = ++sequence
            val text = search.text.toString()
            background({ store!!.search(text).map { it.entry }.filter { it.id != from.id } }, { found ->
                if (expected == sequence && dialog.isShowing) {
                    candidates = found
                    options.adapter = ArrayAdapter(this, android.R.layout.simple_list_item_1,
                        found.map { it.headword + if (it.homonym > 0) " (${it.homonym})" else "" })
                }
            })
        }
        search.addTextChangedListener(watcher { update() })
        options.setOnItemClickListener { _, _, index, _ ->
            val target = candidates[index]
            val merged = try { target.mergeFrom(from) } catch (error: Exception) { toast(error.message.orEmpty()); return@setOnItemClickListener }
            background({ store!!.change(mapOf(target.id to target, from.id to from), mapOf(target.id to merged, from.id to null)); merged }, {
                dialog.dismiss(); showEditor(it); toast("Đã ghép. Sửa lại phần nối ngay trong giải nghĩa nếu cần.")
            })
        }
        dialog.setOnShowListener { update() }
        dialog.show()
    }

    private fun remove() = saveThen {
        val value = opened ?: return@saveThen
        background({ store!!.change(mapOf(value.id to value), mapOf(value.id to null)) }, { showList(); toast("Đã xóa mục. Dùng Hoàn tác để lấy lại.") })
    }

    private fun history(redo: Boolean) = saveThen {
        val id = opened?.id
        background({ store!!.undo(redo) }, { changed ->
            if (!changed) toast("Không có thao tác để ${if (redo) "làm lại" else "hoàn tác"}.")
            if (id != null) background({ store!!.find(id) }, { if (it == null) showList() else showEditor(it) }) else showList()
        })
    }

    private fun search(reset: Boolean = true) {
        if (store == null || editing || (!reset && (loading || !hasMore))) return
        val expected = if (reset) ++request else request
        val offset = if (reset) 0 else rows.size
        val text = query.text.toString(); val editedOnly = modified.isChecked; val bodySearch = inBody.isChecked
        val noteSearch = noted.isChecked
        loading = true
        prefs.edit().putString("query", text).apply()
        background({ store!!.search(text, editedOnly, bodySearch, offset, noteSearch, queueMode) }, { found ->
            if (expected != request || editing) return@background
            loading = false; hasMore = found.size > 80
            if (reset) rows.clear()
            rows.addAll(found.take(80)); adapter.notifyDataSetChanged()
            if (reset) list.setSelection(0)
            refreshStats()
        }, { error -> if (expected == request) loading = false; toast(error.message.orEmpty()) })
    }

    private fun refreshStats() {
        if (store == null) return
        background({ store!!.stats() }, { value ->
            queueButton.text = when (queueMode) {
                "now" -> "Cần rà bây giờ (${value.now})"
                "later" -> "Rà sau (${value.later})"
                "unreviewed" -> "Tất cả chưa rà (${value.unreviewed})"
                "reviewed" -> "Đã rà (${value.reviewed})"
                "changed" -> "Đã sửa (${value.changed})"
                else -> "Mọi mục (${value.entries})"
            }
            status.text = "${value.entries} mục · Cần rà ${value.now} · Rà sau ${value.later} · ${value.changed} đã sửa"
        })
    }

    private fun menu(anchor: View) {
        val popup = PopupMenu(this, anchor)
        val choices = mutableListOf<Pair<String, () -> Unit>>()
        if (editing) choices.addAll(listOf("Tách tại con trỏ" to { split() }, "Ghép vào mục…" to { saveThen { chooseMerge() } },
            "Xóa mục" to { remove() }, "Bỏ phần chưa lưu" to {
                main.removeCallbacks(autoSave)
                val reset: () -> Unit = { if (opened == null) showList() else showEditor(opened) }
                if (saving) afterSave = reset else reset()
            }))
        choices.addAll(listOf("Thêm mục mới" to { saveThen { showEditor(null) } },
            "Hoàn tác" to { history(false) }, "Làm lại" to { history(true) },
            "Xuất bản sửa để gửi lại" to { saveThen { exportPicker(false) } },
            "Xuất toàn bộ JSONL" to { saveThen { exportPicker(true) } },
            "Nhập tệp hiệu đính" to { saveThen { importPicker() } },
            "Cách dùng" to { AlertDialog.Builder(this).setTitle("Hiệu đính trên điện thoại")
                .setMessage("Chọn Cần rà bây giờ, Rà sau, Tất cả chưa rà hoặc Đã rà để lọc theo mức ưu tiên; Ngẫu nhiên mở một mục trong danh sách đang chọn. Tìm và chạm một mục để sửa. Thay đổi tự lưu sau khi ngừng gõ; nút Lưu và Trước/Tiếp cũng lưu ngay.\n\nP0 là lỗi nghiêm trọng, P1 đầu mục không chắc, P2 nghĩa/ranh giới yếu, P4 đồng âm, P5 bình thường. Đặt con trỏ trong giải nghĩa rồi chọn Tách để tạo mục riêng. Ghép cho phép chọn mục nhận; có Hoàn tác/Làm lại.\n\nChạm Xuất để lưu tệp JSON chỉ chứa các bản sửa. Gửi tệp đó để cập nhật dữ liệu và build lại app. Xuất toàn bộ JSONL dùng để sao lưu hoặc nhập ngay vào bản đọc.\n\nBản Admin có dữ liệu riêng, giữ bản làm việc qua các lần cập nhật APK.")
                .setPositiveButton("Đóng", null).show() }))
        choices.forEachIndexed { index, choice -> popup.menu.add(0, index, index, choice.first) }
        popup.setOnMenuItemClickListener { choices[it.itemId].second(); true }
        popup.show()
    }

    private fun exportPicker(full: Boolean) {
        val stamp = SimpleDateFormat("yyyyMMdd-HHmm", Locale.ROOT).format(Date())
        val intent = Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
            .setType(if (full) "application/x-ndjson" else "application/json")
            .putExtra(Intent.EXTRA_TITLE, if (full) "tu-dien-viet-full-$stamp.jsonl" else "tu-dien-viet-hieu-dinh-$stamp.json")
        try { startActivityForResult(intent, if (full) 2002 else 2001) }
        catch (_: android.content.ActivityNotFoundException) { toast("Điện thoại không có trình lưu tệp.") }
    }

    private fun importPicker() {
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
            .putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/json", "text/plain", "application/octet-stream"))
        try { startActivityForResult(intent, 2003) }
        catch (_: android.content.ActivityNotFoundException) { toast("Điện thoại không có trình chọn tệp.") }
    }

    @Deprecated("Document picker compatibility with Android 6+")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != RESULT_OK || requestCode !in 2001..2003) return
        val uri = data?.data ?: return
        val progress = AlertDialog.Builder(this).setMessage(if (requestCode == 2003) "Đang nhập hiệu đính…" else "Đang xuất tệp…")
            .setCancelable(false).show()
        background({
            if (requestCode == 2003) contentResolver.openInputStream(uri)!!.bufferedReader(Charsets.UTF_8).use { store!!.importPatch(it) }
            else contentResolver.openOutputStream(uri, "wt")!!.bufferedWriter(Charsets.UTF_8).use {
                if (requestCode == 2002) store!!.exportDictionary(it) else store!!.exportPatch(it)
            }
        }, { count ->
            progress.dismiss(); toast("Đã ${if (requestCode == 2003) "nhập" else "xuất"} $count mục.")
            val id = opened?.id
            if (requestCode == 2003 && id != null) open(id) else refreshStats()
            if (!editing) search()
        }, { error -> progress.dismiss(); toast(error.message ?: "Không xử lý được tệp.") })
    }

    override fun onPause() { if (::headword.isInitialized) save(reportErrors = false); super.onPause() }

    override fun onSaveInstanceState(state: Bundle) {
        state.putBoolean("editing", editing)
        state.putString("query", query.text.toString()); state.putBoolean("modified", modified.isChecked); state.putBoolean("inBody", inBody.isChecked); state.putBoolean("noted", noted.isChecked); state.putString("queue", queueMode)
        if (editing) {
            state.putString("editing_id", draftId)
            state.putString("draft", JSONObject().put("headword", headword.text.toString()).put("body", body.text.toString())
                .put("source", source.text.toString()).put("note", note.text.toString()).put("page", page.text.toString())
                .put("homonym", homonym.text.toString()).put("eligible", eligible.isChecked).put("reviewed", reviewed.isChecked).toString())
        }
        super.onSaveInstanceState(state)
    }

    override fun onDestroy() {
        main.removeCallbacksAndMessages(null)
        worker.execute { store?.close() }; worker.shutdown()
        super.onDestroy()
    }

    @Deprecated("Compatibility with Android 6–12")
    @SuppressLint("GestureBackNavigation")
    override fun onBackPressed() = goBack()
    private fun goBack() {
        if (!editing) { finish(); return }
        if ((opened != null || headword.text.isNotBlank() || body.text.isNotBlank()) && runCatching { draft() }.isFailure) {
            AlertDialog.Builder(this).setTitle("Phần đang nhập chưa hợp lệ")
                .setMessage("Bạn có thể tiếp tục sửa hoặc về danh sách và bỏ phần chưa lưu.")
                .setPositiveButton("Tiếp tục sửa", null).setNegativeButton("Về danh sách") { _, _ ->
                    if (saving) afterSave = { showList() } else showList()
                }.show()
        } else saveThen { showList() }
    }

    private fun <T> background(task: () -> T, done: (T) -> Unit, failed: (Exception) -> Unit = { toast(it.message ?: "Không xử lý được dữ liệu.") }) {
        if (worker.isShutdown) return
        worker.execute {
            try { val value = task(); main.post { if (!isDestroyed && !isFinishing) done(value) } }
            catch (error: Exception) { main.post { if (!isDestroyed && !isFinishing) failed(error) } }
        }
    }

    private inner class RowsAdapter : BaseAdapter() {
        override fun getCount() = rows.size
        override fun getItem(position: Int) = rows[position]
        override fun getItemId(position: Int) = position.toLong()
        override fun getView(position: Int, recycled: View?, parent: ViewGroup): View {
            val view = recycled ?: layoutInflater.inflate(android.R.layout.simple_list_item_2, parent, false)
            val row = rows[position]; val entry = row.entry
            view.minimumHeight = dp(76)
            view.findViewById<TextView>(android.R.id.text1).apply {
                val priority = "P${entry.priority}"
                text = "$priority · " + entry.headword + (if (entry.homonym > 0) " (${entry.homonym})" else "") + if (row.changed) "  ✎" else ""
                textSize = 21f; typeface = Typeface.SERIF
            }
            view.findViewById<TextView>(android.R.id.text2).apply {
                val note = entry.adminNote.replace('\n', ' ').trim()
                val flags = entry.reviewFlags.joinToString(", ").replace('_', ' ')
                text = (if (entry.reviewed) "✓ Đã rà · " else "") +
                    (if (flags.isNotEmpty()) "Cờ: ${flags.take(100)} · " else "") +
                    (if (note.isNotEmpty()) "Ghi chú: ${note.take(140)} · " else "") + entry.body.replace('\n', ' ').take(150)
                maxLines = 2; textSize = 13f; ellipsize = android.text.TextUtils.TruncateAt.END
            }
            return view
        }
    }

    private fun field(parent: LinearLayout, name: String, limit: Int, lines: Int = 1): EditText {
        parent.addView(label(name, 13f))
        return input(name, limit).apply {
            minLines = lines; gravity = Gravity.TOP
            inputType = android.text.InputType.TYPE_CLASS_TEXT or if (lines > 1) android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE else 0
            if (lines == 1) setSingleLine(true)
            parent.addView(this, LinearLayout.LayoutParams(-1, -2))
        }
    }
    private fun input(hint: String, limit: Int) = EditText(this).apply { this.hint = hint; textSize = 17f; minHeight = dp(48); filters = arrayOf(InputFilter.LengthFilter(limit)) }
    private fun column(padding: Int) = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(padding), dp(4), dp(padding), dp(4)) }
    private fun row() = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
    private fun label(text: String, size: Float) = TextView(this).apply { this.text = text; textSize = size; setPadding(0, dp(5), 0, dp(5)) }
    private fun button(text: String, action: (View) -> Unit) = Button(this).apply { this.text = text; isAllCaps = false; minHeight = dp(48); minWidth = dp(48); setPadding(dp(7), 0, dp(7), 0); setOnClickListener(action) }
    private fun weight() = LinearLayout.LayoutParams(0, -2, 1f)
    private fun color(attr: Int) = android.util.TypedValue().also { theme.resolveAttribute(attr, it, true) }.data
    private fun dp(value: Int) = (value * resources.displayMetrics.density).toInt()
    private fun toast(value: String) { Toast.makeText(this, value, Toast.LENGTH_LONG).show() }
    private fun hideKeyboard() { (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(root.windowToken, 0) }
    private fun watcher(action: () -> Unit) = object : TextWatcher {
        override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) = Unit
        override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) = action()
        override fun afterTextChanged(s: Editable?) = Unit
    }
}
