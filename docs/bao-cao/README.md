# docs/bao-cao/ — mã nguồn sơ đồ của báo cáo

Báo cáo đồ án được viết trên Google Docs; thư mục này chỉ giữ mã nguồn các sơ đồ để sửa và xuất lại. Ảnh xuất ra
(`*.png`) không commit.

| Thư mục | Nội dung |
|---|---|
| `diagrams/vp/*.puml` | Sơ đồ tuần tự chương 4 (PlantUML), mỗi chức năng một cặp client/server; sơ đồ dài chia thành `-2`, `-3`... |
| `diagrams/vp/_style.iuml` | Kiểu vẽ chung cho các sơ đồ tuần tự, giống sơ đồ Visual Paradigm của nhóm |
| `diagrams/vp/out-ro/` | Bản SVG đã xuất của các sơ đồ tuần tự |
| `diagrams/hinh3-drawio/` | Hình 3.1 (kiến trúc tích hợp mô hình AI) và Hình 3.2 (quy trình sinh slide), mở bằng draw.io |

Xuất lại sơ đồ tuần tự:

```bash
cd docs/bao-cao/diagrams/vp
java -jar plantuml.jar -charset UTF-8 -tsvg -o out-ro *.puml
```

Hình 3.1, 3.2: mở file `.drawio` trên app.diagrams.net, **File → Export as → PNG** (Zoom 200%, tích Grid, bỏ
Transparent Background).
