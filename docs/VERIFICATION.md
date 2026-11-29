# Kiểm tra các bản phát hành

## 2026-11-28 — đối chiếu tham chiếu OCR

- Đối chiếu 36.864 đầu mục OCR với vntk (31.327 mục) và minhqnd v2.0.0
  (70.511 từ tiếng Việt); 5.469 đầu mục vẫn chưa có trong tham chiếu.
- Áp dụng **1.891 sửa đầu mục + 14 cắt khoảng trắng/dấu OCR = 1.905 mục**, giữ
  nguyên trạng thái `unreviewed`; mọi nhóm đồng âm được đổi cùng lúc. Bộ lọc
  theo đầu mục chính xác tránh trường hợp `sối`→`sồi` làm đổi nhầm `sốI`.
- Gắn **1.472 ghi chú `[Cao]`** cho các mục chưa tự sửa; thêm bộ lọc **Có ghi
  chú** và hiển thị ghi chú trong Admin. Ghi chú không tự đánh dấu đã rà.
- Admin có menu **Cần rà bây giờ / Rà sau / Tất cả chưa rà / Đã rà / Mọi mục**,
  sắp theo P0–P5, nút **Ngẫu nhiên** trong hàng đợi và nhãn ưu tiên/cờ ở danh sách.
- `dictionary.sqlite`: 36.864 mục, 33.989 đầu mục, FTS và `integrity_check=ok`;
  không có trùng `(normalized,homonym)`. SHA-256 tệp:
  `cad2a7cef65f1c55ce8a05707cc823c55100b4cb37526919435c825b8b883b99`.
  Dữ liệu có `priority`/`review_flags`: **3.905 mục cần rà bây giờ**,
  **32.959 mục rà sau**, 1.472 ghi chú ưu tiên cao.
- `assets/dictionary.json` đã được cập nhật đúng SHA-256 của
  `assets/dictionary.sqlite` sau khi gắn ghi chú; kiểm tra trực tiếp trong cả hai
  APK đều khớp.
- APK Admin sha256 `a8f2ddbfdd9caa83d8b0097f257ceeb29c07618f044bf7736d47c2cc311127e3`;
  APK local sha256 `c3d9f3e1c4779b1ff2895aefd23e50b995a08c3ec5a40d663ad0002888eb6d9e`.
  Cả hai ký v1/v2, version 0.3.0/code 6.
- **34 test công cụ + 9 test importer + 5 test AdminEntry** thành công; build
  Admin/local, AndroidTest và lint thành công. Chưa chạy được UI trên thiết bị
  vì không có `adb`/AVD.
- Bản sao lưu trước/sau nằm trong `~/tu-dien-viet-backups/`. Khóa debug mới
  buộc xuất dữ liệu Admin và gỡ bản cũ trước khi cài APK mới.


## 0.3.0 — bản Admin trên điện thoại

- APK Admin **0.3.0/code 6**, 36.779 mục; ID riêng
  `vn.offline.tudien.admin`, nhãn **Từ điển Việt Admin**, launcher `AdminActivity`.
- `aapt2` xác nhận `minSdk=23`, `targetSdk=36`; APK Admin ký v1/v2 hợp lệ cho
  Android 6 và không khai báo quyền Internet/bộ nhớ chung.
- **20 unit tests Kotlin Admin** (4 tests model sửa/tách/ghép/validation + 16 tests
  nền); **16 tests** trên mỗi bản local/fdroid; thành công.
- **28 tests công cụ + 8 tests importer**: thành công. 8 tests mobile kiểm tra
  tách mục/sáu nghĩa, nhiều đợt xuất, hoàn tác, idempotency, revision cũ, xung đột,
  giữ thay đổi không liên quan, khôi phục mục xóa cùng dấu vết scan, và CLI → SQLite/FTS.
- Build và Lint `adminDebug`, `localDebug`, `fdroidRelease`: thành công.
  Lint Admin **0 lỗi, 59 cảnh báo**; hai bản đọc 0 lỗi, 44 cảnh báo mỗi bản.
- `assembleAdminDebugAndroidTest`: thành công. Test instrumentation dùng SDK
  platform, tạo workspace riêng trong cache, kiểm tra SQLite thật, mở lại dữ liệu,
  FTS, tách, undo/redo, bộ lọc đã sửa và export/import.
- **Chưa chạy được instrumentation/UI trên thiết bị**: `adb devices` không có
  thiết bị kết nối; AVD API 23 vẫn không khởi động được trong môi trường build.
  Các unit/Python tests không thay thế kiểm tra native. Lệnh thử thiết bị và
  hướng dẫn thao tác nằm ở [ADMIN.md](ADMIN.md).
- Gói source có code Admin và công cụ nhận tệp điện thoại, loại dữ liệu mobile/
  workbench/sách riêng; clean-build F-Droid được ghi trong report ở `dist`.

## 0.2.3 — khôi phục ranh giới mục từ OCR

- **8 tests importer + 20 tests công cụ/dữ liệu/phát hành**: thành công. Tests mới
  kiểm tra biến dạng `đp.`, số thứ tự nghĩa, mất một phần/toàn bộ đầu mục,
  phần nối trang, giữ bản sửa cha, không ghi đè bản sửa con, revision và undo/redo.
