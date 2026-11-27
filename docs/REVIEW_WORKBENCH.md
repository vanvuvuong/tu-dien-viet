# Hiệu đính nhanh

## Mở công cụ

```bash
python3 tools/review.py --host 0.0.0.0 --port 8765 \
  --pdf "/duong/dan/Từ điển Tiếng Việt.pdf" --background
```

Truy cập bằng IP máy trên cổng 8765. `--host` là địa chỉ lắng nghe; `0.0.0.0`
không phải địa chỉ để máy khác gõ vào trình duyệt. Với mạng VM/NAT cần chuyển tiếp
cổng ở lớp mạng bên ngoài nếu truy cập từ Internet.

Trên Fedora/firewalld, người có quyền root mở cổng:

```bash
sudo firewall-cmd --zone=public --add-port=8765/tcp
sudo firewall-cmd --permanent --zone=public --add-port=8765/tcp
```

Dịch vụ mạng hiện không có tài khoản đăng nhập. Phiên giao diện dùng token cùng
nguồn để gửi thao tác sửa; đây không phải cơ chế xác thực người dùng. Người truy
cập được dịch vụ có thể dùng các chức năng hiệu đính.

Để chạy chỉ trên máy, đặt `--host 127.0.0.1`. Các tham số thêm:

| Tham số | Mặc định |
|---|---|
| `--input` | `data/processed/entries.jsonl` |
| `--workdb` | `data/review/workbench.sqlite` |
| `--assets` | `app/src/main/assets` — dữ liệu bản local |
| `--port` | 8765 |

## Cách rà gọn hơn CSV

1. Hàng **Cần rà** gom theo đầu mục và ưu tiên lỗi cấu trúc / đầu mục chưa chắc.
2. Hàng **Chỉ đồng âm** chỉ chứa các nhóm không còn lỗi khác đang chờ rà. Các mục
   cùng đầu từ được đặt cạnh nhau để đọc và duyệt một lần, không tự gộp mất nghĩa.
3. Chạm **Đối chiếu scan**: ảnh được cắt tới vùng mục; đỏ đánh dấu dòng đầu,
   xanh nhạt khoanh phần nghĩa. Có chuyển trang PDF và xem toàn trang / phóng to.
4. Sửa đầu mục, số đồng âm, nghĩa và ghi chú hiệu đính ngay trong ô. Giao diện tự
   lưu sau khi ngừng gõ; chỉ chuyển mục khi bản sửa đã lưu được.
5. **Duyệt nhóm & tiếp** đánh dấu cả nhóm đang xem và chuyển sang nhóm sau.
6. **Để sau** tách việc chưa rõ khỏi hàng chính. **Bỏ mục** là trạng thái có thể
   khôi phục, không xóa nguồn ban đầu.

### Lỗi cắt mục

- **Ghép vào mục trước**: nối nội dung và dấu vết dòng vào mục trước theo thứ tự
  sách, đồng thời đánh dấu mục bị ghép là đã bỏ. Có thể hoàn tác.
- **Tách tại con trỏ**: đặt con trỏ trong nghĩa ở đầu phần cần tách, nhập đầu mục
  mới. Mục mới có ID riêng và giữ nguồn đối chiếu.
- **So với OCR ban đầu**: mở phần gốc để xem lại trước khi sửa; sửa không dùng
  spellcheck để thay từ lạ hoặc tự điền nghĩa.
- Nếu đầu mục bị OCR làm mất hoặc phần con đã được xóa khỏi nghĩa cha khi hiệu
  đính, có thể khôi phục từ các dòng gốc bằng `tools/repair_boundaries.py` với
  danh sách ranh giới đã đối chiếu scan. Công cụ sao lưu database, giữ phần cha
  đã sửa, tạo mục con riêng và ghi lịch sử hoàn tác. Ví dụ đang áp dụng cho
  “ăn bám”, “cậu ấm”, “cây”: [OCR_REVIEW.md](OCR_REVIEW.md).

### Phím tắt

| Phím | Chức năng |
|---|---|
| Ctrl S | Lưu ngay |
| Ctrl Enter | Duyệt nhóm và tiếp |
| Alt ↑ / Alt ↓ | Nhóm trước / sau |
| Ctrl Z / Ctrl Shift Z ngoài ô nhập | Hoàn tác / làm lại thao tác đã lưu |

Trong ô nhập, Ctrl Z giữ chức năng sửa văn bản của trình duyệt.

## Lưu và xuất

- Tệp JSONL đầu vào và PDF không bị sửa. Mọi thay đổi, trạng thái duyệt và lịch sử
  hoàn tác nằm trong `data/review/workbench.sqlite`.
- Mở lại cùng nguồn sẽ tiếp tục phiên đã lưu. Nếu nguồn JSONL đầu vào thay đổi,
  công cụ yêu cầu một `--workdb` mới thay vì ghi đè các bản hiệu đính hiện có.
- Các cửa sổ sửa đồng thời dùng revision; bản cũ bị từ chối ghi đè bản mới.
- Nút **Xuất JSONL + SQLite** tạo `data/review/export/entries.corrected.jsonl` và
  cập nhật `dictionary.sqlite` / `dictionary.json` trong thư mục `--assets`.
- Chạy `bash tools/build.sh` rồi `python3 tools/export_apk.py` để lấy APK local mới.
- Bản F-Droid dùng dữ liệu mở riêng, không lấy kết quả sách riêng từ thư mục này.

Khi cập nhật code server, dùng lại lệnh khởi động với `--restart --background`.
Tiến trình được quản lý sẽ giữ token phiên và database làm việc để trang đang mở
có thể tiếp tục lưu.
