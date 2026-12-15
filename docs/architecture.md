# Kiến trúc và hướng phát triển

## Luồng dữ liệu

1. Người dùng nhập PGN, đồng bộ ván đã kết thúc, đi thử trên bàn, hoặc chọn vùng ảnh cửa sổ.
2. `python-chess` giữ bàn cờ và kiểm tra nước hợp lệ. Với ảnh chụp, `live_capture.py` nhận diện vị trí quân rồi cố nối vào lịch sử đã biết. Vị trí ảnh chỉ cho biết quân hiện tại, không thể tự suy ra chắc chắn quyền nhập thành hay toàn bộ nước đã bỏ lỡ.
3. `analysis_core.py` quản lý phiên Stockfish và trả về điểm, biến và nhãn. Giao diện dùng tác vụ nền để tính toán không chặn vòng lặp Tkinter.
4. `local_store.py` quản lý cài đặt, ván yêu thích và thời hạn PGN; thư mục dữ liệu được xác định bởi `app_paths.py`.

## Ranh giới và kiểm chứng

- Phân loại nước đi là heuristic dựa trên đánh giá máy, không sao chép thuật toán riêng của Chess.com.
- Nhận diện ảnh là thành phần dễ sai nhất khi thay bộ quân, màu ô, tỉ lệ màn hình hoặc ảnh bị che. Bộ kiểm thử gồm ảnh tổng hợp và ảnh mẫu; cần thêm một tập ảnh được gắn nhãn và đo precision/recall trên từng bộ quân.
- Bộ kiểm thử hiện chạy bằng `unittest` trên Windows. CI không cần engine ngoài; self-test của bản EXE cần Stockfish cục bộ.
- `stockfish_review.py` còn là một tệp giao diện lớn. Bước cấu trúc tiếp theo là tách state/điều phối khỏi widget, rồi kiểm thử các chuyển trạng thái mà không tạo cửa sổ Tk.

## Ưu tiên kỹ thuật tiếp theo

1. Tạo bộ dữ liệu ảnh chụp gắn nhãn và phép đo tốc độ, độ chính xác nhận diện theo từng theme.
2. Tách phần quản lý phiên, lưu ván và tác vụ nền khỏi giao diện Tkinter.
3. Thêm kiểm thử tích hợp cho Stockfish bằng bản engine cố định trong môi trường CI.
4. Đo độ trễ từ ảnh mới đến vị trí bàn cờ và từ nước đi đến đánh giá, công bố số liệu cùng cấu hình máy thử.
