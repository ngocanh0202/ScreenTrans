# Fixtures kiểu chữ Giống game

Mỗi tệp JSON chứa ảnh RGB nhỏ và màu chữ, màu nền kỳ vọng (sai số ±8 mỗi kênh).
`box` là khung OCR theo thứ tự trái, trên, phải, dưới, với cạnh phải và dưới loại trừ.
`line_height` là chiều cao một dòng. Khi thiếu `box`, dùng toàn ảnh làm khung.

Python và Kotlin dùng cùng quy tắc.

- Lấy nền từ vành ngoài khung, dày 35% chiều cao dòng, làm tròn và giới hạn trong 3–12 px.
  Cắt theo biên ảnh. Nếu không còn vành ngoài, dùng viền trong 2 px.
- Chia mỗi kênh thành 16 mức, chọn nhóm đông nhất, rồi lấy trung vị từng kênh.
  Nếu hòa, ưu tiên mã RGB lượng tử nhỏ hơn. Trả `null` nếu nhóm lớn nhất dưới 25% vành.
- Lấy trung vị từng kênh của 15% điểm trong khung xa màu nền nhất theo khoảng cách RGB.
- Nếu tương phản WCAG dưới 3, giữ màu nền và chọn đen hoặc trắng có tương phản cao hơn.
