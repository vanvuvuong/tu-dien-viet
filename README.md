# Từ điển Việt · 0.3.0

Ứng dụng Android **6.0+**, Kotlin + giao diện Android có sẵn + SQLite.
Mã nguồn **AGPL-3.0-or-later**. Bộ từ vựng mở và hướng dẫn biên soạn lại: **CC0-1.0**.

## Hiệu đính ngay trên điện thoại · bản Admin

Cài `dist/tu-dien-viet-admin.apk` song song với bản đọc. Tìm từ, chạm vào để sửa
đầu mục/giải nghĩa/nguồn/trang/ghi chú; bản sửa tự lưu offline. Có thêm, tách tại
con trỏ, ghép vào mục khác, xóa và hoàn tác/làm lại. Nhấn **Xuất** để lưu tệp JSON
hiệu đính rồi gửi lại để build APK mới. Hướng dẫn: [docs/ADMIN.md](docs/ADMIN.md).

```bash
bash tools/build.sh --admin
python3 -B tools/export_apk.py --variant admin --type debug
```

## Trong ứng dụng

- Tra có dấu / không dấu, tìm trong nghĩa; duyệt chỉ mục A–Z có phân biệt A/Ă/Â,
  D/Đ, O/Ô/Ơ, U/Ư và bao gồm các dấu thanh tương ứng. Cuộn để tải tiếp danh sách.
- **Từ của ngày**; thẻ khám phá có ba nút **Quay lại · Ngẫu nhiên · Tiếp theo**.
  Quay lại theo lịch sử đã xem, Ngẫu nhiên nhảy sang từ khác, Tiếp theo đi tiếp
  trong lịch sử hoặc theo thứ tự danh sách. Vuốt tiến/lùi và nhớ vị trí sau khi mở lại.
- Menu có biểu tượng cho lịch sử, từ đã lưu, ngẫu nhiên, ghi chú và cài đặt.
- **Cài đặt**: thanh cỡ chữ, sáng/tối, giọng đọc hệ thống, chỉ mục, nhập từ điển,
  sao lưu/khôi phục ghi chú và từ đã lưu.
- **Ghi chú** theo đầu mục, tách khỏi nội dung từ điển; có tìm trong ghi chú.
- **Nội dung và cấu tạo**: 23 chữ viết tắt đã đối chiếu, bảng chữ cái, cách sắp xếp,
  đồng âm, định nghĩa, chú thích, chuyển chú, ví dụ và dấu hoa thị.
- Bản local có phần I–V của bản sách (bản đọc hiệu đính/trình bày lại), cùng nguyên
  văn OCR trang PDF 10–16 để đối chiếu.
- Các trang hướng dẫn, bảng viết tắt và giấy phép có nút **Quay lại** về danh sách trước.
- Đọc thành tiếng chọn **giọng Việt ngoại tuyến đã cài trong điện thoại**.
  Nút **Đọc giải nghĩa / Dừng đọc** nằm cạnh nội dung; tự đọc chỉ đọc đầu mục.
  Chuyển từ hoặc đưa app xuống nền sẽ dừng lượt đọc cũ. App không tự tải giọng
  và không yêu cầu quyền Internet hay quyền bộ nhớ chung.

## Build và lấy APK

Linux x86-64: cần Python 3.11+, `curl`, `unzip`. Bộ JDK/SDK/Gradle và cache được
cài trong thư mục dự án, lần đầu cần mạng để tải công cụ.

```bash
bash tools/build.sh
python3 tools/export_apk.py
```

Nếu có bộ OCR riêng tại `app/src/main/assets`, lệnh mặc định build bản local:

```text
dist/tu-dien-viet.apk
```

Bản source công khai không kèm dữ liệu riêng; lệnh mặc định khi đó build bản
fdroid debug bằng bộ từ vựng CC0. Khóa thử nằm trong `.tooling/debug.keystore`;
giữ khóa để các lần build debug sau cài đè và giữ dữ liệu cá nhân.

## Hiệu đính nhanh trên trình duyệt

