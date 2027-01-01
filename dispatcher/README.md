# Dispatcher Agent

Chạy từ thư mục gốc repo, Python 3.9 trở lên, không cần cài thêm thư viện.

    python -m dispatcher.demo
    python -m unittest discover -s dispatcher/tests -t . -v

Nếu Windows in tiếng Việt bị lỗi: `set PYTHONUTF8=1`.

## Cần chốt với nhóm trước khi gộp

1. `station_id` trong MissionAssignment: Field Robot so nó với vị trí robot (một nút đường),
   còn Swap Station dùng `BATTERY_DEPOT_n`. Ở đây gửi `access_node`.
2. Lấy pin: Field Robot gửi `credential_ref`, Swap Station đòi `pin_code`.
3. Field Robot đang chạy trên đồ thị mẫu N01..S01, chưa dùng `core/map_data.json`.
4. Năng lượng: cấu hình 0.5/đơn vị chỉ đi được 200 m, bản đồ rộng 240 m. Mock dùng 0.1.

`data/map_data.json` là bản chép từ nhánh `feat/swap-station-agent`.
