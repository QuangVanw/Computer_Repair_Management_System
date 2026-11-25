# Computer Repair Management

RepairDesk quản lý tiếp nhận, sửa chữa máy tính, linh kiện, thanh toán và bảo hành. Ứng dụng dùng Flask, SQLAlchemy, Flask-Login, Flask-WTF, Alembic, Bootstrap 5 và Chart.js. MySQL/MariaDB trong XAMPP lưu toàn bộ dữ liệu nghiệp vụ và ảnh thiết bị.

## Cài đặt trên Windows với VS Code và XAMPP

1. Cài Python 3.12, VS Code và XAMPP. Bật **MySQL** trong XAMPP Control Panel. Nếu dùng phpMyAdmin, bật thêm **Apache**.
2. Trong phpMyAdmin, chạy nội dung `scripts/create_database.sql` để tạo schema. Tại **User accounts**, tạo tài khoản `repair_app` cho máy chủ `127.0.0.1`, đặt mật khẩu riêng, rồi cấp quyền trên **riêng** schema `computer_repair`. Có thể cấp quyền tạo/sửa bảng và chỉ mục cho tài khoản chạy migration. Tài khoản ứng dụng khi vận hành thường chỉ cần SELECT, INSERT, UPDATE và DELETE.
3. Mở thư mục `computer-repair-management` trong VS Code. Chạy các lệnh sau từ PowerShell của VS Code.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
```

Nếu Python chưa nằm trong PATH, dùng đường dẫn đến `python.exe` lúc tạo venv, hoặc dùng `py -3.12 -m venv .venv` nếu đã cài Python Launcher. Không cần chạy Activate.ps1.

4. Điền chuỗi vừa sinh vào `SECRET_KEY` trong `.env`. Cập nhật `DB_USER`, `DB_PASSWORD` và `DB_PORT` theo XAMPP. Nếu mật khẩu chứa ký tự đặc biệt, dùng cú pháp chuỗi có dấu nháy của dotenv. `PDF_FONT` mặc định trỏ tới Arial trên Windows. Đổi đường dẫn nếu máy sử dụng font Unicode khác có hỗ trợ tiếng Việt.
5. Khởi tạo bảng và tạo **một trong hai** bộ tài khoản.

```powershell
.\.venv\Scripts\python.exe -m flask --app app db upgrade
.\.venv\Scripts\python.exe -m flask --app app create-admin
```

Để thử cả bốn vai trò trên cơ sở dữ liệu mới, thay `create-admin` bằng `seed-demo`. Lệnh sẽ hỏi mật khẩu và tạo `demo_admin`, `demo_reception`, `demo_tech`, `demo_customer`, một khách hàng, một phiếu đã phân công, một linh kiện và một dịch vụ.

6. Khởi chạy và mở `http://127.0.0.1:5000`.

```powershell
.\.venv\Scripts\python.exe -m flask --app app run
```

Máy chủ trên phục vụ phát triển cục bộ. Khi triển khai qua HTTPS, đặt `COOKIE_SECURE=1`. Bootstrap, biểu tượng và Chart.js tải từ CDN. Kết nối Internet cần thiết để tải đầy đủ các tài nguyên giao diện đó.

## Quy trình nghiệp vụ

| Vai trò | Thao tác |
| --- | --- |
| Admin | Quản lý tài khoản, toàn bộ phiếu và các nghiệp vụ nội bộ |
| Nhân viên tiếp nhận | Quản lý hồ sơ, dịch vụ, kho, tiếp nhận và phân công, gửi báo giá, ghi nhận duyệt, thu tiền, bàn giao, bảo hành và báo cáo |
| Kỹ thuật viên | Xem phiếu được giao, kiểm tra, soạn báo giá, thêm ghi chú, xác nhận linh kiện đã dùng và xác nhận hoàn thành |
| Khách hàng | Xem phiếu, ảnh và chứng từ của hồ sơ liên kết, duyệt báo giá của mình |

