# Đối chiếu và rà soát OCR

## Nguồn và cách trích

- HTML là hOCR Tesseract 5.5.4: có trang, đoạn, dòng, tọa độ và độ tin cậy từng từ.
- Không có thông tin in đậm / in nghiêng / gạch dưới đáng tin trong HTML.
- Ảnh gốc trong PDF được dựng theo đúng kích thước tọa độ hOCR. Độ dày nét chữ
  được đo trên các hộp từ, hiệu chuẩn riêng theo cột để phân biệt đầu mục với thân bài.
- Từ loại / dấu chuyển chú giúp xác định ranh giới. Trường hợp không có từ loại
  dùng bằng chứng nét đậm mạnh hơn, cùng chữ cái của chương trong mục lục PDF.
- Dòng nối sang cột / trang sau được gắn vào mục hiện hành. Các phần sau “Láy:”
  được giữ trong nghĩa thay vì tự tạo mục mới.
- Không dùng một danh sách chính tả để loại từ. Văn bản OCR được giữ nguyên;
  sửa lỗi chữ cần đối chiếu bản scan, không chỉ dựa vào điểm tin cậy.

## Ba trường hợp người dùng chỉ ra

| Chữ dẫn trang | Trang PDF | Tọa độ đầu trang trong hOCR | Kết quả |
|---|---:|---|---|
| ánh sáng | 23 | `[1348,55,1513,94]` | Loại dòng dẫn; giữ một mục thật ở cuối cột phải |
| ánh sáng lạnh | 24 | `[81,21,813,62]` (gộp với số trang 8) | Loại dòng dẫn; giữ mục thật bên dưới |
| áp đảo | 25 | `[1380,45,1502,84]` | Loại dòng dẫn dù chung đoạn OCR với “áo nước” |

Đã kiểm tra trên kết quả thực:

- Mỗi tên trên còn đúng một mục trong dữ liệu trích.
- “ánh sáng” giữ cả phần giải nghĩa nối sang đầu trang 24.
- “áp đảo” giữ phần nối đầu trang 26; “áp đặt” được tách thành mục kế tiếp.
- “áo nước” không bị xóa theo dòng dẫn chung đoạn.
- Một số trang có dòng dẫn thấp hơn vùng mép cố định: bộ lọc xét thêm căn lề và
  việc đầu mục được lặp bên dưới, thay vì tăng vùng cắt và làm mất thân bài.

## Khôi phục các mục bị gộp — 0.2.3

- “ăn bám” ở trang PDF 28 là mục riêng. OCR đọc `đg.` thành `đp.`, khiến bộ tách
  cũ không nhận ranh giới. Bộ nhận từ loại nay chấp nhận biến dạng này để tách mục,
  vẫn giữ văn bản OCR để đối chiếu; bản sửa cụ thể được ghi riêng.
- “cậu ấm” và “cây” ở cuối trang PDF 144 là hai mục riêng sau “cậu”. hOCR mất chữ
  `cậu` của đầu mục thứ nhất và toàn bộ đầu mục `cây`; không thể khôi phục chỉ từ
  chữ OCR. Đã đối chiếu scan, lưu ranh giới theo ID dòng và khôi phục từ dấu vết gốc.
- “cây” giữ chung các nghĩa 1–6, gồm phần nối sang trang 145; các số nghĩa không
  tạo đầu mục mới. Phần nghĩa còn lỗi OCR, tiếp tục nằm trong hàng cần rà.
- Mục loài cua ở trang PDF 133 là “cáy”, được sửa đầu mục để không gộp với “cây”.
- Giữ nguyên phần nghĩa/ghi chú/trạng thái của các mục cha người dùng đã hiệu đính.
  Chỉ bổ sung ba mục thiếu và sửa đầu mục đã đối chiếu; có lịch sử hoàn tác/làm lại.

Bản hiệu đính hiện có **36.779 mục, 33.923 đầu mục** trong
`data/review/export/entries.corrected.jsonl` và database local. JSONL trích thô ở
`data/processed/entries.jsonl` giữ nguyên để phiên review tiếp tục kiểm tra nguồn.

Các ranh giới riêng lưu tại `data/corrections/boundaries.json` (không xuất trong
source công khai). Áp dụng lại với JSONL trích thô hiện có và workbench cùng nguồn:

```bash
python3 -B tools/repair_boundaries.py data/corrections/boundaries.json \
  --assets app/src/main/assets
```

Công cụ tạo backup SQLite nhất quán trước khi sửa, kiểm tra ID/nội dung dòng và
revision, lấy các mục bị mất từ `original` thay vì ghép lại vào phần cha đã sửa.
Chạy lại không ghi đè nội dung mục con đã hiệu đính. Các mục khôi phục được đặt
chưa duyệt để rà phần chữ; đầu mục và ranh giới đã được xác nhận bằng scan.

## Kết quả trích thô tại `data/processed/entries.jsonl`

| Chỉ số | Số lượng |
|---|---:|
| Trang PDF xử lý | 17–1187 |
| Mục nháp (bao gồm các mục đồng âm tách riêng) | 36.776 |
| Đầu mục sau gom chuỗi giống nhau | 33.920 |
| Đầu mục đủ điều kiện chọn làm thẻ | 27.786 |
| Mục có cờ cần rà | 7.553 |
| Dòng / phần chữ dẫn và hình trang trí đã loại, có nhật ký | 3.213 |
| Đoạn đầu không gắn được vào mục nào | 0 |

Sách ghi 39.924 mục từ. **36.776 chưa phải kết quả khôi phục đầy đủ hoặc chính xác
toàn bộ cuốn sách.** Một số đầu mục có thể còn bị gộp với nghĩa, bị nhận sai hoặc
bị tách nhầm. Cờ rà soát là gợi ý kỹ thuật, không thay thế việc đọc bản gốc; mục
không có cờ vẫn có thể sai chữ. Ví dụ OCR đọc “á khôi” thành “á khỏi” dù điểm tin
cậy cao — đây là lỗi spellcheck thông thường cũng khó phát hiện.

Mỗi mục giữ `lines` (trang, cột, ID dòng, bbox, văn bản gốc). Nhật ký loại dòng nằm
riêng để có thể kiểm tra / khôi phục. Các mục thiếu phần nghĩa có thông báo rõ và
không được chọn làm từ của ngày / thẻ ngẫu nhiên.

## Rà và sửa tiếp

1. Mở `data/reports/review.csv` để lọc theo trang hoặc loại cờ.
2. Đối chiếu trang PDF; dùng `review.jsonl` khi cần xem dấu vết từng dòng.
3. Sửa `headword`, `body`, `homonym`, `eligible` trong bản JSONL đã hiệu đính.
4. Xuất từ workbench hoặc chạy `import_ocr.py` với JSONL đã hiệu đính để sinh
   SQLite mới, rồi build APK. Bản local hiện hành dùng JSONL trong `data/review/export`.

`homonym_or_ocr_collision` gồm cả từ đồng âm hợp lệ và những chuỗi bị OCR đọc
trùng nhau. Các mục đều được giữ riêng, không ghi đè hoặc gộp mất nghĩa.

Khi đổi tên đầu mục, cần rà lại số đồng âm để tránh hai dòng có cùng đầu mục và
cùng `homonym`. Bộ nhập sẽ báo lỗi nếu gặp trường hợp đó.
