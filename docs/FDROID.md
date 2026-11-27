# Chuẩn bị F-Droid

## Đã có

- Mã nguồn AGPL-3.0-or-later, bản đầy đủ trong `LICENSE`, phạm vi ở `NOTICE`.
- Bản `fdroid` chỉ đóng gói dữ liệu từ vựng/hướng dẫn CC0 do dự án biên soạn mới.
- Database sinh từ JSONL trong Gradle bằng Python 3.11+ chuẩn; không cần OCR,
  PyMuPDF, Pillow hay bất kỳ dữ liệu sách riêng nào để build bản này.
- Mô tả fastlane `vi` / `en-US`, changelog, metadata template.
- Không có quảng cáo, analytics, SDK độc quyền hay quyền Internet. Giọng đọc là
  API hệ thống, chọn giọng Việt ngoại tuyến đã cài; chức năng này là tùy chọn.
- Release để chưa ký cho quy trình F-Droid. Không xuất khóa ký debug trong source.
- `dependenciesInfo` tắt trong APK/bundle.

## Build

```bash
bash tools/build.sh --fdroid
python3 tools/export_apk.py --variant fdroid --type release
python3 tools/export_source.py
```

Đầu ra:

```text
dist/tu-dien-viet-fdroid-unsigned.apk
dist/tu-dien-viet-source.tar.gz
```

Kho nguồn công khai có thể dựng trực tiếp:

```bash
./gradlew :app:assembleFdroidRelease
```

Thiết lập JDK 17 và Android SDK qua môi trường của máy build. F-Droid dùng toolchain
của họ; không cần chạy `bootstrap.py` trong build recipe. Các dependency Gradle lấy
từ Google Maven, Maven Central và plugin portal theo các phiên bản được khóa.

## Khi có kho mã công khai

```bash
python3 tools/prepare_fdroid.py \
  --repo https://HOST/OWNER/REPOSITORY.git \
  --commit FULL_COMMIT_HASH \
  --application-id io.github.OWNER.tudien
```

Thay URL, commit và namespace bằng giá trị thật; OWNER trong Application ID cần
đổi thành phần tên hợp lệ, viết thường. File tạo ra tại `dist/fdroid/APP_ID.yml`,
dựa trên template `fdroid/*.yml.in`. Không có các giá trị thật thì template chưa
phải metadata để nộp.

`vn.offline.tudien` hiện là ID phát triển, không phải tuyên bố sở hữu tên miền.
Khi có kho/tài khoản công khai, chọn ID duy nhất gắn với người duy trì. Recipe
truyền `-PfdroidApplicationId=...` cho flavor F-Droid; bản local giữ ID cũ để không
làm mất ghi chú đã có. Có thể chuyển dữ liệu cá nhân bằng xuất/nhập bản sao lưu.

Sau khi công bố source và bản phát hành, người duy trì cần làm theo quy trình
Request for Packaging của F-Droid, cung cấp mô tả/ảnh chụp thực và xem xét các tiêu
chí chất lượng, duy trì dự án của họ. Chuẩn bị build recipe không bảo đảm được nhận.

Tài liệu tham chiếu:

- https://f-droid.org/docs/Inclusion_Policy/
- https://f-droid.org/docs/Build_Metadata_Reference/

## Ranh giới dữ liệu

Giấy phép code không cấp lại quyền phân phối cuốn Hoàng Phê. Root HTML/PDF,
`app/src/main/assets`, `data/samples`, `data/processed`, `data/review` và báo cáo
riêng được bỏ khỏi source công khai. Bộ từ riêng vẫn có thể nhập trên điện thoại
bằng JSONL qua Android document picker.

`export_source.py` xuất theo danh sách thư mục nguồn cho phép, không dựa đơn thuần
vào việc người dùng nhớ xóa file riêng. Archive có wrapper, source, license, bộ từ
CC0 và mọi script cần cho bản F-Droid; không có SDK/cache hoặc APK dựng sẵn.
