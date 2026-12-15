# Openning learning and moves review in chess

Ứng dụng Python chạy trên Windows để tự đi cả hai bên, đánh giá nước vừa đi và xem lại những ván đã kết thúc. Mã nguồn, Stockfish, môi trường Python, PGN và báo cáo đều nằm trong `D:\Chess`.

Đây là ứng dụng độc lập, không liên kết hay được Chess.com bảo trợ. Ứng dụng dùng [PubAPI công khai](https://support.chess.com/en/articles/9650547-what-is-the-pubapi-and-how-do-i-use-it) để đồng bộ các ván đã kết thúc. Chế độ theo dõi tùy chọn chụp cửa sổ bằng Windows để nhận nước đi đang hiển thị; ứng dụng không đăng nhập, đọc mã trang hay điều khiển bàn cờ trên trang web.

## Cách chạy

1. Cài Python 3.10 trở lên từ [python.org](https://www.python.org/downloads/).
2. Mở PowerShell và cài thư viện trong ổ D:

   ```powershell
   cd D:\Chess
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Tải Stockfish cho Windows từ [trang chính thức](https://stockfishchess.org/download/), giải nén và đặt bản chạy tại `D:\Chess\engine\stockfish.exe`. Stockfish chạy ẩn ở nền. Nếu tệp ở đường dẫn khác, bấm **Chọn tệp…** trong ứng dụng.
4. Chạy một lần lệnh dưới đây để tạo biểu tượng **Stockfish Review** trên Desktop, sau đó nhấp đúp biểu tượng ấy để mở ứng dụng:

   ```powershell
   powershell -ExecutionPolicy Bypass -File D:\Chess\install_desktop_shortcut.ps1
   ```

   Nếu không dùng lối tắt, bạn vẫn có thể nhấp đúp `run.bat` hoặc chạy:

   ```powershell
   .\.venv\Scripts\python.exe stockfish_review.py
   ```

Lối tắt dùng biểu tượng quân mã màu xanh và mở ứng dụng trực tiếp từ ổ D; chương trình và dữ liệu vẫn nằm trong `D:\Chess`. Bản thân tệp `.bat` mang biểu tượng mặc định của Windows.

Bàn cờ, quân và thanh đánh giá tự đổi kích thước theo cửa sổ khi chuyển giữa màn hình laptop và màn hình rời. Ứng dụng kiểm tra vùng làm việc của màn hình đang chứa cửa sổ, tự thu cửa sổ thường nếu vượt mép màn hình và tính lại kích thước bàn cờ khi vùng nội dung thay đổi.

Tên đồng bộ mặc định là **EnergeticCyborg**. Khi bấm **Đồng bộ**, ứng dụng lưu tên vừa tìm vào `D:\Chess\data\settings.json` và tự điền lại khi mở lần sau, kể cả nếu lần tải đó gặp lỗi mạng. Khi mở ứng dụng hoặc bấm **Đồng bộ**, chương trình lấy tối đa **10 ván công khai đã kết thúc gần nhất trong 30 ngày qua**, lưu mỗi ván một lần vào `D:\Chess\data\games`, rồi mở ván mới nhất. Các ván đã lưu từ lần trước vẫn tuân theo quy tắc dọn sau 30 ngày và ngoại lệ yêu thích. Có thể sửa tên ở thanh trên cùng hoặc mở **Ván đã lưu**. Việc tải dùng các lời gọi tuần tự tới API; nếu Chess.com giới hạn truy cập, ứng dụng hiển thị lỗi và vẫn dùng được PGN trên máy. Quyền dùng API không bảo đảm tài khoản sẽ không bao giờ bị hạn chế. Theo [Fair Play của Chess.com](https://support.chess.com/en/articles/8568369-what-do-i-need-to-know-about-fair-play-on-chess-com), không dùng Stockfish để phân tích một ván trên Chess.com khi ván đó còn đang diễn ra.

## Sử dụng

**Theo dõi trực tiếp:** bấm **Theo dõi bàn cờ trên màn hình…**, chọn cửa sổ và bấm **Chụp cửa sổ**. Kéo chuột khoanh sát 8×8 ô trong ảnh xem trước, chọn **Đen ở dưới** nếu cần. Ứng dụng hiện bàn cờ đã đọc cạnh ảnh gốc để bạn so vị trí từng quân; nếu khác, hãy khoanh lại. **Lượt hiện tại** mặc định suy ra từ hai ô tô màu nước trước; nếu không suy ra được, chọn Trắng hoặc Đen. Bấm **Bắt đầu theo dõi**. Nếu thế cờ thay đổi từ lúc xem trước, ứng dụng cập nhật vị trí đã đọc và chờ bạn bấm lại.

Ứng dụng tự tìm mép lưới khi vùng khoanh lệch vài pixel, nhận quân trên bàn cờ nhỏ hoặc dưới mũi tên vàng, rồi chờ ảnh ngừng thay đổi trước khi ghi nước. Có thể bắt đầu từ giữa ván; PGN mới lấy **vị trí quân hiện tại** làm điểm đầu và không tự dựng các nước đã đi trước khi chụp. Luồng chụp giữ các ảnh bàn cờ thay đổi theo thứ tự để xử lý bù khi hai nước cách nhau dưới một giây. Ô đỏ, mũi tên chuột phải và premove chưa thực hiện không được tính là nước cờ.

Nếu ảnh tạm thời chưa rõ, ứng dụng tiếp tục chờ. Khi ảnh bàn cờ rõ nhưng khác vị trí đang theo dõi, ứng dụng tái tạo vị trí quân từ ảnh, kể cả khi đã bỏ lỡ nhiều nước hoặc ván trước kết thúc bằng đầu hàng. Nếu chỉ xác định được quân mà chưa rõ bên tới lượt, bàn cờ vẫn cập nhật nhưng chờ xác định lượt trước khi ghi nước mới hoặc phân tích. Ứng dụng thử nối một hoặc hai nước hợp lệ vào PGN cũ; nếu không nối được, nó giữ PGN cũ và bắt đầu một đoạn mới từ vị trí đang thấy. Không có thao tác lưu riêng khi ván kết thúc hoặc chuyển ván: PGN chỉ cập nhật sau nước đi ứng dụng đã nhận được. Theo dõi tiếp tục trong cùng cửa sổ và tự nhận lại bên Trắng/Đen ở dưới. Bạn có thể lùi nước và đi thử trên nhánh riêng, rồi bấm **Ván trực tiếp** để trở lại bàn đang chụp. PGN nằm trên ổ D; ứng dụng không lưu video liên tục. Nếu cửa sổ đổi kích thước khiến vùng bàn không còn nằm gần vị trí cũ, hãy chọn lại vùng. Bấm **Dừng theo dõi** để ngừng. Chức năng này chỉ chạy trên Windows và dùng Windows Graphics Capture cùng Pillow. Theo Fair Play của Chess.com, chỉ dùng đánh giá trực tiếp khi đấu với bot hoặc luyện tập riêng; ván với người thật chỉ xem lại sau khi kết thúc.

Ảnh xem trước được nén vùng sáng để bớt chói; việc nhận quân tự điều chỉnh theo màu ô trong ảnh chụp, kể cả khi ảnh HDR bị bạc màu. Ứng dụng không thay đổi cài đặt HDR của Windows. Khi phân tích, thanh lợi thế hiện điểm sơ bộ trước; nhãn nước đi xuất hiện sau lượt kiểm tra đầy đủ. Nếu bạn đi tiếp ngay, phép tính cũ được dừng để ưu tiên vị trí mới.

Giao diện nạp danh mục khai cuộc trong nền, hiển thị bàn cờ ngay khi bấm nút chuyển nước và chỉ bắt đầu phân tích sau một khoảng ngắn nếu bạn đã dừng bấm. Stockfish chạy ở mức ưu tiên nền để thao tác chuột và nút vẫn phản hồi khi Full công suất dùng nhiều luồng CPU. Danh sách nước chỉ cập nhật dòng vừa thay đổi trong lúc theo dõi trực tiếp. Thời gian chờ **nhãn đánh giá** vẫn phụ thuộc độ sâu phân tích; đây là phần tính toán riêng với phản hồi của bàn cờ.

Việc cắt ảnh, nhận nước đi và tìm lại vị trí khi bỏ lỡ ảnh chạy trong một luồng nền riêng. Giao diện tiếp tục nhận thao tác khi việc đọc ảnh kéo dài; thời gian Stockfish trả nhãn vẫn phụ thuộc sức máy và thời lượng phân tích đã chọn.

- **Bàn cờ tự đi:** bấm quân rồi bấm ô đích, hoặc giữ chuột trái kéo quân và thả. Bạn đi cả Trắng lẫn Đen. Stockfish chỉ đánh giá nước vừa đi và cập nhật thanh lợi thế; không gợi ý nước tiếp theo trong chế độ này. Thanh giữ mức cũ trong khi Stockfish tính và chuyển mượt khi có điểm mới. Có thể dùng nút đầu/trước/sau/cuối, phím `Home`, `←`, `→`, `End` hoặc danh sách nước để quay lại khi đang tự đi. Nếu đi trùng nước cũ, ứng dụng tiến tới nước đó; nếu đổi nước, ứng dụng lưu đường mới thành PGN riêng và giữ PGN cũ trong **Ván đã lưu**.
- **Bruno hướng dẫn khai cuộc khi theo dõi:** cạnh bàn cờ, Bruno nhận diện tên/ECO của nhánh đang hiển thị, ghi rõ nước vừa đi của bạn hoặc đối phương, giải thích mục đích của các nước lý thuyết tiếp theo. Nếu đến lượt đối phương, Bruno nêu những hướng họ có thể chọn và đợi nước thực tế trước khi gợi ý cho bạn. Tên và nước sách đọc từ bộ dữ liệu [Lichess chess-openings](https://github.com/lichess-org/chess-openings) lưu trong `D:\Chess\openings\source`. Khi có mạng, ứng dụng hỏi [Lichess Opening Explorer](https://github.com/lichess-org/lila-openingexplorer) bằng **vị trí FEN hiện tại** để xếp các nước theo số ván cao thủ; không gửi tên người chơi hay toàn bộ PGN. Nếu mất mạng, các hướng vẫn lấy từ dữ liệu cục bộ nhưng số nhánh không phải độ phổ biến. Khi một nước sớm như `2.Nh3` ra khỏi danh mục, Bruno ghi rõ tên cũ chỉ thuộc vị trí trước và không tự đoán ý định của đối phương. Đến lượt bạn, Bruno tìm nước hợp lệ chuyển vị trực tiếp về danh mục và dùng kết quả Stockfish để ưu tiên nước phù hợp với vị trí hiện tại; nếu không có đường chuyển vị, Bruno nêu nước Stockfish chọn và phản hồi dự kiến nếu kết quả phân tích có sẵn. Nước máy chọn ngoài danh mục là gợi ý chiến lược, không tự mang nhãn Book Move. Khi chưa rõ lượt đi, Bruno chờ ảnh kế tiếp trước khi nêu nước. Nhãn Book Move chỉ dành cho vị trí có trong danh mục và qua kiểm tra của Stockfish. Khi theo dõi trận với người thật trên Chess.com, chỉ dùng hướng dẫn sau khi ván kết thúc theo quy định Fair Play của trang.
- **Đánh dấu:** bấm chuột phải lên ô để tô đỏ; giữ chuột phải kéo giữa hai ô để vẽ mũi tên vàng. Mũi tên từ quân mã đi theo hai đoạn vuông góc; đường chéo từ tượng, hậu và các ô khác đi thẳng đến ô đích. Có thể vẽ nhiều mũi tên. Bấm lại bằng chuột phải để xóa từng dấu, hoặc bấm chuột trái vào bất kỳ ô nào trên bàn cờ để xóa tất cả dấu đỏ và mũi tên vàng.
- **Quân đã ăn và chênh lệch vật chất:** dải trên/dưới bàn cờ hiện quân đối phương mỗi bên đã ăn, số quân đã ăn và điểm hơn `+N` của bên đang dẫn. Điểm quy đổi: tốt 1, mã 3, tượng 3, xe 5, hậu 9. Chỉ số lấy từ vị trí đang hiển thị, nên tua ván, lật bàn hoặc đi nhánh khác sẽ cập nhật ngay; phong cấp cũng được tính vào chênh lệch.
- **PGN riêng:** bấm **Mở PGN…** hoặc **Dán PGN…**. Bản sao được lưu trên ổ D.
- **Tổng quan ván:** khi mở PGN hoặc ván đã lưu, ứng dụng phân tích nền toàn bộ nước đi, hiện bảng phân loại Trắng/Đen và biểu đồ lợi thế. Nếu tên của bạn nằm ở bên Đen, bàn cờ mặc định lật để bạn ở dưới; số đánh giá lấy theo bên dưới bàn, nên âm khi bên đó bất lợi. Nút **Xem lại từng nước** sáng lên khi đã chuẩn bị xong điểm cho mọi vị trí, để thanh đánh giá cập nhật ngay lúc chuyển nước.
- **Xem từng nước:** dùng năm nút **đầu / trước / phát tự động / sau / cuối**, các phím `Home`, `←`, `→`, `End`, hoặc bấm nước trong danh sách. Mũi tên vàng cho biết nước mạnh nhất từ vị trí đang xem và được tính lại nếu bạn đi theo. Nút **Lật bàn** đổi hướng nhìn của cả bàn cờ lẫn thanh đánh giá.
- **Tạo nhánh khi xem lại:** tại bất kỳ vị trí nào, bấm hoặc kéo quân để thử nước khác. Nếu đi trùng nước PGN thì ứng dụng chuyển tới nước tiếp theo; nếu đi khác, ứng dụng mở nhánh mới và tiếp tục đánh giá từng nước của nhánh. Nhánh được lưu thành PGN riêng trong `D:\Chess\data\games`, có thể mở lại từ **Ván đã lưu**. Bấm **Ván gốc** để quay lại PGN ban đầu; ván gốc không bị ghi đè.
- **Full công suất:** chỉ có khi xem lại; dùng nhiều luồng CPU, thời gian phân tích chọn được, cho biết nước máy ưu tiên và tối đa ba biến thể từ vị trí hiện tại.
- **Hỏi HLV Bruno:** khi xem lại, Bruno chiếm vùng chính bên phải bàn cờ; danh sách nước và đánh giá nằm trong cột nhỏ ở góc trên phải. Chọn một nước để mở phần hỏi Bruno, hoặc bấm **Hỏi HLV Bruno** để đổi sang nước đang xem. Biểu cảm Bruno đổi theo nhãn nước đi. Nhập câu hỏi rồi bấm **Giải thích**: chương trình nêu dữ kiện cụ thể của vị trí và tự đi biến thể dự kiến trên bàn. Bạn có thể tự đi quân để dừng minh họa. Bấm **Đi nước mạnh nhất trên bàn** để thử phương án khác, rồi **Xem tiếp biến thể** để đi từng nước máy dự kiến. Nếu biến thể khác PGN gốc, ứng dụng lưu nhánh riêng. Bruno là hình minh họa; lời giải thích được tạo trên máy từ bàn cờ và Stockfish, không phải người thật đang trả lời.
- **Yêu thích:** bấm trái tim `♡` cạnh tên ván để chuyển thành `♥`. Các PGN không được yêu thích sẽ bị xóa khi ván/lần lưu đã quá 30 ngày; ván yêu thích được giữ lại. Việc dọn diễn ra lúc khởi động và mỗi ngày nếu ứng dụng mở liên tục. PGN nhiều ván được tách thành từng ván riêng để bạn yêu thích chính xác ván muốn giữ.
- **Thống kê nâng cao:** chấm các nước của một người chơi trong PGN đã mở, tổng hợp phân loại, điểm kỳ vọng mất đi, giai đoạn và màu quân. Báo cáo lưu ở `D:\Chess\data\reports`.

## Cách chương trình giải thích

**Độ chính xác Trắng/Đen** hiện ngay trong lúc chơi hoặc theo dõi, cập nhật sau từng nước được Stockfish phân tích. Số 0–100% có một chữ số thập phân là trung bình độ chính xác các nước của từng bên tính đến vị trí đang xem. Nếu còn nước chưa phân tích, ví dụ `99.7% (3/4)` nghĩa là đã tính 3 trong 4 nước; ứng dụng tự tính bù trong nền. Mở tổng quan PGN sẽ phân tích lần lượt toàn ván và cuối cùng hiện số hoàn chỉnh cho cả hai bên. Mỗi nước dùng công thức [Lichess Accuracy](https://lichess.org/page/accuracy) từ thay đổi xác suất thắng của phương án Stockfish tốt nhất so với nước đã đi; số lũy kế ở đây là **trung bình đơn giản**, không phải công thức tổng kết theo cửa sổ biến động của Lichess hay chỉ số độc quyền Chess.com.

Số `+/-` cạnh thanh là lợi thế khách quan Stockfish tính theo bên ở dưới bàn; nó không dự báo tỷ lệ thắng riêng của người chơi Elo 1600. Độ dài thanh và nhãn nước đi dùng mô hình Lichess chung, không nhận Elo cá nhân. Chess.com công bố rằng mô hình điểm kỳ vọng của họ xét đến trình độ người chơi, nhưng bài hướng dẫn công khai không cung cấp đủ công thức để ứng dụng này sao chép chính xác.

Stockfish trả về điểm số và các biến thể; bản thân engine không viết lý do bằng tiếng Việt. Ứng dụng chuyển điểm số thành tỷ lệ thắng theo [mô hình Lichess dựa trên dữ liệu ván người chơi](https://lichess.org/page/accuracy), rồi áp [các ngưỡng Chess.com công bố](https://support.chess.com/en/articles/8572705-how-are-moves-classified-what-is-a-blunder-or-brilliant-etc) cho mức giảm **điểm kỳ vọng**. Nhãn *Thiên tài* nhận diện nước thí quân mạnh, kể cả khi đối phương có thể nhận quân nhưng biến thể tốt nhất lại từ chối: lời nhận quân phải hợp lệ, sau khi tính khả năng bắt lại ngay vẫn mất ít nhất 1 điểm vật chất, và biến thể Stockfish phải giữ điểm kỳ vọng gần nước tốt nhất (mất tối đa 6 điểm phần trăm). Ứng dụng không yêu cầu đây là nước mạnh duy nhất hoặc thế cờ sau nước thí phải thắng rõ; nhãn được kiểm tra lại ở thời gian phân tích dài hơn; đổi quân ngang giá hoặc thí quân làm thế cờ xấu vẫn không được tính. Bruno nêu nước có thể nhận quân; nếu biến thể máy thực sự nhận quân, Bruno còn nêu nước đáp và phần vật chất còn thiếu, kèm đòn chiếu hoặc bắt quân nếu có. Lời giải thích dùng ba lớp dữ kiện: (1) điểm trước và sau, (2) sự kiện thật trên bàn như chiếu, bắt quân, nhập thành, phong cấp, phát triển quân, (3) biến thể máy tính nếu đi nước khác. Những nhận xét về kế hoạch không được khẳng định nếu không thể chứng minh bằng các nước đi. Nước duy nhất cứu vãn thế cờ mà không thí quân vẫn thuộc Great Move theo định nghĩa Chess.com; phần mềm không thể biết người chơi đã tính trước biến thể hay chưa. Các nhãn vẫn là ước lượng vì Chess.com dùng mô hình phụ thuộc Elo và quy tắc riêng, đặc biệt cho *Thiên tài*, *Rất mạnh* và *Bỏ lỡ*. Với ván PGN đã kết thúc, tổng quan hiện bản xem nhanh trước rồi thay dần bằng kết quả Siêu sâu 120 giây mỗi lượt tìm kiếm trong nền. Xem lại từng nước và Thống kê nâng cao mặc định dùng Full ở mức 120 giây; có thể chọn mức ngắn hơn nếu muốn. Khi đổi ván hoặc đóng cửa sổ thống kê, lượt Stockfish đang chạy được hủy. Các ván đang tự đi hoặc theo dõi vẫn dùng Nhịp phân tích: cờ 1 phút 0,2 giây, cờ 3 phút 0,5 giây, cờ 10 phút 2 giây. Mỗi vị trí có thể cần hơn một lượt tìm kiếm, nên thời gian hoàn tất thực tế có thể dài hơn con số đã chọn.

Kho khai cuộc của ứng dụng được tạo từ [Lichess chess-openings](https://github.com/lichess-org/chess-openings) (CC0); xem `openings/SOURCE.txt`. Phân tích HLV chạy cục bộ, không gửi PGN hay câu hỏi tới dịch vụ AI.

## Dòng lệnh

```powershell
cd D:\Chess
.\.venv\Scripts\python.exe danh_gia_nuoc_di.py "D:\Chess\data\games\van-co.pgn" --stockfish "D:\Chess\engine\stockfish.exe" --player "TheFallenWizard" --csv "ket-qua.csv"
```

PGN, báo cáo và danh sách yêu thích ở `D:\Chess\data`; thư mục này, Stockfish và `.venv` nằm trong `.gitignore`, không được đẩy lên GitHub. Hình quân Neo trong `pieces/` theo mẫu người dùng cung cấp; xem `pieces/ATTRIBUTION.txt`.

## Bản Windows exe

Mở `D:\Chess\dist\StockfishReview\StockfishReview.exe` hoặc shortcut Stockfish Review trên Desktop. Giữ nguyên thư mục `_internal` cạnh exe; bản này đã kèm Python và thư viện. Engine và dữ liệu vẫn nằm ở `D:\Chess\engine` và `D:\Chess\data`. `run.bat` ưu tiên mở exe nếu đã build.

Để đóng gói lại sau khi sửa mã: cài PyInstaller trong `.venv`, rồi chạy `build_exe.bat`. Kiểm tra bản đóng gói bằng `StockfishReview.exe --self-test`.

Khi ôn tập từng nước hoặc đi thử nhánh, ứng dụng hiện đánh giá nhanh tạm thời trước, rồi tự cập nhật sau lượt kiểm tra 1 giây mỗi tìm kiếm. Mức 120 giây chỉ dành cho tổng quan toàn ván trong nền và thống kê sâu.

Bản phát hành hiện tại: `D:\Chess\release\StockfishReview\StockfishReview.exe`. `build_exe.bat` build sạch và kiểm tra cả đánh giá nhanh lẫn đánh giá cuối trước khi báo thành công. Shortcut Desktop và `run.bat` đều mở bản trong `release`.

Theo dõi trực tiếp giữ 3 ảnh toàn cửa sổ mới nhất cho xem trước và tối đa 160 ảnh *vùng bàn cờ đã thay đổi* theo thứ tự cho nhận nước. Khung hình trùng được bỏ qua; luồng chụp không còn tự giới hạn ở 25 ảnh/giây. Nếu một nước không hề xuất hiện ở bất kỳ ảnh nào do màn hình hoặc hệ điều hành bỏ qua trạng thái trung gian, ảnh chụp không thể chứng minh chính xác lịch sử đó; ứng dụng sẽ cố nối các nước hợp lệ rồi tái tạo vị trí hiện tại khi cần. Lỗi chờ ảnh hoặc chụp tạm thời không xóa bàn cờ và không tự tắt theo dõi. Nguồn cửa sổ đóng thì ứng dụng mới dừng.

Bản 2026.12.06.1 bổ sung nhận diện bộ quân minh họa xanh theo ảnh người dùng cung cấp, ngoài Neo. Khoanh sát vùng 8×8; đã kiểm tra vị trí ban đầu, tốt e2–e4 và chiều Đen ở dưới. Những hiệu ứng hoặc ô tô màu che quân vẫn có thể cần ảnh rõ tiếp theo để xác nhận.

Bản 2026.12.08.1: chọn cửa sổ rồi bấm Tự tìm bàn để tìm trong cả cửa sổ, hoặc kéo rộng chứa toàn bộ bàn. Việc tìm khung và đọc quân sau khi kéo chạy trong nền. Bản này nhận cửa sổ đã chọn, chưa tự chọn màn hình Windows.

Bản 2026.12.11.3 tăng tốc so ảnh bằng NumPy, đọc đúng quân mã trên ô xanh trong ảnh mẫu người dùng cung cấp và giữ hàng đợi ảnh bàn cờ để không ghi đè khung hình giữa hai nước nhanh. Khi bắt đầu theo dõi giữa ván hoặc tái tạo vị trí mà không nối được lịch sử, quyền nhập thành và bắt tốt qua đường được xóa vì ảnh không xác nhận được hai trạng thái đó. Nếu nối được nước hợp lệ thì giữ lịch sử và quyền theo luật. Bản mới ở `D:\Chess\release-fast3\StockfishReview\StockfishReview.exe`.

Bản 2026.12.14 có giao diện kem cam sáng và nút **Thư viện khai cuộc** trên thanh chính. Thư viện cục bộ chứa 3.865 biến và 3.177 tên từ [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0), có tìm kiếm tên/ECO A–E, bàn cờ xem từng nước và chế độ tự đi quân theo biến; khi chọn học một bên, ứng dụng tự đáp cho bên còn lại. Bảng hỏi ba câu lưu phong cách học (tấn công, chắc chắn, linh hoạt) cùng bên muốn học tại `D:\Chess\data\opening_school.json`. Biến luyện xong được ghi vào `D:\Chess\data\opening_progress.json` và hẹn ôn sau 1, 3, 7, 14, rồi 30 ngày. Danh mục không bao phủ mọi nước cờ có thể xảy ra; lời giảng tự động nêu lý do theo quân và các hướng tiếp diễn có trong danh mục, chưa phải bài giảng chuyên gia biên soạn riêng cho từng biến. Bản chạy ở `D:\Chess\release-school\StockfishReview\StockfishReview.exe`.

Bản 2026.12.14.2 đổi sang nền nâu than dịu. Thư viện được chia thành 149 khóa theo họ khai cuộc, mỗi khóa có các bài theo tên nhánh và mỗi bài chứa các biến để xem/luyện. Trang đầu hiện 8 thẻ mỗi lượt với bàn cờ thu nhỏ, tên khóa, số bài và số biến; các bài cũng chia trang. Tìm kiếm theo tên/ECO vẫn lọc toàn bộ kho. Bản chạy ở `D:\Chess\release-school2\StockfishReview\StockfishReview.exe`.

Bản 2026.12.14.3 thêm mũi tên hướng dẫn nước của người học trong **Luyện biến này**; bên đối diện tự đáp theo biến. **Kiểm tra kiến thức** ẩn mũi tên và lời giải, chấm theo số lần thử sai; đạt từ 80% mới ghi tiến độ. **Ôn lại bài** xóa tiến độ của bài đang mở, **Ôn lại khóa** xóa tiến độ của đúng họ khai cuộc đó rồi mở bài đầu; các khóa khác giữ nguyên. Con lăn chuột cuộn nội dung hoặc chuyển trang danh mục. Bản chạy ở `D:\Chess\release-school3\StockfishReview\StockfishReview.exe`.

Bản 2026.12.14.4 chuyển mục **Cách bạn muốn học** ra trang danh mục khóa, trước các thẻ khai cuộc. Chọn phong cách và bên muốn học ở đó trước khi mở khóa; màn hình học từng biến dành trọn diện tích cho bàn cờ và bài giảng. Bản chạy ở `D:\Chess\release-school4\StockfishReview\StockfishReview.exe`.

Bản 2026.12.14.5 bỏ khung HLV Bruno và nút hỏi HLV khỏi màn hình phân tích, đồng thời cho danh sách nước và đánh giá dùng hết chiều rộng vùng bên phải. Ẩn nút bật/tắt Full công suất và bật chế độ phân tích đầy đủ mặc định. Bản chạy ở `D:\Chess\release-school5\StockfishReview\StockfishReview.exe`.

Bản 2026.12.14.6 hỗ trợ kéo thả quân trong phần luyện biến và báo rõ nước đi sai ngay cạnh bàn cờ. Thư viện gom các tên biến thành bài học theo chủ đề để điều hướng gọn hơn; Sicilian có 13 bài, ưu tiên biến dài trước và đặt mốc nhận diện ngắn ở cuối danh sách. Cả 3.865 biến gốc vẫn được giữ nguyên và tiến độ đã lưu vẫn dùng được. Bản chạy ở `D:\Chess\release-school6\StockfishReview\StockfishReview.exe`.

Bản 2026.12.14.7 mặc định hiện 5 hướng học tiêu biểu cho mỗi khóa và 5 biến tiêu biểu trong từng bài để dễ nhìn tổng quan. Nút **Xem toàn bộ** mở đủ các bài hoặc biến còn lại; dữ liệu gốc và tiến độ không thay đổi. Bản chạy ở `D:\Chess\release-school7\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.1 nhận diện thêm kiểu bàn xanh và quân viền trong ảnh người dùng cung cấp. Bộ đặc trưng cục bộ chỉ chứa mẫu hình quân và ô cờ, không chứa ảnh cửa sổ hoặc tên người chơi. App tìm đúng bàn 8×8 và tái hiện vị trí sau `1.e4 c5 2.Nf3 Nc6 3.d4` khi Đen ở dưới. Khi có khung bàn mà không đọc được quân, thông báo lỗi nay nêu đúng nguyên nhân. Bản chạy ở `D:\Chess\release-capture8\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.2 cho phép bấm một lần vào ảnh xem trước để tự tìm bàn cờ trong toàn cửa sổ; thao tác kéo rộng vẫn được hỗ trợ. Điều này tránh lỗi “Vùng chọn quá nhỏ” khi người dùng chỉ bấm vào bàn. Kiểm tra thêm trên ảnh thứ hai cùng kiểu bàn xanh ở thế cờ ban đầu. Bản chạy ở `D:\Chess\release-capture9\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.3 bổ sung mẫu hậu trắng trên ô tối của bàn xanh, đồng thời từ chối ảnh nếu ô có hình quân lại bị phân loại thành ô trống. Đã kiểm tra trên ảnh người dùng gửi: hậu g3 được giữ và đủ 25 quân. Bản chạy ở `D:\Chess\release-capture10\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.4 bổ sung 64 mẫu ô từ ảnh bộ quân xanh độ phân giải cao do người dùng cung cấp. Ảnh này được nhận đúng ở các kích thước 384–1024 px và các ảnh bàn xanh cũ vẫn được kiểm tra. Bản chạy ở `D:\Chess\release-capture11\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.5 khi chọn bàn sẽ thử lại tối đa hai ảnh mới nếu ảnh đầu chưa đọc được (ví dụ quân đang chuyển động), rồi cập nhật ảnh xem trước khớp với vị trí đã nhận. Ảnh lỗi bàn xanh giữa ván do người dùng gửi đã được kiểm tra: hai hậu và toàn bộ vị trí được nhận đúng. Bản chạy ở `D:\Chess\release-capture12\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.6 tiếp tục hiển thị nước Stockfish ưu tiên sau giai đoạn khai cuộc khi đến lượt bạn và có kết quả phân tích, thay vì ẩn khung hướng dẫn sau nước 12. Nước ngoài danh mục không được gắn nhãn Book Move. Khi ảnh bàn xanh không đọc được, thông báo bổ sung ô nghi vấn từ vùng bàn được xếp hạng cao nhất để dễ xác định quân gây lỗi. Vẫn cần ảnh của một lần lỗi có mã hoặc tượng để xác nhận nguyên nhân cụ thể. Bản chạy ở `D:\Chess\release-capture13\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.7 giữ khung hướng dẫn hiển thị khi không có tên khai cuộc hoặc Stockfish chưa trả kết quả, thay vì ẩn khung ở giai đoạn sau khai cuộc. Khi có kết quả, nước ưu tiên vẫn hiện trong cùng khung; khi đối phương tới lượt, khung báo đang chờ nước của họ. Bản chạy ở `D:\Chess\release-capture14\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.8 hiện đánh giá tạm sau lượt tìm kiếm ngắn cho cả tự đi và theo dõi, rồi cập nhật kết quả kiểm tra kỹ. Chế độ theo dõi tái dùng biến thể của nước vừa đi để lấy phản hồi mạnh nhất, bỏ một lượt tìm kiếm trùng trên vị trí hiện tại; vị trí ban đầu cũng không tìm hai lần. Nhãn tạm không khẳng định ván đã kết thúc trong khi chờ các biến thể. Đo với Stockfish tại máy này, mức 5 giây cho nước 1.a3: đánh giá tạm xuất hiện sau khoảng 1,1 giây, kết quả cuối sau 11,2 giây thay vì 16,3 giây theo đường tìm kiếm cũ; thời gian thực tế phụ thuộc thế cờ và máy. Bản chạy ở `D:\Chess\release-capture15\StockfishReview\StockfishReview.exe`.

Bản 2026.12.15.9 ưu tiên bộ nhận diện bàn xanh ngay khi phát hiện màu bàn xanh và chỉ đọc toàn bộ quân sau khi hai khung hình liên tiếp ổn định. Trước đó, các khung chuyển động đều có thể kích hoạt so khớp quân và tìm cặp nước đi, gây tồn đọng ảnh. Phép đo 20 khung thay đổi trên ảnh mẫu giảm từ 1,19 xuống 0,15 giây; 65 bài kiểm thử bao gồm nước nhanh, premove, khôi phục và ảnh bàn xanh đã qua. Chưa cần đổi kiểu quân để giải quyết phần chậm này. Bản chạy ở `D:\Chess\release-capture16\StockfishReview\StockfishReview.exe`.
