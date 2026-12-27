# Phiên review đang triển khai

Trong VM/máy chủ ảo hóa: http://192.168.122.18:8765.
Đây là IP NAT của VM, không phải địa chỉ LAN của máy chủ.

Tiến trình hiện do **systemd người dùng** quản lý, unit `tudien-review.service`,
lắng nghe `0.0.0.0:8765`, tự khởi động lại khi lỗi. Không dùng `server.pid` cũ để
quản lý phiên này.

```bash
systemctl --user status tudien-review.service
systemctl --user restart tudien-review.service
journalctl --user -u tudien-review.service -f
systemctl --user stop tudien-review.service
```

Database làm việc: `data/review/workbench.sqlite`. Các thao tác đã lưu được giữ
qua restart. Token phiên hiện được giữ trong môi trường unit để trang đang mở
không phải đổi phiên khi tiến trình tự chạy lại.

Hàng chờ **Nghi ngờ chính tả** dùng từ điển tiếng Việt cục bộ; từ gợi ý chỉ được
áp dụng khi bấm chọn. Các lỗi dấu cách/dấu câu cơ học có nút sửa nhanh. Bản sao
trước lần thêm cột chính tả:
`data/review/backups/workbench-before-spelling-live-20261213.sqlite`.

Unit cố định tại `/opt/tu-dien-viet/data/review/tudien-review.service`, đã link và
enable trong systemd người dùng. Unit khởi động cùng user manager; muốn chạy ngay
khi VM boot dù chưa đăng nhập thì cần quản trị viên bật lingering cho user `k`.

Để máy khác trong LAN truy cập, chạy tunnel này **trên host chứa VM**:

```bash
ssh -fNT -o ExitOnForwardFailure=yes \
  -L 0.0.0.0:8765:127.0.0.1:8765 k@192.168.122.18
```

Sau đó mở `http://IP_LAN_CUA_HOST:8765` trên máy khác; nếu host có firewall thì
cho phép TCP 8765 trên host. Tunnel cần thiết lập lại khi host/SSH khởi động lại.
Dịch vụ không có tài khoản đăng nhập; người truy cập được có thể dùng các chức
năng hiệu đính.
