# Stockfish Review

Ứng dụng desktop Windows viết bằng Python để học khai cuộc, nhập PGN và xem lại nước đi với Stockfish. Giao diện dùng Tkinter; kho khai cuộc dùng dữ liệu [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0).

## Tính năng

- Nhập PGN hoặc đồng bộ tối đa 10 ván công khai đã kết thúc từ Chess.com PubAPI.
- Xem lại từng nước, thử nhánh khác trên bàn cờ và xem đánh giá Stockfish.
- Học khai cuộc theo họ, nhánh và biến; luyện tập, kiểm tra kiến thức và lưu tiến độ.
- Tùy chọn nhận diện bàn cờ từ ảnh chụp cửa sổ Windows. Kết quả phụ thuộc chất lượng ảnh và bộ quân; khi ảnh không đủ rõ, ứng dụng không thể bảo đảm khôi phục mọi nước đã bị bỏ lỡ.
- Lưu ván và danh sách yêu thích trên máy; xóa các PGN không yêu thích sau 30 ngày.
- Thống kê cá nhân từ lịch sử ván đã kết thúc: kết quả theo màu quân, nhịp cờ, khai cuộc và tháng. Nút cam **Thống kê cá nhân** có thể đồng bộ toàn bộ lịch sử công khai qua Chess.com PubAPI. Lịch sử này lưu riêng trong `data/personal_history/<tên-tài-khoản>` để xem lâu dài; quy tắc xóa PGN 30 ngày của `data/games` không tác động tới nó. Kết quả là thống kê mô tả, không phải điểm Advanced Stats hay độ chính xác của Chess.com. Ứng dụng độc lập, không liên kết với Chess.com.
- Trong **Thống kê cá nhân**, chọn nhịp cờ để xem Elo, Elo đối thủ, khai cuộc, các biến, số nước còn trong kho khai cuộc và ván tương ứng. Nút **Phân tích thêm 5 ván bằng Stockfish** xử lý từng đợt ở luồng nền, lưu kết quả từng ván để tiếp tục lần sau, và hiển thị rõ số ván/nước đã phân tích theo khai cuộc, nước bắt/chiếu, trung cuộc khác và tàn cuộc. Hai nhóm trung cuộc là phép chia gần đúng theo hành động trên bàn; app không gán điểm so với người cùng Elo nếu chưa có dữ liệu đối chứng.
- Nhãn **Tricky Move** màu tím (`!?`) là ước lượng có điều kiện: nước ban đầu thuộc Good/Inaccuracy, có đòn chiến thuật hoặc thí quân, khiến phương án đáp thứ hai của Stockfish kém rõ so với phương án đầu. App không có mô hình xác suất nước đi theo Elo của Chess.com, nên nhãn có thể khác trang gốc.
- Với PGN có ký hiệu NAG (`!`, `?`, `!!`, `??`, `!?`, `?!`), màn hình xem lại hiển thị nhãn gốc bên cạnh đánh giá riêng của app để đối chiếu. Nước phong cấp thấp có thể được nhận Brilliant khi việc phong hậu thay thế làm giảm mạnh điểm kỳ vọng. Các nhãn nguồn chỉ có ở những nước PGN thực sự đánh dấu.

Nhãn nước đi và độ chính xác là **ước lượng của ứng dụng**, không phải kết quả chính thức của Chess.com. Không dùng phân tích Stockfish trong một ván trực tuyến với người thật đang diễn ra; xem [Fair Play của Chess.com](https://support.chess.com/en/articles/8568369-what-do-i-need-to-know-about-fair-play-on-chess-com).

## Chạy từ mã nguồn

Yêu cầu Windows, Python 3.14 và Stockfish cho Windows.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe stockfish_review.py
```

Đặt `stockfish.exe` trong `engine/` cạnh mã nguồn, hoặc chọn tệp engine trong ứng dụng. Mặc định ứng dụng lưu dữ liệu trong `data/` cạnh mã nguồn. Để dùng nơi khác, đặt biến môi trường `STOCKFISH_REVIEW_HOME` trỏ tới thư mục chứa `data/` và `engine/`. Biến này cũng áp dụng cho bản EXE.

## Kiểm thử và đóng gói

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -q
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\build_exe.bat
```

Mỗi lần build tạo một bản riêng trong `release-builds/`, nên có thể build khi bản cũ vẫn đang mở. Giữ thư mục `_internal` cạnh EXE. Script build chạy `--self-test` (cần `engine/stockfish.exe`), rồi mới cập nhật `current_release.txt` và shortcut Desktop. `run.bat` mở bản EXE đã kiểm tra; nếu chưa build sẽ mở bằng Python.

Mỗi lần push hoặc tạo pull request, GitHub Actions chạy bộ kiểm thử trên Windows. Xem [thiết kế và giới hạn hiện tại](docs/architecture.md), [lịch sử phát triển](docs/history.md) và [nguồn hình quân](pieces/ATTRIBUTION.txt).

## Cấu trúc mã

| Thành phần | Vai trò |
| --- | --- |
| `stockfish_review.py` | Giao diện và điều phối phiên làm việc |
| `analysis_core.py` | Chạy Stockfish, phân tích và phân loại nước |
| `live_capture.py`, `board_locator.py` | Chụp, tìm và nhận diện bàn cờ |
| `opening_guide.py`, `opening_school.py` | Hướng dẫn và bài học khai cuộc |
| `chesscom_import.py`, `local_store.py` | Nhập ván và lưu dữ liệu cục bộ |
| `tests/` | Kiểm thử logic, ảnh mẫu và các tình huống phục hồi |

Ứng dụng độc lập; không liên kết hay được Chess.com bảo trợ.