1. Tạo hồ sơ khách hàng. Nếu cần cấp cổng khách hàng, tại **Tài khoản**, chọn vai trò **Khách hàng** và liên kết đúng hồ sơ.
2. Tiếp nhận thiết bị và tải lên tối đa bốn ảnh. Mã phiếu được tạo tự động. Trang tra cứu công khai hiển thị trạng thái theo mã phiếu.
3. Phân công kỹ thuật viên. Kỹ thuật viên bắt đầu kiểm tra, thêm dịch vụ và linh kiện, rồi chuyển phiếu sang **Báo giá**. Nhân viên tiếp nhận gửi phiếu sang **Chờ duyệt** để khách hàng duyệt. Nhân viên cũng có thể ghi nhận phê duyệt tại quầy. Phiếu có thể quay lại kiểm tra để cập nhật báo giá, hoặc hủy trước khi bắt đầu sửa.
4. Khi đang sửa, kỹ thuật viên xác nhận từng dòng linh kiện đã dùng. Thao tác ghi sổ xuất kho và cập nhật tồn trong cùng giao dịch. Kho đánh dấu tồn thấp khi tồn thực tế bằng hoặc thấp hơn ngưỡng.
5. Khi hoàn thành, hệ thống tạo hóa đơn từ các dòng báo giá. Nhân viên ghi nhận từng lần thu bằng tiền mặt hoặc chuyển khoản. Bàn giao sau khi thanh toán đủ. Thời hạn bảo hành mặc định bắt đầu từ ngày bàn giao và dùng số ngày dài nhất trong các dịch vụ trên phiếu.
6. Trang chi tiết có PDF tiếp nhận và PDF hóa đơn. Trang bảo hành lọc phiếu còn hạn hoặc hết hạn. Excel có hai bảng dữ liệu cho phiếu tiếp nhận và thanh toán trong kỳ. Doanh thu là tổng số tiền đã thu theo ngày thanh toán. Các mốc thời gian nghiệp vụ dùng UTC+7.

## Cấu trúc mã nguồn

| Đường dẫn | Nội dung |
| --- | --- |
| `app/auth.py` | Xác thực, đổi mật khẩu và quản lý tài khoản |
| `app/desk.py` | Hồ sơ khách hàng và danh mục dịch vụ |
| `app/repairs.py` | Tiếp nhận, tiến độ, báo giá, ảnh, thanh toán và bảo hành |
| `app/stock.py` | Danh mục linh kiện và sổ giao dịch kho |
| `app/reports.py` | Tổng quan, báo cáo, Excel và PDF |
| `app/models.py`, `migrations/` | Mô hình ORM và phiên bản schema |
| `app/templates/`, `app/static/` | Giao diện Bootstrap, Chart.js và tương tác |
| `tests/` | Kiểm thử Pytest và Selenium |

Một khách hàng có nhiều phiếu và tối đa một tài khoản cổng khách hàng. Phiếu có một kỹ thuật viên, nhiều mục báo giá, ảnh, lịch sử và tối đa một hóa đơn. Hóa đơn có thể có nhiều lần thanh toán. Sổ kho lưu cả điều chỉnh thủ công và xuất kho liên kết với phiếu. Cập nhật tiến độ, số dư và tồn kho dùng khóa dòng InnoDB. Khóa duy nhất ngăn ghi trùng yêu cầu thanh toán và điều chỉnh kho. Giá lưu theo số nguyên VND. Mật khẩu băm bằng scrypt của Werkzeug.

## Kiểm thử

```powershell
.\.venv\Scripts\python.exe -m pytest -q
$env:RUN_SELENIUM = "1"
.\.venv\Scripts\python.exe -m pytest -q -m browser
```

Kiểm thử mặc định dùng SQLite trong thư mục tạm. Selenium dùng Google Chrome và ChromeDriver thông qua Selenium Manager. Selenium Manager có thể cần truy cập Internet để tải driver tương thích.

Để chạy trên XAMPP, tạo một schema trống **riêng** có hậu tố `_test`, dùng tài khoản kiểm thử chỉ có quyền trên schema đó. Bộ kiểm thử chạy migration và dọn các bảng của mình sau từng ca. Dùng URL đã mã hóa ký tự đặc biệt trong mật khẩu và chạy cả bộ kiểm thử nếu muốn kết hợp Selenium với XAMPP.

```powershell
$env:TEST_DATABASE_URL = "mysql+pymysql://repair_test:YOUR_TEST_PASSWORD@127.0.0.1:3306/computer_repair_test?charset=utf8mb4"
.\.venv\Scripts\python.exe -m pytest -q
Remove-Item Env:TEST_DATABASE_URL
Remove-Item Env:RUN_SELENIUM -ErrorAction SilentlyContinue
```

## Thay đổi cấu trúc bảng

Sau khi chỉnh ORM, tạo revision bằng `flask --app app db migrate -m "Mo ta"`, đọc và rà soát file sinh ra rồi áp dụng bằng `flask --app app db upgrade`. Dùng bản sao lưu khi nâng cấp cơ sở dữ liệu đang sử dụng.