- `testLocalDebugUnitTest`, `lintLocalDebug`, `assembleLocalDebug`,
  `testFdroidDebugUnitTest`, `lintFdroidRelease`, `assembleFdroidRelease`: thành công.
  Các unit tests Kotlin vẫn có 16 tests trên mỗi flavor; Lint 0 lỗi.
- Đối chiếu scan PDF 28, 133, 144: nhận dạng đúng “ăn bám”, “cậu ấm”, “cây” và
  “cáy” (loài cua). Ranh giới/sửa cụ thể được lưu trong file dữ liệu riêng.
- Kiểm tra database hiệu đính trước/sau: thêm đúng **3 mục**, phần nghĩa/ghi chú
  của hai mục cha đã sửa và trạng thái duyệt của mọi mục cũ được giữ nguyên.
  Có bản backup `data/review/workbench.before-boundaries-20261120T145302554269Z.sqlite`.
- API review đang chạy tìm được từng mục mới, không cần khởi tạo lại workbench.
- SQLite local `PRAGMA integrity_check`: `ok`; **36.779 mục, 33.923 đầu mục**.
  “cây” có một mục giữ đủ các nghĩa 1–6 và dòng nối trang 145; phần chữ OCR còn
  cần rà và chưa được tự đánh dấu đã duyệt.
- APK local **0.2.3/code 5** dùng dữ liệu xuất từ phiên hiệu đính hiện hành.
  Bản F-Droid tiếp tục dùng bộ từ CC0, tách khỏi các bản sửa của sách riêng.

## 0.2.2 — giọng đọc, quay lại và điều hướng thẻ

- **16 unit tests Kotlin trên mỗi flavor** `localDebug` và `fdroidDebug`:
  7 tests nền, 3 tests hủy/đổi phiên TTS và 6 tests Back/Next/Random, khôi phục
  nhánh forward, thay bộ dữ liệu, danh sách rỗng/một từ và giới hạn lịch sử.
- **7 tests importer + 17 tests công cụ/dữ liệu/phát hành**: thành công.
- `testLocalDebugUnitTest`, `lintLocalDebug`, `assembleLocalDebug`,
  `testFdroidDebugUnitTest`, `lintFdroidRelease`, `assembleFdroidRelease`: thành công.
- Lint cả hai bản: **0 lỗi, 44 cảnh báo**, chủ yếu chuỗi giao diện, kiểu nút,
  bố cục và khuyến nghị compatibility/build versions.
- APK local: **0.2.2/code 4**, 10,60 MiB, `minSdk=23`, `targetSdk=36`,
  chữ ký v1/v2 đã kiểm tra cho Android 6; không có quyền Internet/bộ nhớ chung.
- APK F-Droid release chưa ký: 90 mục CC0. Build lại offline từ archive sạch và
  đối chiếu APK unsigned được ghi trong `dist/fdroid-clean-build.json`.
- `tools/smoke_android.py` đã cập nhật luồng ba nút, khôi phục lịch sử và nút
  Quay lại/Back hệ thống của hướng dẫn. Cờ `--speech` thêm kiểm tra đọc/dừng,
  đổi thẻ và xuống nền; cần giọng Việt ngoại tuyến được cài trên AVD riêng.
  Script đã qua kiểm tra CLI; chưa chạy được luồng native vì giới hạn emulator.
- Người dùng xác nhận bản 0.2.1 sử dụng khá ổn và đã truy cập được màn hiệu đính
  qua LAN. Các sửa TTS/điều hướng 0.2.2 cần thử tiếp trên điện thoại.

### Thử nhanh bản 0.2.2 trên điện thoại

1. Trong Ngẫu nhiên, nhấn Tiếp theo, nhảy Ngẫu nhiên, rồi Quay lại và Tiếp theo;
   đóng/mở app để kiểm tra giữ đúng từ và nhánh lịch sử.
2. Với giọng Việt ngoại tuyến đã cài, chạm Đọc giải nghĩa rồi chuyển từ: giọng cũ
   phải dừng. Thử chạm lại để dừng và đưa app xuống nền khi đang đọc hoặc đang
   khởi tạo giọng lần đầu. Bật tự đọc chỉ được đọc đầu mục của từ mới.
3. Mở Nội dung và cấu tạo → một phần hoặc Bảng chữ viết tắt → Quay lại/Back;
   danh sách trước phải còn nguyên. Thử thêm Trang OCR → trang cụ thể → quay lại
   hai cấp và Giấy phép → toàn văn → Quay lại.

## 0.2.1 — phân biệt điều hướng và mô tả

- Các lựa chọn mở tiếp dùng nút thật, khung/màu nhấn, icon, chevron và ripple.
- Áp dụng cho Nội dung và cấu tạo, trang OCR, giấy phép, lịch sử, từ đã lưu và ghi chú.
- Ô chỉ mục có viền/nhãn tra cứu; bảng viết tắt là thông tin, không nhận nhấn mở.
- `testLocalDebugUnitTest`, `lintLocalDebug`, `assembleLocalDebug`,
  `lintFdroidRelease`, `assembleFdroidRelease`: thành công.