```bash
python3 tools/review.py --host 0.0.0.0 --port 8765 \
  --pdf "/duong/dan/Từ điển Tiếng Việt.pdf" --background
```

Mở `http://IP-MAY:8765`. Giao diện có ba cột: **danh sách nhóm → sửa nghĩa → scan**.
Tự lưu bản sửa trong SQLite riêng, duyệt nhóm đồng âm một lần; có tách/ghép mục,
hoàn tác/làm lại, để sau và xuất JSONL + SQLite vào bản local của app.

- `Ctrl S`: lưu; `Ctrl Enter`: duyệt nhóm và tiếp; `Alt ↑/↓`: đổi nhóm.
- Để cập nhật tiến trình đã chạy mà giữ phiên trình duyệt: thêm `--restart` cùng
  `--background` và cùng cổng/PDF/thư mục làm việc.
- Mở cổng firewalld khi truy cập từ máy khác: xem [hướng dẫn hiệu đính](docs/REVIEW_WORKBENCH.md).

Chi tiết: [docs/REVIEW_WORKBENCH.md](docs/REVIEW_WORKBENCH.md).

## Bản F-Droid và giấy phép

```bash
bash tools/build.sh --fdroid
python3 tools/export_apk.py --variant fdroid --type release
python3 tools/export_source.py
```

Kết quả release là **APK chưa ký**, để F-Droid build và ký bằng quy trình của họ.
Bản này sinh database từ `data/open/entries.jsonl` trong lúc build bằng thư viện
chuẩn Python; không dùng SQLite dựng sẵn, PDF hay OCR của sách riêng.

Metadata mẫu và mô tả tiếng Việt/Anh đã có. Cần URL kho mã công khai và commit thật
để tạo metadata nộp: [docs/FDROID.md](docs/FDROID.md). Việc chuẩn bị recipe không
đồng nghĩa đã được F-Droid tiếp nhận.

`LICENSE` và `NOTICE` áp dụng cho mã nguồn, không cấp phép lại sách, OCR và ghi chú
của người dùng. Nguồn công khai xuất bằng `export_source.py` loại các dữ liệu riêng,
APK, khóa ký và cache công cụ.

## Dữ liệu OCR riêng

Bản trích hiện có 36.776 mục nháp, chưa hiệu đính đủ theo 39.924 mục ghi trong sách.
Tệp đầu vào và bản scan gốc được giữ nguyên. Độ tin cậy OCR cao vẫn có thể sai chữ.
Bản local 0.2.3 dùng dữ liệu xuất từ màn hiệu đính, có 36.779 mục sau khi khôi phục
riêng “ăn bám”, “cậu ấm” và “cây”; sáu nghĩa của “cây” vẫn ở cùng một mục.
Các bản sửa đã lưu được giữ lại trong `data/review/export/entries.corrected.jsonl`.

```bash
python3 tools/importer/extract_hocr.py "/duong/dan/Từ điển Tiếng Việt.html" \
  --pdf "/duong/dan/Từ điển Tiếng Việt.pdf"
python3 tools/importer/import_ocr.py data/processed/entries.jsonl \
  --name "Hoàng Phê 2003 · OCR nháp chưa hiệu đính" --dataset-id hoang-phe-2003
```

Công cụ tách ảnh dùng các gói trong `tools/importer/requirements.txt`; bản F-Droid
không cần chúng. Định dạng nhập: [DATA_FORMAT.md](docs/DATA_FORMAT.md).
Nguồn và kết quả đối chiếu: [OCR_REVIEW.md](docs/OCR_REVIEW.md).

## Kiểm tra

```bash
python3 -B -m unittest discover -s tools/importer -v
python3 -B -m unittest discover -s tools/tests -v
bash tools/build.sh
```

Có thêm `tools/test_review_browser.py` cho Playwright (cài riêng, không đưa vào APK)
để kiểm tra toàn bộ thao tác hiệu đính trên bộ dữ liệu thử tách biệt.
Kết quả và giới hạn môi trường: [docs/VERIFICATION.md](docs/VERIFICATION.md).
