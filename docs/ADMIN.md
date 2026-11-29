# Hiệu đính trên điện thoại

## Bốn bước sử dụng

1. Cài **`dist/tu-dien-viet-admin.apk`**. Tên trên máy: **Từ điển Việt Admin**;
   ID `vn.offline.tudien.admin`, cài song song với bản đọc, Android 6.0 trở lên.
2. Chọn **Cần rà bây giờ**, **Rà sau**, **Tất cả chưa rà**, **Đã rà** hoặc
   **Mọi mục** để lọc theo mức ưu tiên; **Ngẫu nhiên** mở một mục trong danh sách
   đang chọn. Tìm một từ có dấu/không dấu, chạm để mở và sửa **Đầu mục**,
   **Giải nghĩa**, số đồng âm, nguồn, trang hoặc ghi chú hiệu đính.
3. Bản sửa tự lưu sau khoảng một giây ngừng gõ, khi rời app và khi chuyển mục.
   Có nút **Lưu** để lưu ngay. **Trước/Tiếp** duyệt theo danh sách; mở lại app
   tiếp tục mục đang sửa. Bộ lọc **Đã sửa** giúp xem lại các mục có thay đổi.
4. Chạm **Xuất**, chọn nơi lưu tệp `tu-dien-viet-hieu-dinh-….json`, rồi gửi tệp
   đó để cập nhật dữ liệu và build lại APK. Có thể xuất nhiều lần trong quá trình sửa.

## Hàng đợi ưu tiên

- **Cần rà bây giờ:** P0 lỗi nghiêm trọng (mục dài, đầu mục nhiễu), P1 đầu mục
  không chắc, P2 nghĩa/ranh giới yếu. Đây là 3.905 mục trong bộ hiện tại.
- **Rà sau:** P4 chỉ có cờ đồng âm và P5 bình thường; 32.959 mục.
- **Có ghi chú:** 1.472 gợi ý cụ thể cho các mục chưa tự sửa.
- Danh sách hiển thị `P0`–`P5`, cờ OCR, ghi chú và dấu `✎` cho mục đã sửa.
  **Ngẫu nhiên** lấy một mục trong hàng đợi đang chọn để kiểm tra nhanh.

## Sửa lỗi ranh giới mục

- **Thêm mục:** nút `+ Thêm` hoặc menu `⋮` → **Thêm mục mới**.
- **Tách:** đặt con trỏ ngay trước phần cần tách trong giải nghĩa, nhấn
  **Tách tại con trỏ**, nhập đầu mục mới. Phần trước và phần sau thành hai mục
  riêng; các nghĩa đánh số trong phần sau được giữ chung. Dùng cách này cho
  các trường hợp như “ăn bám” bị dính vào “ăn”.
- **Ghép:** nhấn **Ghép…**, tìm và chọn mục nhận. Nội dung của hai mục được giữ
  trong phần nghĩa của mục nhận, sau đó có thể chỉnh lại đoạn nối.
- **Xóa mục:** menu `⋮` → **Xóa mục**. **Hoàn tác/Làm lại** áp dụng cả sửa, thêm,
  tách, ghép và xóa.
- **Bỏ phần chưa lưu** trả phần đang nhập về bản đã lưu gần nhất.
- Các mục đồng âm được sửa riêng. Nếu đổi đầu mục trùng tên và số đồng âm với
  mục khác, chọn số đồng âm khác như 1, 2… để giữ cả hai mục.

## Lưu, sao lưu và cập nhật Admin

Bản làm việc SQLite nằm trong vùng dữ liệu riêng của Admin. Cài đè APK cùng
khóa ký giữ bản làm việc và các bản sửa hiện có; dữ liệu đi kèm APK chỉ được
dùng để tạo bản làm việc lần đầu. Bản debug hiện tại dùng khóa ký mới: hãy xuất
dữ liệu, gỡ bản cũ rồi cài APK mới. Nên giữ các tệp xuất để sao lưu ngoài điện thoại.

- **Xuất** tạo tệp JSON gọn chứa toàn bộ các thay đổi đang có so với dữ liệu
  ban đầu của bản làm việc, gồm cả mục mới và mục xóa. Tệp sau bao gồm các sửa
  trước chưa bị hoàn tác; cứ gửi tệp mới nhất của cùng bản làm việc.
- **Nhập tệp hiệu đính** trong menu phục hồi các bản sửa từ loại tệp JSON này.
- **Xuất toàn bộ JSONL** tạo từ điển đầy đủ với nội dung hiện hành. Có thể dùng
  làm bản sao dữ liệu hoặc nhập vào bản đọc qua Cài đặt → Nhập bộ từ điển JSONL.
- Dòng trạng thái **Đã lưu trên điện thoại** cho biết bản sửa đã vào SQLite.
  Nếu có lỗi, thông báo **Chưa lưu** nằm ngay phía trên các ô nhập.

## Nhận tệp và build lại tại máy build

```bash
python3 -B tools/apply_mobile_edits.py "/duong/dan/tu-dien-viet-hieu-dinh.json"
bash tools/build.sh :app:testLocalDebugUnitTest :app:lintLocalDebug :app:assembleLocalDebug
python3 -B tools/export_apk.py --variant local --type debug
```

Công cụ chọn JSONL mới nhất của luồng điện thoại, hoặc bản xuất workbench khi
chưa nhận lần nào. Có thể chỉ định `--input /path/entries.jsonl` để bắt đầu từ
bộ dữ liệu tương ứng với bản Admin được cài.

Đầu ra chính:

```text
data/mobile/entries.corrected.jsonl       nguồn chuẩn cho các lần build tiếp
data/mobile/workspaces/WORKSPACE_ID.json  trạng thái lần xuất đã nhận
data/mobile/backups/                     bản sao nguồn trước mỗi lần áp dụng
app/src/main/assets/dictionary.sqlite    dữ liệu được đóng gói vào APK local/Admin
```

Mỗi tệp có ID bản làm việc, revision, ID mục từ ổn định, bản trước và bản sau.
Công cụ giữ các trường không liên quan và dấu vết OCR; tệp cùng revision có thể
áp dụng lại, tệp cũ hơn bị từ chối. Các lần xuất sau và thao tác Hoàn tác trên
điện thoại được đối chiếu với lần đã nhận trước đó. Nếu cùng một trường đã được
sửa khác ở nơi khác, công cụ báo mục xung đột trước khi ghi đầu ra.

`data/mobile` và dữ liệu sách riêng được loại khỏi gói source công khai.

## Build bản Admin

```bash
bash tools/build.sh --admin
python3 -B tools/export_apk.py --variant admin --type debug
```

Bản có dữ liệu riêng dùng chung assets sách với flavor local. Trong archive
source công khai, flavor Admin dùng bộ từ CC0 được sinh từ JSONL.

## Kiểm tra native trên Android

Test SQLite dùng instrumentation SDK có sẵn, không cần AndroidX. Test tạo database
riêng trong cache của gói test và kiểm tra lưu/mở lại, FTS, tách, undo/redo và
export/import. Sau khi build `:app:assembleAdminDebugAndroidTest`, chạy trên thiết bị thử:

```bash
adb install -r app/build/outputs/apk/admin/debug/app-admin-debug.apk
adb install -r app/build/outputs/apk/androidTest/admin/debug/app-admin-debug-androidTest.apk
adb shell am instrument -w vn.offline.tudien.admin.test/vn.offline.tudien.AdminStoreInstrumentation
```