- Build không thay cho xác nhận giao diện trên thiết bị thật. Giới hạn emulator
  ở dưới vẫn áp dụng. Báo cáo clean-build được cập nhật trong `dist`.

## Kiểm tra chức năng nền 0.2.0

## Đã chạy thành công

- **7 unit tests Kotlin**, chạy với cả `localDebug` và `fdroidDebug`: Unicode và
  khóa tìm tiếng Việt, tiền tố chỉ mục có đủ dấu thanh nhưng phân biệt A/Ă/Â và
  D/Đ, câu truy vấn FTS4, chia đoạn TTS, thứ tự thẻ, lựa chọn từ của ngày và múi giờ.
- **7 tests bộ nhập/tách OCR**: đồng âm, FTS4, ID ổn định, dữ liệu không hợp lệ,
  chữ lạ, dòng dẫn trang gộp chung đoạn và nghĩa nối trang.
- **17 tests công cụ/dữ liệu/phát hành**: bảng 23 ký hiệu, các phần I–V của sách
  local, dữ liệu CC0, archive không kèm file riêng và tái lập, metadata F-Droid,
  API qua Host thật, phiên sửa, revision, gom hàng chờ, tách/ghép, undo/redo,
  xuất database và giữ nguyên nguồn gốc.
- **Browser end-to-end bằng Chromium/Playwright** trên dữ liệu thử riêng: tự lưu,
  tách mục, undo/redo, duyệt nhóm đồng âm, phím tắt, tìm không dấu, xuất SQLite,
  bố cục màn hẹp và không sửa tệp nguồn. Không có lỗi JavaScript được ghi nhận.
- Mở dữ liệu thật trên trình duyệt qua IP máy: ảnh scan cắt/khoanh vùng tải được,
  ba cột hiển thị đầy đủ; có ảnh `dist/review-workbench.png`.
- Android Lint của `localDebug` và `fdroidRelease`: **0 lỗi**, còn 39 cảnh báo
  về chuỗi giao diện, bố cục đơn giản và compatibility/build versions.
- `assembleLocalDebug` và `assembleFdroidRelease`: thành công.
- APK local: version 0.2.0/code 2, `minSdk=23`, `targetSdk=36`, chữ ký v1/v2 hợp lệ,
  không yêu cầu quyền Internet/bộ nhớ chung. Có query dịch vụ TTS hệ thống.
- APK local có 36.776 mục OCR nháp, phần sách I–V, OCR trang 10–16 và bảng 23 ký hiệu.
- APK F-Droid có 90 mục CC0; không có `book_guide_local.json` hoặc
  `book_guide_ocr.json`. Cả hai có đủ giấy phép và NOTICE trong assets.
- Bản đầy đủ AGPL đối chiếu văn bản GNU; nội dung CC0 đối chiếu registry SPDX.

## Kiểm chứng source công khai

`tools/check_fdroid_build.py` xuất archive theo whitelist, giải nén vào thư mục
sạch rồi gọi Gradle **offline** với toolchain/cache đã chuẩn bị. Công cụ kiểm tra
database CC0 sinh từ source, loại dữ liệu sách riêng và kiểm tra cấu hình
Application ID riêng cho F-Droid. Kết quả mỗi lần chạy được ghi tại:

```text
dist/fdroid-clean-build.json
```

Archive có timestamp/owner chuẩn hóa để cùng source cho cùng file `.tar.gz`.
So sánh SHA APK unsigned giữa thư mục làm việc và thư mục sạch được ghi trong
report; không suy ra từ việc chỉ compile thành công.

## Dữ liệu OCR

`PRAGMA integrity_check` của database local: `ok`.
Ba mục “ánh sáng”, “ánh sáng lạnh”, “áp đảo” còn đúng một mục thật; dòng dẫn có
nhật ký loại, nghĩa nối trang được giữ. Tìm không dấu được “ngôn ngữ”, “điện thoại”,
“cài đặt”. Dữ liệu là bản nháp, chưa có tuyên bố hiệu đính đủ toàn cuốn.

## Giới hạn chưa xác nhận

Emulator Android 6/API 23 trên máy build kết thúc với **SIGSEGV (-11) trước khi
cài/mở app**, kể cả khi thử bản emulator khác và software CPU. Máy build chưa
chạy được kiểm tra native cho picker, ghi chú và TTS; phản hồi dùng app bản 0.2.1
đến từ điện thoại người dùng. Browser test ở trên là test công cụ hiệu đính,
không thay cho test ứng dụng Android.

`tools/smoke_android.py` chuẩn bị luồng thử native trên AVD riêng `emulator-5580`;
chức năng TTS cần giọng Việt ngoại tuyến thực sự đã cài trên thiết bị.

Server review đã kiểm tra lắng nghe `0.0.0.0:8765`, truy cập HTTP bằng IP và giữ
phiên trình duyệt khi restart. Mở firewall/NAT từ bên ngoài cần quyền quản trị
mạng của máy chủ; phiên build không có sudo không mật khẩu để thực hiện bước đó.
