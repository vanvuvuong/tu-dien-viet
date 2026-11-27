# Định dạng dữ liệu nhập

Bộ nhập hiện nhận **JSONL đã tách mục từ** hoặc JSON dạng mảng / `{ "entries": [...] }`.
Nguồn hOCR của bản scan này được xử lý bằng `extract_hocr.py`: đọc tọa độ hai cột,
lọc chữ dẫn trang và đối chiếu nét đậm trên ảnh PDF. Xem README để chạy bộ tách.
JSON/ALTO từ công cụ khác cần bộ đọc riêng theo cấu trúc thật.

Mỗi dòng JSONL là một mục:

```json
{"headword":"điện thoại","body":"d. Nội dung giải nghĩa.\nVí dụ: ...","page":100,"eligible":true}
```

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `headword` | Có | Đầu mục, giữ nguyên dấu |
| `body` | Có | Toàn bộ nghĩa, ví dụ và chú thích; xuống dòng bằng `\n` |
| `homonym` | Không | Số nguyên không âm, mặc định 0; các mục đồng âm phải khác số |
| `page` | Không | **Số trang PDF, bắt đầu từ 1**, không phải số trang in trên sách |
| `source` | Không | Tên nguồn; mặc định bằng `--name` |
| `eligible` | Không | Boolean, mặc định `true`; `false` vẫn tra được nhưng không lên thẻ / từ của ngày |
| `id` | Không | Chuỗi duy nhất; nếu thiếu, được tạo ổn định từ dataset, đầu mục và số đồng âm |

Ví dụ hai mục đồng âm:

```json
{"headword":"án","homonym":1,"body":"d. Bàn cao và hẹp mặt.","page":22}
{"headword":"án","homonym":2,"body":"d. Nội dung về vụ án...","page":22}
```

Ứng dụng hiển thị hai mục trong cùng một trang nghĩa. Hai từ khác dấu, ví dụ
`an` và `án`, vẫn là hai đầu mục; chỉ khóa tìm kiếm không dấu mới giống nhau.

## Sinh database

Tại thư mục dự án:

```bash
python3 tools/importer/import_ocr.py /duong/dan/entries.jsonl \
  --name "Từ điển tiếng Việt · Hoàng Phê 2003" \
  --dataset-id hoang-phe-2003
bash tools/build.sh
```

Đầu ra: `app/src/main/assets/dictionary.sqlite` và `dictionary.json` chứa checksum,
thông tin nguồn, số mục và số đầu mục. Không dùng `--sample` với dữ liệu đầy đủ.

Để khôi phục bộ mẫu:

```bash
python3 tools/importer/import_ocr.py data/samples/entries.jsonl \
  --name "Mẫu thử · trích đoạn Hoàng Phê 2003" --dataset-id sample --sample
```

### Quy tắc quan trọng

- File UTF-8; hỗ trợ dấu dạng tổ hợp và UTF-8 BOM.
- Nội dung nghĩa giữ dấu và xuống dòng; chỉ đầu mục / khóa tìm được chuẩn hóa.
- Đầu mục trùng cùng số đồng âm bị báo lỗi, không âm thầm ghi đè.
- Sửa nội dung giải nghĩa không làm đổi ID tự sinh.
- Database dùng SQLite và FTS4 tương thích Android 6, không yêu cầu FTS5.
- Database mới được đóng gói lại trong APK. App tự mở phiên bản dữ liệu mới dựa
  trên checksum; từ đã lưu và lịch sử nằm riêng trong SharedPreferences.
- Yêu thích và lịch sử tham chiếu đầu mục đã chuẩn hóa. Nếu đổi chính tả đầu mục,
  mục cũ sẽ không tự chuyển sang tên mới; cần bổ sung ánh xạ khi có nhu cầu sửa tên.
