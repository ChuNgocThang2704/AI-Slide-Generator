# Giao diện Admin riêng — luồng hoạt động và nhật ký thay đổi

> Tài liệu này lớn dần theo từng commit của nhánh `feat/admin-layout`.
> Mỗi commit thêm một phần "Commit N" ở cuối file, nên đọc từ trên xuống là thấy được
> thứ tự hệ thống được xây dựng. Phần 1 đến 11 mô tả bức tranh tổng thể và được viết ở commit 1.

---

## Mục lục

1. [Mục tiêu](#1-mục-tiêu)
2. [Hiện trạng trước khi sửa](#2-hiện-trạng-trước-khi-sửa)
3. [Yêu cầu đã chốt](#3-yêu-cầu-đã-chốt)
4. [Kiến trúc tổng thể](#4-kiến-trúc-tổng-thể)
5. [Cấu trúc thư mục đích](#5-cấu-trúc-thư-mục-đích)
6. [Bản đồ route](#6-bản-đồ-route)
7. [Luồng đăng nhập](#7-luồng-đăng-nhập)
8. [Luồng bảo vệ route](#8-luồng-bảo-vệ-route)
9. [Cấu trúc JWT và cách đọc role](#9-cấu-trúc-jwt-và-cách-đọc-role)
10. [Wireframe giao diện](#10-wireframe-giao-diện)
11. [Bản đồ 15 commit](#11-bản-đồ-15-commit)
12. [Nhật ký từng commit](#12-nhật-ký-từng-commit)

---

## 1. Mục tiêu

Khi đăng nhập bằng tài khoản có quyền **ADMIN**, người dùng được đưa vào một giao diện quản trị
riêng (layout, thanh điều hướng và tiêu đề riêng), tách khỏi giao diện đang dùng cho người dùng thường.

Nguyên tắc xuyên suốt:

- **ADMIN vẫn là một tài khoản bình thường.** Admin vào được mọi trang của USER (tạo slide, tài liệu,
  kịch bản, bảng giá...). Điểm khác duy nhất là Admin vào thêm được khu vực `/admin`.
- **Role lấy từ JWT**, không đọc từ `user.roles` trong store và không so sánh với một email cố định.
- **Frontend chỉ lo trải nghiệm.** Mọi API quản trị ở backend vẫn phải giữ
  `@PreAuthorize("hasRole('ADMIN')")`. Việc giải mã token ở trình duyệt không kiểm tra chữ ký.
- **Không đổi hành vi của USER.** Người dùng thường không thấy bất kỳ dấu vết nào của khu vực admin.

### Điều tài liệu này không làm

| Không làm | Lý do |
|---|---|
| Sửa backend | Backend đã phát token có claim `scope` chứa role, và đã chặn API admin bằng `@PreAuthorize` |
| Thay đổi quy tắc payment/subscription | Nằm ngoài phạm vi, chỉ di chuyển UI quản lý giá gói |
| Thêm thư viện mới | Giải mã JWT chỉ cần `atob` và `TextDecoder` có sẵn trong trình duyệt |
| Deploy | Chỉ hướng dẫn khi được yêu cầu |

---

## 2. Hiện trạng trước khi sửa

### 2.1 Một trang admin duy nhất

Toàn bộ khu vực quản trị nằm trong một component `AdminPage.jsx` (1064 dòng) và một file CSS
`AdminPage.css` (235 dòng). Component này tự quản lý 4 "tab" bằng state `activeTab`:

| Tab | `activeTab` | Nội dung |
|---|---|---|
| Doanh thu & Giao dịch | `revenue-stats` | KPI doanh thu VNĐ/USD, phân bổ gói, trạng thái giao dịch |
| Hoạt động & AI Usage | `user-stats` | KPI người dùng mới, slide AI, biểu đồ xu hướng, top người dùng |
| Quản lý thành viên | `users` | Danh sách, lọc, phân trang, thêm/sửa/xoá, đổi vai trò |
| Giá gói cước | `packages` | Sửa giá VNĐ/USD của từng gói |

### 2.2 Dùng chung layout với USER

Route `/admin` hiện được bọc trong cùng `Layout sidebar` với các trang của USER:

```jsx
<Route path="/admin" element={
  <PrivateRoute>
    <Layout sidebar><AdminPage /></Layout>
  </PrivateRoute>
} />
```

Vì vậy thanh bên của admin chính là thanh bên của USER, kèm một mục "Quản trị Admin" thêm vào cuối.

### 2.3 Kiểm tra quyền rải rác và không nhất quán

Cùng một điều kiện "có phải admin không" được viết lại ở nhiều nơi, mỗi nơi một kiểu:

| Vị trí | Cách kiểm tra |
|---|---|
| `AppSidebar.jsx` | `user.roles` có `name`/`code` là `ADMIN` hoặc `ROLE_ADMIN`, **hoặc** email là `admin@aislide.com` |
| `Navbar.jsx` (3 chỗ) | Cùng điều kiện như trên, viết lặp 3 lần |
| `AdminPage.jsx` | Cùng điều kiện, kèm `navigate('/dashboard')` nếu không đạt |

Ba vấn đề của cách này:

1. **Dữ liệu `user.roles` có thể lệch với token thật.** Store được `persist` vào localStorage,
   nên role cũ vẫn còn nếu quyền đã bị đổi ở server.
2. **Điều kiện email cứng `admin@aislide.com`** là lối tắt tạm, không nên tồn tại trong sản phẩm.
3. **Lặp 5 lần** nên dễ sửa sót một chỗ.

### 2.4 Dữ liệu giả và code chết

- `getMockUsers()` trả 4 người dùng giả khi API lỗi. Quản trị viên có thể tưởng đó là dữ liệu thật.
- Nhánh `configs` gọi `adminService.getAIConfigs()`, nhưng service này **không có** hàm đó và
  không tab nào hiển thị cấu hình AI. Đây là code chết.

### 2.5 Điều hướng sau đăng nhập

Có ba chỗ gọi `login(...)` rồi `navigate('/dashboard')` cố định:

| Vị trí | Tình huống |
|---|---|
| `AuthPage.jsx` | Đăng nhập bằng email và mật khẩu |
| `AuthPage.jsx` | Đăng nhập Google qua tham số `code` trên chính trang auth |
| `App.jsx` → `GoogleCallback` | Đăng nhập Google qua route `/auth/google/callback` |

---

## 3. Yêu cầu đã chốt

| # | Yêu cầu | Quyết định |
|---|---|---|
| 1 | Admin đăng nhập xong vào đâu? | Vào `/admin` |
| 2 | Tài khoản vừa USER vừa ADMIN | Mặc định vào giao diện Admin |
| 3 | Admin có sang được giao diện người dùng không? | Có, qua nút "Chuyển sang giao diện người dùng" |
| 4 | Admin gõ URL trang USER | Vẫn vào được, vì Admin cũng là tài khoản bình thường |
| 5 | USER gõ URL `/admin/*` | Bị chặn và đưa về `/dashboard` |
| 6 | Nguồn role | Giải mã từ JWT (`scope`), bỏ `user.roles` và email cứng |
| 7 | Dữ liệu giả `getMockUsers()` | Bỏ. API lỗi thì báo lỗi thật |
| 8 | Cấu hình AI (`configs`) | Bỏ vì không còn dùng |
| 9 | Cách tổ chức trang admin | Tách `AdminPage` thành 4 trang, mỗi trang một route |
| 10 | Số commit | 15 commit, mỗi commit build được |
| 11 | Tài liệu | File này, lớn dần theo từng commit |

### Điều khác nhau giữa "đăng nhập" và "đang xem"

Redirect về `/admin` chỉ xảy ra **ngay sau khi đăng nhập**. Nếu Admin chủ động sang giao diện
người dùng rồi tải lại trang, họ ở lại giao diện người dùng. Nếu không làm vậy, nút chuyển
giao diện sẽ vô nghĩa vì mỗi lần refresh lại bị kéo về `/admin`.

---

## 4. Kiến trúc tổng thể

```mermaid
flowchart TD
    subgraph Browser["Trình duyệt (front-end)"]
        Auth["AuthPage / GoogleCallback"]
        Store["useAuthStore<br/>token, refreshToken, user"]
        JWT["utils/jwt.js<br/>decodeJwt"]
        Roles["utils/roles.js<br/>getRolesFromToken, isAdmin"]
        Guard["AdminRoute"]
        UserLayout["Layout + AppSidebar<br/>(giao diện USER)"]
        AdminLayout["AdminLayout<br/>(giao diện ADMIN)"]
        Pages["Trang admin<br/>Revenue, Activity, Users, Packages"]
    end
    subgraph Backend["Backend"]
        Gateway["api-gateway"]
        UserSvc["user-service<br/>phát JWT, scope = ROLE_*"]
        AdminAPI["API quản trị<br/>@PreAuthorize hasRole ADMIN"]
    end

    Auth -->|"login(email, password)"| Gateway --> UserSvc
    UserSvc -->|"token có claim scope"| Auth
    Auth -->|"login(user, token, refreshToken)"| Store
    Store --> Roles
    Roles --> JWT
    Roles -->|"isAdmin(token)"| Auth
    Roles -->|"isAdmin(token)"| Guard
    Roles -->|"isAdmin(token)"| UserLayout
    Guard --> AdminLayout --> Pages
    Pages -->|"Bearer token"| Gateway --> AdminAPI
```

Hai tầng bảo vệ hoạt động độc lập:

| Tầng | Vai trò | Có đáng tin không |
|---|---|---|
| Frontend (`AdminRoute`, `isAdmin`) | Ẩn/hiện giao diện, điều hướng | **Không**, người dùng có thể sửa code phía trình duyệt |
| Backend (`@PreAuthorize`) | Từ chối request không có quyền | **Có**, đây là hàng rào thật |

---

## 5. Cấu trúc thư mục đích

Sau khi hoàn tất 15 commit, phần `front-end/` thay đổi như sau (dấu `+` là file mới, `-` là file bị xoá,
`~` là file được sửa):

```text
front-end/
├─ package.json                                  ~ thêm tests/jwt.test.js, tests/roles.test.js
├─ tests/
│  ├─ jwt.test.js                                + kiểm thử decodeJwt, isTokenExpired
│  └─ roles.test.js                              + kiểm thử getRolesFromToken, isAdmin
└─ src/
   ├─ App.jsx                                    ~ nhóm route /admin/*, GoogleCallback chuyển hướng theo role
   ├─ utils/
   │  ├─ jwt.js                                  + giải mã payload JWT
   │  └─ roles.js                                + đọc role từ scope, isAdmin
   ├─ components/layout/
   │  ├─ AdminRoute.jsx                          + chặn người không phải ADMIN
   │  ├─ AdminLayout.jsx                         + khung giao diện admin
   │  ├─ AdminLayout.css                         + style cho khung admin
   │  ├─ AppSidebar.jsx                          ~ isAdmin(token), nhãn "Vào trang quản trị"
   │  └─ Navbar.jsx                              ~ isAdmin(token) ở 3 chỗ
   ├─ pages/
   │  ├─ AuthPage/AuthPage.jsx                   ~ ADMIN → /admin sau đăng nhập
   │  ├─ AdminPage/                              - xoá toàn bộ (AdminPage.jsx, AdminPage.css)
   │  └─ admin/
   │     ├─ adminShared.js                       + hằng số và hàm tiện ích dùng chung
   │     ├─ GrowthBadge.jsx                      + huy hiệu tăng trưởng
   │     ├─ useDateRange.js                      + state khoảng ngày và preset
   │     ├─ DateFilterBar.jsx                    + thanh lọc ngày
   │     ├─ AdminRevenuePage.jsx                 + trang Doanh thu & Giao dịch
   │     ├─ AdminActivityPage.jsx                + trang Hoạt động & AI Usage
   │     ├─ AdminUsersPage.jsx                   + trang Quản lý thành viên
   │     ├─ AdminPackagesPage.jsx                + trang Giá gói cước
   │     └─ Admin.css                            + CSS dùng chung của các trang admin
   └─ services/adminService.js                   (không đổi)
```

Backend không có thay đổi nào.

---

## 6. Bản đồ route

| URL | Bảo vệ bởi | Layout | Trang |
|---|---|---|---|
| `/admin` | `AdminRoute` | `AdminLayout` | Chuyển hướng sang `/admin/revenue` |
| `/admin/revenue` | `AdminRoute` | `AdminLayout` | Doanh thu & Giao dịch |
| `/admin/activity` | `AdminRoute` | `AdminLayout` | Hoạt động & AI Usage |
| `/admin/users` | `AdminRoute` | `AdminLayout` | Quản lý thành viên |
| `/admin/packages` | `AdminRoute` | `AdminLayout` | Giá gói cước |
| `/dashboard`, `/generate`, `/documents`... | `PrivateRoute` | `Layout sidebar` | Không đổi |

`AdminRoute` được đặt ở **route cha** của nhóm `/admin`, nên bốn trang con không phải tự kiểm tra quyền.

```mermaid
flowchart LR
    A["/admin/*"] --> B{"AdminRoute"}
    B -->|"chưa đăng nhập"| L["/login"]
    B -->|"không phải ADMIN"| D["/dashboard + toast lỗi"]
    B -->|"ADMIN"| C["AdminLayout"]
    C --> R["/admin/revenue"]
    C --> T["/admin/activity"]
    C --> U["/admin/users"]
    C --> P["/admin/packages"]
```

---

## 7. Luồng đăng nhập

```mermaid
sequenceDiagram
    autonumber
    actor U as Người dùng
    participant F as AuthPage (FE)
    participant S as useAuthStore
    participant R as utils/roles.js
    participant B as user-service

    U->>F: Nhập email, mật khẩu
    F->>B: POST /auth/login
    B-->>F: { user, token, refreshToken }
    F->>S: login(user, token, refreshToken)
    F->>R: isAdmin(token)
    R-->>F: true / false
    alt Là ADMIN
        F->>U: navigate('/admin')
    else Là USER
        F->>U: navigate('/dashboard')
    end
```

Đường đi của Google giống hệt, chỉ khác bước 2 (đổi `code` lấy token). Hàm chọn đích đến
được viết một lần và dùng cho cả ba điểm đăng nhập ở mục 2.5.

---

## 8. Luồng bảo vệ route

```mermaid
flowchart TD
    S(["Người dùng mở /admin/users"]) --> A{"isAuthenticated?"}
    A -- "không" --> L["Navigate /login"]
    A -- "có" --> B{"isAdmin(token)?"}
    B -- "không" --> T["Toast: không có quyền"] --> D["Navigate /dashboard"]
    B -- "có" --> OK["Render AdminLayout → AdminUsersPage"]
    OK --> API["Gọi API với Bearer token"]
    API --> C{"Backend: hasRole ADMIN?"}
    C -- "không" --> E["403, hiện toast lỗi"]
    C -- "có" --> DATA["Trả dữ liệu"]
```

Điểm quan trọng: dù `AdminRoute` cho qua, backend vẫn kiểm tra lại. Nếu quyền của người dùng bị
thu hồi nhưng token cũ chưa hết hạn, FE vẫn cho vào giao diện, còn API sẽ trả lỗi quyền (xem mục 9.4).

---

## 9. Cấu trúc JWT và cách đọc role

### 9.1 Backend phát token thế nào

Trong `AuthenticationService`, hàm `buildScope(user)` ghép role của user thành một chuỗi cách nhau
bằng dấu cách, mỗi role được thêm tiền tố `ROLE_`. Chuỗi này được đặt vào claim `scope`:

```java
private String buildScope(UserEntity user) {
    StringJoiner stringJoiner = new StringJoiner(" ");
    if (!CollectionUtils.isEmpty(user.getRoles())) {
        user.getRoles().forEach(role -> stringJoiner.add("ROLE_" + role.getName()));
    }
    return stringJoiner.toString();
}
```

Tên role trong cơ sở dữ liệu **không có** tiền tố (`ADMIN`, `USER_FREE`, `USER_PRO`, `USER_ULTRA`).
Tiền tố `ROLE_` được thêm khi tạo token, đúng quy ước của Spring Security để `hasRole('ADMIN')`
khớp với authority `ROLE_ADMIN`.

### 9.2 Payload mẫu

```json
{
  "sub": "b3f1c7e2-0000-0000-0000-000000000001",
  "iat": 1780000000,
  "exp": 1780003600,
  "jti": "7a1f...",
  "email": "admin@example.com",
  "token_type": "access",
  "scope": "ROLE_ADMIN ROLE_USER_FREE"
}
```

Các claim FE quan tâm:

| Claim | Ý nghĩa | Dùng để |
|---|---|---|
| `scope` | Danh sách `ROLE_*` cách nhau bằng dấu cách | Xác định role |
| `exp` | Thời điểm hết hạn (giây) | Hàm `isTokenExpired` (tuỳ chọn, xem 9.4) |
| `token_type` | `access` hoặc `refresh` | Không dùng ở FE |

### 9.3 Từ `scope` sang danh sách role

| `scope` | `getRolesFromToken` | `isAdmin` |
|---|---|---|
| `ROLE_ADMIN ROLE_USER_FREE` | `['ADMIN', 'USER_FREE']` | `true` |
| `ROLE_USER_PRO` | `['USER_PRO']` | `false` |
| `ROLE_ADMIN` | `['ADMIN']` | `true` |
| rỗng hoặc thiếu | `[]` | `false` |
| token không hợp lệ | `[]` | `false` |

### 9.4 Quyết định về token hết hạn

`isAdmin` **không** từ chối token đã hết hạn. Lý do:

- Khi tải lại trang, access token đã lưu trong localStorage có thể đã hết hạn trong khi refresh token
  vẫn còn hiệu lực. Axios sẽ tự làm mới token ở request đầu tiên.
- Nếu `isAdmin` trả `false` cho token hết hạn, Admin sẽ bị đẩy ra khỏi `/admin` chỉ vì tải lại trang.
- Việc từ chối token hết hạn thuộc về backend, nơi kiểm tra chữ ký và `exp` thật sự.

Hàm `isTokenExpired` vẫn được cung cấp cho những nơi cần dùng.

### 9.5 Điều FE không làm được

Giải mã không phải xác minh. Bất kỳ ai cũng có thể tự dựng một chuỗi có dạng JWT với
`scope = ROLE_ADMIN` và nhét vào localStorage để thấy giao diện admin. Họ sẽ chỉ thấy khung
giao diện rỗng, vì mọi API quản trị đều trả 401 hoặc 403 từ backend.

---

## 10. Wireframe giao diện

### 10.1 Giao diện USER (giữ nguyên)

```text
┌──────────────┬─────────────────────────────────────────────┐
│ ✦ LecGen  «  │                                             │
│              │                                             │
│ ⌂ Trang chủ │              Nội dung trang                 │
│              │        (dashboard, tạo slide, ...)          │
│ TẠO          │                                             │
│  ✦ Tạo slide │                                             │
│  ▶ Kịch bản  │                                             │
│ THƯ VIỆN     │                                             │
│  ▤ Tài liệu  │                                             │
│  ▦ Mẫu slide │                                             │
│ KHÔNG GIAN   │                                             │
│  $ Bảng giá  │                                             │
│  ⚙ Tài khoản │                                             │
│  ⛨ Vào trang │   ← chỉ hiện với ADMIN                      │
│    quản trị  │                                             │
│──────────────│                                             │
│ ☼ ◐ EN/VI    │                                             │
│ ◉ Tên · Free │                                             │
└──────────────┴─────────────────────────────────────────────┘
```

### 10.2 Giao diện ADMIN (mới)

```text
┌──────────────┬─────────────────────────────────────────────┐
│ ⛨ LecGen     │  Quản trị hệ thống                  ☼ ◐ ◉  │
│   Admin   «  │─────────────────────────────────────────────│
│              │                                             │
│ THỐNG KÊ     │   ┌ KPI ┐ ┌ KPI ┐ ┌ KPI ┐                   │
│  $ Doanh thu │   │     │ │     │ │     │                   │
│  ⚡ Hoạt động │   └─────┘ └─────┘ └─────┘                   │
│ QUẢN LÝ      │                                             │
│  👥 Thành viên│   ┌──────────────────────────────┐          │
│  ▭ Giá gói   │   │      Biểu đồ / Bảng          │          │
│              │   └──────────────────────────────┘          │
│──────────────│                                             │
│ ⇄ Chuyển sang│                                             │
│   giao diện  │                                             │
│   người dùng │                                             │
│ ◉ Tên · Đăng │                                             │
│   xuất       │                                             │
└──────────────┴─────────────────────────────────────────────┘
```

### 10.3 Hai giao diện, một tài khoản

```mermaid
stateDiagram-v2
    [*] --> DangNhap
    DangNhap --> GiaoDienAdmin: ADMIN đăng nhập
    DangNhap --> GiaoDienUser: USER đăng nhập
    GiaoDienAdmin --> GiaoDienUser: Nút chuyển sang giao diện người dùng
    GiaoDienUser --> GiaoDienAdmin: Nút vào trang quản trị (chỉ ADMIN)
    GiaoDienUser --> GiaoDienUser: Tải lại trang (giữ nguyên)
    GiaoDienAdmin --> GiaoDienAdmin: Tải lại trang (giữ nguyên)
    GiaoDienAdmin --> [*]: Đăng xuất
    GiaoDienUser --> [*]: Đăng xuất
```

---

## 11. Bản đồ 15 commit

| # | Commit | Mục đích | Trạng thái build |
|---|---|---|---|
| 1 | `feat(front-end): add JWT decode helper` | Giải mã payload JWT, kiểm tra `exp` | Build được |
| 2 | `feat(front-end): add role helpers from JWT scope` | Đọc role từ `scope`, `isAdmin` | Build được |
| 3 | `feat(front-end): add AdminRoute guard` | Chặn người không phải ADMIN | Build được |
| 4 | `feat(front-end): add AdminLayout shell` | Khung giao diện admin | Build được |
| 5 | `style(front-end): add AdminLayout styles` | CSS cho khung admin | Build được |
| 6 | `refactor(front-end): extract shared admin utilities` | Hằng số, hàm tiện ích dùng chung | Build được |
| 7 | `refactor(front-end): extract date range filter` | Hook và thanh lọc ngày | Build được |
| 8 | `refactor(front-end): add AdminRevenuePage` | Tách trang Doanh thu | Build được |
| 9 | `refactor(front-end): add AdminActivityPage` | Tách trang Hoạt động | Build được |
| 10 | `refactor(front-end): add AdminUsersPage` | Tách trang Thành viên, bỏ dữ liệu giả | Build được |
| 11 | `refactor(front-end): add AdminPackagesPage` | Tách trang Giá gói, bỏ cấu hình AI | Build được |
| 12 | `feat(front-end): route admin pages under /admin` | Nhóm route mới, xoá `AdminPage` cũ | Build được |
| 13 | `refactor(front-end): use JWT roles in sidebar and navbar` | Bỏ kiểm tra role cũ | Build được |
| 14 | `feat(front-end): add admin and user view switch buttons` | Nút chuyển giao diện hai chiều | Build được |
| 15 | `feat(front-end): redirect admins to /admin after login` | Điều hướng sau đăng nhập | Build được |

Các commit 1 đến 11 chỉ **thêm** file. `AdminPage` cũ vẫn chạy cho đến commit 12, nên ở bất kỳ
commit nào ứng dụng cũng hoạt động như trước.

```mermaid
flowchart LR
    c1["1 jwt.js"] --> c2["2 roles.js"]
    c2 --> c3["3 AdminRoute"]
    c3 --> c4["4 AdminLayout"]
    c4 --> c5["5 AdminLayout.css"]
    c5 --> c6["6 adminShared"]
    c6 --> c7["7 date range"]
    c7 --> c8["8 Revenue"]
    c8 --> c9["9 Activity"]
    c9 --> c10["10 Users"]
    c10 --> c11["11 Packages"]
    c11 --> c12["12 route /admin"]
    c12 --> c13["13 JWT sidebar"]
    c13 --> c14["14 nút chuyển"]
    c14 --> c15["15 login redirect"]
```

---

## 12. Nhật ký từng commit

Mỗi phần dưới đây có cùng cấu trúc: **Mục đích**, **File thay đổi**, **Cách hoạt động**,
**Mã nguồn chính**, **Kiểm tra**, và **Ghi chú**.

---

### Commit 1 — `feat(front-end): add JWT decode helper`

#### Mục đích

Tạo nền móng để đọc role từ token: một hàm giải mã payload của JWT và một hàm kiểm tra token đã
hết hạn hay chưa. Commit này chưa thay đổi hành vi nào của ứng dụng, vì chưa có nơi nào gọi hàm mới.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/utils/jwt.js` | Thêm | `decodeJwt`, `isTokenExpired` |
| `front-end/tests/jwt.test.js` | Thêm | 5 test cho hai hàm trên |
| `front-end/package.json` | Sửa | Thêm `tests/jwt.test.js` vào script `test:layouts` |
| `docs/admin-ui-flow.md` | Thêm | Chính tài liệu này (phần 1 đến 11 và mục này) |

#### Một JWT gồm những gì

Một JWT là ba đoạn base64url nối với nhau bằng dấu chấm:

```text
eyJhbGciOiJIUzUxMiJ9 . eyJzdWIiOiJ1MSIsInNjb3BlIjoiUk9MRV9BRE1JTiJ9 . kQ7x...
└──── header ──────┘   └────────────── payload ─────────────────┘   └ signature ┘
```

| Đoạn | Chứa gì | FE dùng không |
|---|---|---|
| Header | Thuật toán ký (`alg`), loại token (`typ`) | Không |
| Payload | Các claim: `sub`, `exp`, `email`, `scope`... | **Có**, đây là phần cần đọc |
| Signature | Chữ ký của server | Không, FE không có khóa nên không thể kiểm tra |

#### Cách `decodeJwt` hoạt động

```mermaid
flowchart TD
    A["decodeJwt(token)"] --> B{"token là chuỗi?"}
    B -- "không" --> N["return null"]
    B -- "có" --> C{"tách theo dấu chấm<br/>đủ 3 đoạn?"}
    C -- "không" --> N
    C -- "có" --> D["lấy đoạn thứ hai (payload)"]
    D --> E["đổi base64url sang base64<br/>(- thành +, _ thành /)"]
    E --> F["thêm ký tự = cho đủ bội số của 4"]
    F --> G["atob → mảng byte"]
    G --> H["TextDecoder UTF-8 → chuỗi"]
    H --> I["JSON.parse"]
    I --> J{"có lỗi?"}
    J -- "có" --> N
    J -- "không" --> R["return payload"]
```

Ba chi tiết dễ sai:

1. **base64url khác base64.** JWT dùng `-` và `_` thay cho `+` và `/`, và bỏ ký tự đệm `=`.
   `atob` chỉ hiểu base64 chuẩn, nên phải đổi ký tự và đệm lại trước khi gọi.
2. **Tiếng Việt.** `atob` trả về chuỗi mà mỗi ký tự là một byte (Latin-1). Nếu `JSON.parse` thẳng chuỗi này,
   tên có dấu như `Chu Ngọc Thắng` sẽ bị hỏng. Vì vậy mã chuyển sang mảng byte rồi giải mã UTF-8 bằng `TextDecoder`.
3. **Không bao giờ ném lỗi.** Token lưu trong localStorage có thể bị cắt, bị sửa hoặc rỗng.
   Mọi lỗi đều quy về `null` để nơi gọi xử lý đơn giản.

#### Mã nguồn

`front-end/src/utils/jwt.js`

```js
// Decode the payload of a JWT without verifying its signature.
// Only for steering the UI: the backend verifies every token it receives,
// so nothing here is a security boundary.

const base64UrlToBytes = (value) => {
  const base64 = value.replace(/-/g, '+').replace(/_/g, '/');
  const padded = base64.padEnd(Math.ceil(base64.length / 4) * 4, '=');
  return Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
};

export function decodeJwt(token) {
  if (typeof token !== 'string') return null;
  const parts = token.split('.');
  if (parts.length !== 3) return null;
  try {
    return JSON.parse(new TextDecoder().decode(base64UrlToBytes(parts[1])));
  } catch {
    return null;
  }
}

// A token without a numeric `exp` claim is treated as not expired: the backend decides.
export function isTokenExpired(token, now = Date.now()) {
  const exp = decodeJwt(token)?.exp;
  return typeof exp === 'number' ? exp * 1000 <= now : false;
}
```

#### Bảng đầu vào và đầu ra

| Đầu vào | `decodeJwt` | Lý do |
|---|---|---|
| Token hợp lệ | Object payload | Trường hợp bình thường |
| `null`, `undefined`, `''` | `null` | Không phải chuỗi hoặc rỗng |
| `'not-a-token'` | `null` | Không đủ 3 đoạn |
| `'a.b'` | `null` | Chỉ có 2 đoạn |
| `'a.%%%.c'` | `null` | Đoạn giữa không phải base64 |
| Đoạn giữa là base64 của chuỗi không phải JSON | `null` | `JSON.parse` lỗi |

| Đầu vào | `isTokenExpired` | Lý do |
|---|---|---|
| `exp` nhỏ hơn hoặc bằng thời gian hiện tại | `true` | Đã hết hạn |
| `exp` lớn hơn thời gian hiện tại | `false` | Còn hạn |
| Không có `exp` | `false` | Để backend quyết định |
| Token không giải mã được | `false` | Không đủ thông tin để kết luận là hết hạn |

Lưu ý `exp` tính bằng **giây** còn `Date.now()` tính bằng **mili giây**, nên mã nhân `exp * 1000`.

#### Mã kiểm thử

`front-end/tests/jwt.test.js`

```js
import test from 'node:test';
import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { decodeJwt, isTokenExpired } from '../src/utils/jwt.js';

const encode = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');
const makeToken = (payload) => `${encode({ alg: 'HS512', typ: 'JWT' })}.${encode(payload)}.signature`;

test('decodeJwt reads the payload of a well formed token', () => {
  const token = makeToken({ sub: 'u1', email: 'a@b.c', scope: 'ROLE_ADMIN' });
  assert.deepEqual(decodeJwt(token), { sub: 'u1', email: 'a@b.c', scope: 'ROLE_ADMIN' });
});

test('decodeJwt keeps non-ASCII characters intact', () => {
  assert.equal(decodeJwt(makeToken({ name: 'Chu Ngọc Thắng' })).name, 'Chu Ngọc Thắng');
});

test('decodeJwt returns null for anything that is not a JWT', () => {
  assert.equal(decodeJwt(null), null);
  assert.equal(decodeJwt(undefined), null);
  assert.equal(decodeJwt(''), null);
  assert.equal(decodeJwt('not-a-token'), null);
  assert.equal(decodeJwt('a.b'), null);
  assert.equal(decodeJwt('a.%%%.c'), null);
  assert.equal(decodeJwt(`a.${Buffer.from('not json').toString('base64url')}.c`), null);
});

test('isTokenExpired compares exp (seconds) with the clock', () => {
  const now = Date.UTC(2026, 0, 1);
  assert.equal(isTokenExpired(makeToken({ exp: now / 1000 - 1 }), now), true);
  assert.equal(isTokenExpired(makeToken({ exp: now / 1000 + 60 }), now), false);
});

test('isTokenExpired leaves the decision to the backend when exp is missing', () => {
  assert.equal(isTokenExpired(makeToken({ sub: 'u1' })), false);
  assert.equal(isTokenExpired('garbage'), false);
});
```

Bộ kiểm thử dùng `Buffer.from(...).toString('base64url')` của Node để dựng token giả, nên không cần
khóa bí mật hay server. Chữ ký trong test chỉ là chuỗi `signature` vì `decodeJwt` không kiểm tra nó.

#### Cách chạy kiểm thử

```bash
cd front-end
node --test tests/jwt.test.js
```

Kết quả mong đợi: 5 test đạt, 0 lỗi.

#### Kiểm tra thủ công trong trình duyệt

Mở Console của DevTools trên ứng dụng đang chạy và dán đoạn sau (không cần đăng nhập):

```js
const payload = { sub: 'u1', scope: 'ROLE_ADMIN ROLE_USER_FREE', name: 'Chu Ngọc Thắng' };
const bytes = new TextEncoder().encode(JSON.stringify(payload));
const b64 = btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
console.log(`header.${b64}.sig`);
```

Sau đó dùng chuỗi in ra để thử `decodeJwt` khi các commit sau đã nối hàm này vào giao diện.

#### Câu hỏi thường gặp

**Vì sao không dùng thư viện `jwt-decode`?**
Hàm cần thiết chỉ khoảng 15 dòng và dùng API có sẵn của trình duyệt. Thêm thư viện làm tăng kích thước
bundle và phải theo dõi cập nhật bảo mật, trong khi lợi ích gần như bằng không.

**Vì sao import có đuôi `.js` trong test?**
Test chạy bằng `node --test`, không qua Vite. Node ES module yêu cầu đường dẫn đầy đủ, nên các file
trong `tests/` import `../src/utils/jwt.js` thay vì `../src/utils/jwt`.

**`decodeJwt` có an toàn để dùng quyết định bảo mật không?**
Không. Nó chỉ đọc nội dung, không xác minh chữ ký. Xem mục 9.5.

#### Ghi chú cho người review

- Commit này không đụng đến bất kỳ file giao diện nào.
- Nếu lint báo `no-unused-vars` cho `isTokenExpired`, hãy bỏ qua: hàm được xuất ra (`export`) để dùng sau.
- File `package.json` chỉ sửa đúng một dòng: thêm `tests/jwt.test.js` vào đầu danh sách test.

---

### Commit 2 — `feat(front-end): add role helpers from JWT scope`

#### Mục đích

Dựng lớp "đọc role" trên nền `decodeJwt` của commit 1. Sau commit này, mọi nơi trong ứng dụng chỉ cần
gọi `isAdmin(token)` để biết tài khoản hiện tại có quyền quản trị hay không, thay cho năm đoạn
kiểm tra viết tay ở mục 2.3. Các đoạn cũ **chưa bị xoá** ở commit này; chúng được thay ở commit 13.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/utils/roles.js` | Thêm | `getRolesFromToken`, `hasRole`, `isAdmin`, `ADMIN_ROLE` |
| `front-end/tests/roles.test.js` | Thêm | 7 test |
| `front-end/package.json` | Sửa | Thêm `tests/roles.test.js` vào script `test:layouts` |

#### Luồng dữ liệu

```mermaid
flowchart LR
    T["token<br/>(chuỗi JWT)"] --> D["decodeJwt"]
    D --> P["payload<br/>{ scope: 'ROLE_ADMIN ROLE_USER_FREE' }"]
    P --> S["scope.split(/\\s+/)"]
    S --> F["bỏ tiền tố ROLE_"]
    F --> R["['ADMIN', 'USER_FREE']"]
    R --> H["hasRole(token, 'ADMIN')"]
    H --> A["isAdmin(token)"]
```

#### Mã nguồn

`front-end/src/utils/roles.js`

```js
import { decodeJwt } from './jwt.js';

// The backend writes roles into the `scope` claim as "ROLE_ADMIN ROLE_USER_FREE".
const ROLE_PREFIX = 'ROLE_';

export const ADMIN_ROLE = 'ADMIN';

export function getRolesFromToken(token) {
  const scope = decodeJwt(token)?.scope;
  if (typeof scope !== 'string') return [];
  return scope
    .split(/\s+/)
    .filter(Boolean)
    .map((role) => (role.startsWith(ROLE_PREFIX) ? role.slice(ROLE_PREFIX.length) : role));
}

export const hasRole = (token, role) => getRolesFromToken(token).includes(role);

// UI-only check: the signature is not verified here, the backend enforces access.
export const isAdmin = (token) => hasRole(token, ADMIN_ROLE);
```

#### Giải thích từng hàm

| Hàm | Trả về | Ghi chú |
|---|---|---|
| `getRolesFromToken(token)` | Mảng tên role không có `ROLE_` | Mảng rỗng nếu token hỏng hoặc không có `scope` |
| `hasRole(token, role)` | `boolean` | So khớp chính xác, phân biệt hoa thường |
| `isAdmin(token)` | `boolean` | Tương đương `hasRole(token, 'ADMIN')` |
| `ADMIN_ROLE` | `'ADMIN'` | Hằng số để không gõ chuỗi thô ở nơi khác |

#### Vì sao tách theo `\s+` và `filter(Boolean)`

`scope` do `StringJoiner(" ")` tạo ra nên thường chỉ có một dấu cách giữa hai role. Tuy vậy:

- Một `scope` rỗng (user chưa có role nào) cho ra chuỗi `""`. `"".split(/\s+/)` trả về `['']`, một phần tử rỗng.
  `filter(Boolean)` loại phần tử này nên kết quả là `[]` thay vì `['']`.
- Khoảng trắng đầu hoặc cuối chuỗi cũng sinh ra phần tử rỗng và được xử lý bởi cùng bước này.

#### Vì sao so khớp chính xác

Hàm không dùng `includes('ADMIN')` trên chuỗi mà so từng phần tử của mảng. Nhờ vậy một role như
`ROLE_ADMINISTRATOR` **không** bị nhận nhầm thành admin. Test `isAdmin` có kiểm tra đúng trường hợp này.

```text
scope = "ROLE_ADMINISTRATOR"

  Cách sai:   scope.includes('ADMIN')              → true   (nhận nhầm)
  Cách đúng:  ['ADMINISTRATOR'].includes('ADMIN')  → false
```

#### Những thứ cố ý không còn được dùng làm căn cứ

| Căn cứ cũ | Vì sao bỏ |
|---|---|
| `user.roles[].name` hoặc `.code` | Dữ liệu lưu trong localStorage, có thể cũ hơn token |
| `user.email === 'admin@aislide.com'` | Lối tắt tạm, ai đăng ký email này cũng thành admin ở giao diện |
| `ROLE_ADMIN` viết thẳng ở nhiều nơi | Đã gom về `ADMIN_ROLE` và tiền tố xử lý một lần |

Test `an admin email or a stale user object cannot grant admin on its own` khoá hành vi này:
token có `email = admin@aislide.com` nhưng `scope = ROLE_USER_FREE` phải cho kết quả `false`.

#### Mã kiểm thử

`front-end/tests/roles.test.js`

```js
import test from 'node:test';
import assert from 'node:assert/strict';
import { Buffer } from 'node:buffer';
import { ADMIN_ROLE, getRolesFromToken, hasRole, isAdmin } from '../src/utils/roles.js';

const encode = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');
const makeToken = (payload) => `${encode({ alg: 'HS512', typ: 'JWT' })}.${encode(payload)}.signature`;

test('roles are read from scope without the ROLE_ prefix', () => {
  const token = makeToken({ scope: 'ROLE_ADMIN ROLE_USER_FREE' });
  assert.deepEqual(getRolesFromToken(token), ['ADMIN', 'USER_FREE']);
});

test('a single role and extra whitespace are handled', () => {
  assert.deepEqual(getRolesFromToken(makeToken({ scope: 'ROLE_USER_PRO' })), ['USER_PRO']);
  assert.deepEqual(getRolesFromToken(makeToken({ scope: '  ROLE_ADMIN   ROLE_USER_ULTRA ' })), ['ADMIN', 'USER_ULTRA']);
});

test('a scope entry without the prefix is kept as it is', () => {
  assert.deepEqual(getRolesFromToken(makeToken({ scope: 'ADMIN' })), ['ADMIN']);
});

test('missing, empty or malformed scope gives no roles', () => {
  assert.deepEqual(getRolesFromToken(makeToken({})), []);
  assert.deepEqual(getRolesFromToken(makeToken({ scope: '' })), []);
  assert.deepEqual(getRolesFromToken(makeToken({ scope: ['ROLE_ADMIN'] })), []);
  assert.deepEqual(getRolesFromToken('garbage'), []);
  assert.deepEqual(getRolesFromToken(null), []);
});

test('isAdmin is true only when ADMIN is one of the roles', () => {
  assert.equal(isAdmin(makeToken({ scope: 'ROLE_ADMIN ROLE_USER_FREE' })), true);
  assert.equal(isAdmin(makeToken({ scope: 'ROLE_ADMIN' })), true);
  assert.equal(isAdmin(makeToken({ scope: 'ROLE_USER_FREE' })), false);
  assert.equal(isAdmin(makeToken({ scope: 'ROLE_ADMINISTRATOR' })), false);
  assert.equal(isAdmin(null), false);
});

test('an admin email or a stale user object cannot grant admin on its own', () => {
  assert.equal(isAdmin(makeToken({ email: 'admin@aislide.com', scope: 'ROLE_USER_FREE' })), false);
});

test('hasRole and ADMIN_ROLE agree', () => {
  const token = makeToken({ scope: 'ROLE_ADMIN' });
  assert.equal(hasRole(token, ADMIN_ROLE), true);
  assert.equal(hasRole(token, 'USER_FREE'), false);
});
```

#### Ma trận các trường hợp đã kiểm thử

| # | `scope` | `getRolesFromToken` | `isAdmin` |
|---|---|---|---|
| 1 | `ROLE_ADMIN ROLE_USER_FREE` | `['ADMIN', 'USER_FREE']` | `true` |
| 2 | `ROLE_USER_PRO` | `['USER_PRO']` | `false` |
| 3 | `  ROLE_ADMIN   ROLE_USER_ULTRA ` | `['ADMIN', 'USER_ULTRA']` | `true` |
| 4 | `ADMIN` (không có tiền tố) | `['ADMIN']` | `true` |
| 5 | thiếu claim | `[]` | `false` |
| 6 | `''` | `[]` | `false` |
| 7 | mảng `['ROLE_ADMIN']` thay vì chuỗi | `[]` | `false` |
| 8 | `ROLE_ADMINISTRATOR` | `['ADMINISTRATOR']` | `false` |
| 9 | token không phải JWT | `[]` | `false` |
| 10 | `null` | `[]` | `false` |

Dòng 4 (không có tiền tố) là phòng hờ: nếu sau này backend đổi cách ghi `scope`, FE vẫn hoạt động.

#### Cách chạy kiểm thử

```bash
cd front-end
node --test tests/jwt.test.js tests/roles.test.js
```

Kết quả mong đợi: 12 test đạt (5 của commit 1 và 7 của commit này).

#### Cách dùng ở các commit sau

Các component sẽ đọc `token` từ store rồi truyền cho `isAdmin`:

```jsx
import { useAuthStore } from '../../store';
import { isAdmin } from '../../utils/roles';

function Example() {
  const token = useAuthStore((state) => state.token);
  return isAdmin(token) ? <AdminOnlyButton /> : null;
}
```

Dùng selector `(state) => state.token` thay vì `useAuthStore()` không đối số để component chỉ render lại
khi token đổi, không bị ảnh hưởng bởi `user` hay `pendingEmail` thay đổi.

Ngoài component, có thể đọc trực tiếp bằng `useAuthStore.getState().token`, ví dụ trong hàm điều hướng
sau đăng nhập (commit 15).

```mermaid
sequenceDiagram
    participant C as Component
    participant S as useAuthStore
    participant R as roles.js
    participant J as jwt.js
    C->>S: useAuthStore(state => state.token)
    S-->>C: token
    C->>R: isAdmin(token)
    R->>J: decodeJwt(token)
    J-->>R: payload hoặc null
    R-->>C: true / false
```

#### Câu hỏi thường gặp

**Token được làm mới thì role có cập nhật không?**
Có. `updateTokens` trong store ghi đè `token`, và `isAdmin` luôn tính lại từ giá trị hiện tại.
Nếu quyền của người dùng đổi ở server, role mới xuất hiện từ lần token được cấp lại (đăng nhập lại hoặc refresh).

**Có cache kết quả giải mã không?**
Không. Giải mã một payload nhỏ mất vài micro giây, và ứng dụng chỉ gọi vài lần mỗi lần render.
Cache làm tăng độ phức tạp mà không có lợi ích đo được.

**Vì sao `ADMIN_ROLE` được xuất ra nhưng chưa thấy dùng?**
Để các commit sau (route guard, nút chuyển giao diện) cùng dùng một hằng số.

#### Ghi chú cho người review

- Commit này chỉ thêm code thuần, không có thay đổi hành vi nhìn thấy được.
- Nếu muốn thử nhanh trong Console, chạy `isAdmin(useAuthStore.getState().token)` sau khi import bằng DevTools của Vite.

---

### Commit 3 — `feat(front-end): add AdminRoute guard`

#### Mục đích

Tạo một component bọc ngoài khu vực `/admin`: chỉ người đã đăng nhập **và** có role ADMIN trong token
mới được render nội dung bên trong. Commit này chưa gắn component vào router (việc đó ở commit 12),
nên ứng dụng chưa thay đổi hành vi.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/components/layout/AdminRoute.jsx` | Thêm | Route guard theo role |

#### Quy tắc quyết định

| Trạng thái | Kết quả | Cách chuyển hướng |
|---|---|---|
| Chưa đăng nhập | Về trang đăng nhập | `<Navigate to="/login" replace />` |
| Đã đăng nhập, không có role ADMIN | Về trang chủ của USER, kèm thông báo lỗi | `<Navigate to="/dashboard" replace />` |
| Đã đăng nhập, có role ADMIN | Hiển thị nội dung bên trong | `return children` |

```mermaid
flowchart TD
    R(["Render AdminRoute"]) --> A{"isAuthenticated?"}
    A -- "không" --> L["Navigate /login"]
    A -- "có" --> B{"isAdmin(token)?"}
    B -- "không" --> W["Hiện toast 1 lần"] --> D["Navigate /dashboard"]
    B -- "có" --> C["Render children"]
```

#### Mã nguồn

`front-end/src/components/layout/AdminRoute.jsx`

```jsx
import React from 'react';
import { Navigate } from 'react-router-dom';
import { useAuthStore, useUIStore } from '../../store';
import { useI18n } from '../../i18n/I18nContext';
import { isAdmin } from '../../utils/roles';

// Wraps the /admin area. This only steers the interface: the backend still rejects
// every admin API call that does not carry the ADMIN role.
export default function AdminRoute({ children }) {
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  const token = useAuthStore((state) => state.token);
  const addToast = useUIStore((state) => state.addToast);
  const { tr } = useI18n();
  const warned = React.useRef(false);

  const allowed = isAuthenticated && isAdmin(token);
  const denied = isAuthenticated && !allowed;

  React.useEffect(() => {
    // StrictMode runs effects twice in development; warn only once per visit.
    if (denied && !warned.current) {
      warned.current = true;
      addToast(tr('Bạn không có quyền truy cập trang quản trị!'), 'error');
    }
  }, [denied, addToast, tr]);

  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (!allowed) return <Navigate to="/dashboard" replace />;
  return children;
}
```

#### So sánh với `PrivateRoute` hiện có

`App.jsx` đã có `PrivateRoute` chỉ kiểm tra đăng nhập:

```jsx
function PrivateRoute({ children }) {
  const { isAuthenticated } = useAuthStore();
  return isAuthenticated ? children : <Navigate to="/login" replace />;
}
```

`AdminRoute` làm thêm bước kiểm tra role. Hai component có cùng kiểu dùng (`children`), nên khi
gắn vào router ở commit 12 chỉ cần thay `PrivateRoute` bằng `AdminRoute` cho nhóm `/admin`.

| | `PrivateRoute` | `AdminRoute` |
|---|---|---|
| Kiểm tra đăng nhập | Có | Có |
| Kiểm tra role | Không | `isAdmin(token)` |
| Thông báo khi bị chặn | Không | Toast lỗi |
| Đích khi bị chặn | `/login` | `/login` hoặc `/dashboard` |

#### Các quyết định thiết kế

**1. Vì sao chuyển người không phải admin về `/dashboard` mà không phải `/login`?**
Họ đã đăng nhập hợp lệ, chỉ thiếu quyền. Đưa về trang đăng nhập sẽ khiến họ tưởng phiên đã hết hạn,
và `PublicOnlyRoute` lại đẩy ngược về `/dashboard` nên gây một vòng chuyển hướng thừa.

**2. Vì sao dùng `replace`?**
Với `replace`, URL `/admin/...` bị thay thế trong lịch sử trình duyệt. Nếu không, nút Back sẽ quay về
`/admin/...` rồi bị chặn lần nữa, tạo cảm giác bị kẹt.

**3. Vì sao toast nằm trong `useEffect` chứ không gọi trực tiếp lúc render?**
Gọi `addToast` trong lúc render là một tác dụng phụ (side effect) làm cập nhật store trong khi React
đang render, dẫn đến cảnh báo và có thể lặp vô hạn. `useEffect` là chỗ đúng cho việc này.

**4. Vì sao có `useRef` chặn lặp?**
`main.jsx` bọc ứng dụng trong `React.StrictMode`. Ở môi trường phát triển, StrictMode cố ý chạy mỗi effect
hai lần để lộ lỗi. Không có chốt chặn, người dùng sẽ thấy hai toast giống hệt nhau (và vì id của toast là
`Date.now()`, hai toast tạo cùng mili giây còn trùng `key`). Ref được giữ nguyên giữa hai lần chạy giả lập,
nên toast chỉ hiện một lần. Ở bản production không có StrictMode nên ref cũng không gây hại.

**5. Vì sao dùng selector `useAuthStore((state) => state.token)`?**
Component chỉ render lại khi `isAuthenticated` hoặc `token` đổi. Cách viết `const { isAuthenticated } = useAuthStore()`
của `PrivateRoute` đăng ký theo dõi toàn bộ store, nên render lại khi bất kỳ trường nào đổi (ví dụ `user.plan`
được `SubscriptionSync` cập nhật).

#### Hành vi khi token thay đổi giữa chừng

```mermaid
sequenceDiagram
    participant U as Admin đang ở /admin/users
    participant G as AdminRoute
    participant S as useAuthStore
    participant X as Axios interceptor
    U->>X: Gọi API, access token hết hạn
    X->>S: updateTokens(tokenMới, refreshTokenMới)
    S-->>G: token đổi → render lại
    G->>G: isAdmin(tokenMới)
    alt Vẫn còn scope ROLE_ADMIN
        G-->>U: Giữ nguyên trang
    else Quyền đã bị thu hồi ở server
        G-->>U: Navigate /dashboard + toast
    end
```

Nhờ vậy, nếu quản trị viên khác thu hồi quyền của một Admin, sau lần refresh token kế tiếp giao diện
sẽ tự đưa người đó ra khỏi `/admin`.

#### Những gì component này không làm

| Không làm | Lý do |
|---|---|
| Kiểm tra chữ ký JWT | FE không có khóa bí mật |
| Từ chối token hết hạn | Xem mục 9.4: tránh đá Admin ra khi tải lại trang trước khi token được làm mới |
| Thay thế `@PreAuthorize` | Đây chỉ là điều hướng giao diện |
| Hiển thị trang 403 riêng | Dùng toast và chuyển hướng cho gọn, đủ cho quy mô đồ án |

#### Danh sách kiểm tra thủ công (làm sau khi commit 12 gắn route)

| # | Bước | Kết quả mong đợi |
|---|---|---|
| 1 | Chưa đăng nhập, mở `/admin/users` | Về `/login`, không có toast |
| 2 | Đăng nhập USER thường, gõ `/admin/users` | Về `/dashboard`, có đúng 1 toast lỗi |
| 3 | Đăng nhập ADMIN, mở `/admin/users` | Thấy trang quản lý thành viên |
| 4 | Ở bước 2, bấm Back | Không quay lại `/admin/users` (đã `replace`) |
| 5 | Đăng nhập ADMIN, xoá `auth-storage` trong localStorage, tải lại | Về `/login` |
| 6 | Dán `scope` giả vào token trong localStorage | Thấy khung admin nhưng mọi API trả lỗi quyền |

Bước 6 minh hoạ điều đã nói ở mục 9.5: giao diện chỉ là lớp tiện lợi, không phải lớp bảo mật.

#### Ghi chú cho người review

- Component dùng `useI18n()` để dịch thông báo, giống các trang khác. Chuỗi tiếng Việt gốc làm khoá dịch.
- Chuỗi `Bạn không có quyền truy cập trang quản trị!` đã tồn tại trong `AdminPage` cũ nên không cần thêm bản dịch mới.
- Commit chưa import `AdminRoute` ở đâu, nên ESLint và build không bị ảnh hưởng.

---

### Commit 4 — `feat(front-end): add AdminLayout shell`

#### Mục đích

Dựng **khung** của giao diện admin: thanh bên riêng, thanh tiêu đề riêng và vùng nội dung nhận trang con qua
`<Outlet />`. Đây là phần làm cho admin "ở một giao diện khác" so với USER. Commit này chỉ có cấu trúc
(JSX); phần trình bày (CSS) nằm ở commit 5 để mỗi commit chỉ làm một việc. Chưa gắn vào router.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/components/layout/AdminLayout.jsx` | Thêm | Khung giao diện admin |

#### Cây component

```mermaid
flowchart TD
    L["AdminLayout"] --> SH["div.admin-shell"]
    SH --> SB["aside.admin-sidebar"]
    SH --> BD["div.admin-shell-body"]
    SB --> TOP["div.admin-sidebar-top<br/>brand + nút thu gọn"]
    SB --> NAV["nav.admin-sidebar-nav<br/>2 nhóm, 4 liên kết"]
    SB --> BOT["div.admin-sidebar-bottom<br/>người dùng + đăng xuất"]
    BD --> HD["header.admin-topbar<br/>tiêu đề + InterfaceSwitchers"]
    BD --> MN["main.admin-main<br/>Outlet"]
    L --> TC["ToastContainer"]
    L --> DH["DialogHost"]
    L --> UN["UpdateNotice"]
```

#### Bố cục

```text
┌───────────────────┬────────────────────────────────────────────┐
│ ⛨ LecGen Admin  « │ Doanh thu & Giao dịch              ☼  ◐    │  ← admin-topbar
│                   ├────────────────────────────────────────────┤
│ THỐNG KÊ          │                                            │
│  ↗ Doanh thu &    │                                            │
│    Giao dịch      │                                            │
│  ∿ Hoạt động &    │            <Outlet />                      │
│    AI Usage       │      (trang admin đang chọn)               │
│ QUẢN LÝ           │                                            │
│  ☰ Quản lý thành  │                                            │
│    viên           │                                            │
│  ▭ Giá gói cước   │                                            │
│                   │                                            │
│ ───────────────── │                                            │
│ ◉ Tên             │                                            │
│   Admin           │                                            │
│ ⎋ Đăng xuất       │                                            │
└───────────────────┴────────────────────────────────────────────┘
   admin-sidebar          admin-shell-body → admin-main
```

#### Mã nguồn

`front-end/src/components/layout/AdminLayout.jsx`

```jsx
import React from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Activity, CreditCard, LogOut, PanelLeftClose, PanelLeftOpen, Shield, TrendingUp, UserRound, Users,
} from 'lucide-react';
import { useAuthStore } from '../../store';
import { authService } from '../../services/authService';
import { useI18n } from '../../i18n/I18nContext';
import InterfaceSwitchers from '../common/InterfaceSwitchers';
import ToastContainer from '../common/Toast';
import DialogHost from '../common/DialogHost';
import UpdateNotice from '../common/UpdateNotice';

const STORAGE_KEY = 'lecgen.admin-sidebar-collapsed';

const NAV_GROUPS = [
  {
    label: 'Thống kê',
    items: [
      { to: '/admin/revenue', label: 'Doanh thu & Giao dịch', icon: TrendingUp },
      { to: '/admin/activity', label: 'Hoạt động & AI Usage', icon: Activity },
    ],
  },
  {
    label: 'Quản lý',
    items: [
      { to: '/admin/users', label: 'Quản lý thành viên', icon: Users },
      { to: '/admin/packages', label: 'Giá gói cước', icon: CreditCard },
    ],
  },
];

function readCollapsedState() {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    return saved === null ? window.innerWidth <= 760 : saved === 'true';
  } catch {
    return window.innerWidth <= 760;
  }
}

// Frame of the whole /admin area: its own sidebar and top bar, with the active admin page
// rendered through <Outlet />. It is deliberately separate from the user layout.
export default function AdminLayout() {
  const { user, logout } = useAuthStore();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const { tr } = useI18n();
  const [collapsed, setCollapsed] = React.useState(readCollapsedState);

  React.useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, String(collapsed));
    } catch {
      // Keep the preference for this session if storage is unavailable.
    }
  }, [collapsed]);

  const activeItem = NAV_GROUPS.flatMap((group) => group.items)
    .find((item) => pathname === item.to || pathname.startsWith(`${item.to}/`));
  const title = activeItem ? tr(activeItem.label) : tr('Quản trị hệ thống');
  const toggleLabel = collapsed ? tr('Mở rộng thanh bên') : tr('Thu gọn thanh bên');

  const handleLogout = async () => {
    try {
      await authService.logout();
    } catch (error) {
      console.error('Lỗi khi gọi API đăng xuất:', error);
    } finally {
      logout();
      navigate('/');
    }
  };

  return (
    <>
      <div className="admin-shell">
        <aside className={`admin-sidebar${collapsed ? ' is-collapsed' : ''}`}>
          <div className="admin-sidebar-top">
            <NavLink to="/admin" className="admin-sidebar-brand" title="LecGen Admin">
              <span className="admin-sidebar-logo"><Shield size={18} /></span>
              <span className="admin-sidebar-brand-name">Lec<span>Gen</span> Admin</span>
            </NavLink>
            <button
              type="button"
              className="admin-sidebar-toggle"
              onClick={() => setCollapsed((value) => !value)}
              aria-label={toggleLabel}
              title={toggleLabel}
              aria-expanded={!collapsed}
            >
              {collapsed ? <PanelLeftOpen size={19} /> : <PanelLeftClose size={19} />}
            </button>
          </div>

          <nav className="admin-sidebar-nav" aria-label={tr('Mục quản trị')}>
            {NAV_GROUPS.map((group) => (
              <div className="admin-sidebar-group" key={group.label}>
                <div className="admin-sidebar-group-label">{tr(group.label)}</div>
                {group.items.map(({ to, label, icon: Icon }) => (
                  <NavLink
                    key={to}
                    to={to}
                    className={({ isActive }) => `admin-sidebar-link${isActive ? ' active' : ''}`}
                    title={tr(label)}
                  >
                    <Icon size={19} />
                    <span>{tr(label)}</span>
                  </NavLink>
                ))}
              </div>
            ))}
          </nav>

          <div className="admin-sidebar-bottom">
            <div className="admin-sidebar-user" title={user?.name || tr('Tài khoản')}>
              {user?.avatar
                ? <img src={user.avatar} alt="" />
                : <span className="admin-sidebar-avatar"><UserRound size={18} /></span>}
              <span className="admin-sidebar-user-copy">
                <strong>{user?.name || tr('Tài khoản')}</strong>
                <small>Admin</small>
              </span>
            </div>
            <button type="button" className="admin-sidebar-link danger" onClick={handleLogout} title={tr('Đăng xuất')}>
              <LogOut size={19} />
              <span>{tr('Đăng xuất')}</span>
            </button>
          </div>
        </aside>

        <div className="admin-shell-body">
          <header className="admin-topbar">
            <h1 className="admin-topbar-title">{title}</h1>
            <div className="admin-topbar-actions" aria-label={tr('Tùy chọn giao diện')}>
              <InterfaceSwitchers />
            </div>
          </header>
          <main className="admin-main">
            <Outlet />
          </main>
        </div>
      </div>
      <ToastContainer />
      <DialogHost />
      <UpdateNotice />
    </>
  );
}
```

#### Thành phần chính

##### 1. `NAV_GROUPS` — nguồn dữ liệu duy nhất cho menu

Menu được mô tả bằng một mảng hằng số thay vì viết tay từng thẻ. Thêm một trang admin mới chỉ cần thêm
một phần tử vào mảng, và cùng mảng đó cũng quyết định tiêu đề trên thanh trên cùng.

| Nhóm | Đích | Nhãn | Biểu tượng |
|---|---|---|---|
| Thống kê | `/admin/revenue` | Doanh thu & Giao dịch | `TrendingUp` |
| Thống kê | `/admin/activity` | Hoạt động & AI Usage | `Activity` |
| Quản lý | `/admin/users` | Quản lý thành viên | `Users` |
| Quản lý | `/admin/packages` | Giá gói cước | `CreditCard` |

Các nhãn tiếng Việt đã có sẵn trong `AdminPage` cũ (tab cũ) nên bộ dịch i18n dùng lại được.

##### 2. `NavLink` thay cho `Link`

`NavLink` của React Router tự tính trạng thái đang chọn (`isActive`) và gắn class `active`.
Không cần viết lại hàm `isActive` như `AppSidebar` đang làm. Vì bốn đường dẫn không lồng nhau nên không
cần tham số `end`.

##### 3. Tiêu đề trên thanh trên cùng

```js
const activeItem = NAV_GROUPS.flatMap((group) => group.items)
  .find((item) => pathname === item.to || pathname.startsWith(`${item.to}/`));
const title = activeItem ? tr(activeItem.label) : tr('Quản trị hệ thống');
```

Khi ở `/admin/users` tiêu đề là "Quản lý thành viên". Ở một đường dẫn lạ (ví dụ `/admin`
trong thoáng chốc trước khi chuyển hướng) tiêu đề rơi về "Quản trị hệ thống".

##### 4. Trạng thái thu gọn thanh bên

Trạng thái được lưu trong `localStorage` với khoá riêng `lecgen.admin-sidebar-collapsed`, tách biệt khoá
của sidebar USER (`lecgen.sidebar-collapsed`). Nhờ vậy việc thu gọn bên này không làm đổi bên kia.
Mọi truy cập `localStorage` đều bọc `try/catch` vì trình duyệt ở chế độ riêng tư có thể ném lỗi.

##### 5. Đăng xuất

Hàm `handleLogout` giống `AppSidebar`: gọi `authService.logout()`, bỏ qua lỗi mạng (chỉ ghi log), rồi luôn
`logout()` ở store và chuyển về trang chủ. Người dùng không bao giờ bị kẹt ở trạng thái đã bấm đăng xuất
nhưng token vẫn còn.

##### 6. Vì sao tự render `ToastContainer`, `DialogHost`, `UpdateNotice`

Ba thành phần này hiện được `Layout` trong `App.jsx` render. Vì `AdminLayout` không đi qua `Layout` đó, nó phải
tự render để toast và hộp thoại xác nhận (`confirmDialog`) vẫn hoạt động trong trang admin. Thiếu một trong ba, các
trang admin sẽ báo lỗi mà không thấy thông báo.

#### Điều chưa có ở commit này

| Thứ còn thiếu | Commit bổ sung |
|---|---|
| CSS, hiện tại các class chưa có định nghĩa | 5 |
| Nút "Chuyển sang giao diện người dùng" | 14 |
| Gắn vào router | 12 |
| Các trang con để `<Outlet />` hiển thị | 8 đến 11 |

Vì chưa import CSS, nếu tạm gắn component này vào router ở thời điểm này, bạn sẽ thấy trang không có style.
Đây là chủ ý để diff của commit 5 chỉ gồm phần trình bày.

#### Truy cập bàn phím và trợ năng

| Thành phần | Thuộc tính |
|---|---|
| `nav` | `aria-label` = "Mục quản trị" để trình đọc màn hình biết đây là vùng điều hướng |
| Nút thu gọn | `aria-label`, `title`, `aria-expanded` phản ánh trạng thái |
| Liên kết | `title` hiển thị nhãn khi thanh bên thu gọn chỉ còn biểu tượng |
| Ảnh đại diện | `alt=""` vì tên người dùng đã nằm ngay cạnh |

#### Quan hệ với layout của USER

| | Layout USER (`Layout` + `AppSidebar`) | Layout ADMIN (`AdminLayout`) |
|---|---|---|
| Thanh bên | `AppSidebar`, có Tạo slide, Kịch bản, Tài liệu... | `admin-sidebar`, chỉ có 4 mục quản trị |
| Thanh trên | Không có (nội dung từng trang tự lo) | `admin-topbar` có tiêu đề mục đang xem |
| Vùng nội dung | `children` | `<Outlet />` |
| Chọn ngôn ngữ, giao diện | Nằm dưới thanh bên | Nằm ở thanh trên |
| Khoá lưu trạng thái thu gọn | `lecgen.sidebar-collapsed` | `lecgen.admin-sidebar-collapsed` |

```mermaid
flowchart LR
    subgraph USER["Giao diện USER"]
        U1["Layout sidebar"] --> U2["AppSidebar"]
        U1 --> U3["children"]
    end
    subgraph ADMIN["Giao diện ADMIN"]
        A1["AdminLayout"] --> A2["admin-sidebar"]
        A1 --> A3["admin-topbar"]
        A1 --> A4["Outlet"]
    end
```

#### Kiểm tra

Commit này chạy lint và build thành công:

```bash
cd front-end
npx eslint src/components/layout/AdminLayout.jsx
npx vite build
```

Vì component chưa được import ở đâu, `vite build` không đóng gói nó; lint là bước xác nhận cú pháp và
import đều đúng (đường dẫn tới `Toast`, `DialogHost`, `UpdateNotice`, `InterfaceSwitchers`, `authService`).

#### Ghi chú cho người review

- Nhãn của nhóm ("Thống kê", "Quản lý") là chuỗi mới, nếu muốn dịch sang tiếng Anh cần thêm vào bộ từ điển i18n.
- Component không nhận props; mọi dữ liệu đến từ store, router và i18n.
- Nút "Đăng xuất" dùng class `admin-sidebar-link danger` để tái sử dụng kiểu của liên kết, chỉ đổi màu ở CSS.

---

### Commit 5 — `style(front-end): add AdminLayout styles`

#### Mục đích

Thêm phần trình bày cho khung admin ở commit 4: thanh bên cố định, thanh trên dính (sticky), trạng thái thu gọn
và giao diện trên màn hình nhỏ. Commit này chỉ gồm một file CSS mới và một dòng `import` trong `AdminLayout.jsx`.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/components/layout/AdminLayout.css` | Thêm | Toàn bộ style của khung admin |
| `front-end/src/components/layout/AdminLayout.jsx` | Sửa | Thêm `import './AdminLayout.css';` (+1 dòng) |

#### Nguyên tắc: dùng token của theme, không viết màu cứng

Dự án có hai theme (tối và sáng) chuyển bằng thuộc tính `html[data-theme='light']`. Các biến màu dùng chung
được khai báo trong `theme.css`. CSS của khung admin chỉ đọc các biến này, nên hai theme đều chạy mà không
cần viết lại từng quy tắc.

| Biến | Dùng cho |
|---|---|
| `--app-canvas` | Nền toàn trang và nền mờ của thanh trên |
| `--app-surface` | Nền thanh bên |
| `--app-border` | Đường viền thanh bên, thanh trên, vùng dưới của thanh bên |
| `--app-text` | Chữ chính |
| `--app-text-secondary` | Chữ phụ: liên kết chưa chọn, nhãn nhóm, phụ đề |

Chỉ có một nhóm màu viết cứng: màu nhấn tím của mục đang chọn (`#675ff0` ở theme tối, `#4f46c8` ở theme sáng),
khớp với màu tab đang chọn trong `AdminPage.css` cũ để giao diện không bị lệch tông.

#### Phân vùng bố cục

```text
          admin-shell  (min-height: 100vh)
┌─────────────────────────────────────────────────────────┐
│ admin-sidebar        │ admin-shell-body                 │
│ position: fixed      │ margin-left: var(--admin-        │
│ width: 256px         │            sidebar-size)         │
│                      │ ┌──────────────────────────────┐ │
│                      │ │ admin-topbar  (sticky, 60px) │ │
│                      │ ├──────────────────────────────┤ │
│                      │ │ admin-main                   │ │
│                      │ │   <Outlet />                 │ │
│                      │ └──────────────────────────────┘ │
└─────────────────────────────────────────────────────────┘
```

Thanh bên dùng `position: fixed` nên cuộn trang không làm nó trôi theo; phần thân bù chỗ bằng `margin-left`.
Cả hai cùng đọc **một** biến CSS `--admin-sidebar-size`, nên đổi kích thước ở một nơi là cả khung khớp theo.

```mermaid
flowchart LR
    V["--admin-sidebar-size"] --> S["admin-sidebar<br/>width"]
    V --> B["admin-shell-body<br/>margin-left"]
    C[".is-collapsed"] -->|"đặt lại biến = 76px"| V
    M["@media max-width 760px"] -->|"đặt lại biến = 68px"| V
```

#### Mã nguồn

`front-end/src/components/layout/AdminLayout.css`

```css
/* Frame of the /admin area. Colours come from the shared theme tokens, so the light and
   dark themes both work without extra rules. */
.admin-shell {
  --admin-sidebar-size: 256px;
  min-height: 100vh;
  color: var(--app-text);
  background: var(--app-canvas);
}

/* ── sidebar ── */
.admin-sidebar {
  position: fixed;
  z-index: 110;
  inset: 0 auto 0 0;
  width: var(--admin-sidebar-size);
  display: flex;
  flex-direction: column;
  padding: 16px 12px 12px;
  background: var(--app-surface);
  border-right: 1px solid var(--app-border);
  transition: width 180ms ease;
}

.admin-sidebar.is-collapsed { --admin-sidebar-size: 76px; }

.admin-sidebar-top {
  min-height: 44px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 24px;
}

.admin-sidebar-brand {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
  color: inherit;
  text-decoration: none;
}

.admin-sidebar-logo {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  border-radius: 10px;
  background: linear-gradient(135deg, #675ff0, #e45b9a);
}

.admin-sidebar-brand-name {
  overflow: hidden;
  font: 800 17px/1 var(--font-heading);
  white-space: nowrap;
}

.admin-sidebar-brand-name span {
  background: linear-gradient(135deg, #8e70ff, #e45b9a);
  background-clip: text;
  -webkit-text-fill-color: transparent;
}

.admin-sidebar-toggle {
  width: 36px;
  height: 36px;
  flex: 0 0 36px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--app-text-secondary);
  background: transparent;
  border: 1px solid transparent;
  border-radius: 8px;
  cursor: pointer;
}

.admin-sidebar-toggle:hover {
  color: var(--app-text);
  background: color-mix(in srgb, var(--app-text) 7%, transparent);
  border-color: var(--app-border);
}

.admin-sidebar-nav {
  min-height: 0;
  flex: 1;
  overflow-x: hidden;
  overflow-y: auto;
  scrollbar-width: thin;
}

.admin-sidebar-group { margin-bottom: 18px; }

.admin-sidebar-group-label {
  padding: 0 12px;
  margin-bottom: 6px;
  color: var(--app-text-secondary);
  font-size: .68rem;
  font-weight: 700;
  letter-spacing: .08em;
  text-transform: uppercase;
}

.admin-sidebar-link {
  width: 100%;
  min-height: 44px;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 12px;
  margin-bottom: 4px;
  overflow: hidden;
  color: var(--app-text-secondary);
  font: inherit;
  text-align: left;
  text-decoration: none;
  white-space: nowrap;
  background: transparent;
  border: 0;
  border-radius: 9px;
  cursor: pointer;
  transition: color 140ms ease, background 140ms ease;
}

.admin-sidebar-link svg { flex: 0 0 19px; }
.admin-sidebar-link span { overflow: hidden; text-overflow: ellipsis; }

.admin-sidebar-link:hover {
  color: var(--app-text);
  background: color-mix(in srgb, var(--app-text) 6%, transparent);
}

.admin-sidebar-link.active {
  color: #675ff0;
  background: rgba(108, 99, 255, .12);
  font-weight: 650;
}

html[data-theme='light'] .admin-sidebar-link.active { color: #4f46c8; background: #eeedff; }

.admin-sidebar-link.danger:hover { color: #f87171; background: rgba(248, 113, 113, .12); }

.admin-sidebar-bottom {
  padding-top: 12px;
  border-top: 1px solid var(--app-border);
}

.admin-sidebar-user {
  min-height: 48px;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 0 8px;
  margin-bottom: 6px;
}

.admin-sidebar-user img,
.admin-sidebar-avatar {
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  border-radius: 50%;
  object-fit: cover;
}

.admin-sidebar-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--app-text-secondary);
  background: color-mix(in srgb, var(--app-text) 8%, transparent);
}

.admin-sidebar-user-copy { min-width: 0; display: flex; flex-direction: column; }
.admin-sidebar-user-copy strong { overflow: hidden; font-size: .86rem; text-overflow: ellipsis; white-space: nowrap; }
.admin-sidebar-user-copy small { color: var(--app-text-secondary); font-size: .72rem; }

/* ── collapsed sidebar: icons only ── */
.admin-sidebar.is-collapsed .admin-sidebar-top { flex-direction: column; }
.admin-sidebar.is-collapsed .admin-sidebar-brand-name,
.admin-sidebar.is-collapsed .admin-sidebar-link span,
.admin-sidebar.is-collapsed .admin-sidebar-group-label,
.admin-sidebar.is-collapsed .admin-sidebar-user-copy { display: none; }
.admin-sidebar.is-collapsed .admin-sidebar-link { justify-content: center; padding: 0; }
.admin-sidebar.is-collapsed .admin-sidebar-user { justify-content: center; padding: 0; }

/* ── body: top bar and page area ── */
.admin-shell-body {
  min-height: 100vh;
  margin-left: var(--admin-sidebar-size);
  transition: margin-left 180ms ease;
}

.admin-topbar {
  position: sticky;
  top: 0;
  z-index: 90;
  min-height: 60px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 0 clamp(20px, 4vw, 56px);
  background: color-mix(in srgb, var(--app-canvas) 88%, transparent);
  border-bottom: 1px solid var(--app-border);
  backdrop-filter: blur(8px);
}

.admin-topbar-title { margin: 0; font-size: 1.05rem; font-weight: 700; }
.admin-topbar-actions { display: flex; align-items: center; gap: 10px; }

.admin-main { min-width: 0; }

@media (max-width: 760px) {
  .admin-shell { --admin-sidebar-size: 68px; }
  .admin-sidebar { padding: 12px 7px; }
  .admin-sidebar:not(.is-collapsed) {
    --admin-sidebar-size: 248px;
    box-shadow: 10px 0 28px rgba(0, 0, 0, .16);
  }
  /* The open sidebar overlays the page on small screens instead of pushing it. */
  .admin-shell-body,
  .admin-sidebar:not(.is-collapsed) ~ .admin-shell-body { margin-left: 68px; }
}
```

#### Các trạng thái của thanh bên

| Trạng thái | Biến `--admin-sidebar-size` | Hiển thị |
|---|---|---|
| Mở rộng (mặc định máy tính) | `256px` | Biểu tượng, nhãn, tên nhóm, thông tin người dùng |
| Thu gọn (`.is-collapsed`) | `76px` | Chỉ biểu tượng; nhãn hiện qua `title` khi rê chuột |
| Màn hình hẹp, đang thu gọn | `68px` | Chỉ biểu tượng, đệm nhỏ hơn |
| Màn hình hẹp, đang mở | `248px` | Phủ lên nội dung, có bóng đổ |

##### Chuyển trạng thái

```mermaid
stateDiagram-v2
    [*] --> Mo: máy tính, lần đầu
    [*] --> ThuGon: màn hình hẹp, lần đầu
    Mo --> ThuGon: bấm nút thu gọn
    ThuGon --> Mo: bấm nút mở rộng
    Mo --> Mo: tải lại (đọc từ localStorage)
    ThuGon --> ThuGon: tải lại (đọc từ localStorage)
```

"Lần đầu" nghĩa là khoá `lecgen.admin-sidebar-collapsed` chưa có trong `localStorage`; khi đó mặc định theo chiều
rộng cửa sổ (nhỏ hơn hoặc bằng 760px thì thu gọn). Sau lần bấm đầu tiên, lựa chọn của người dùng được nhớ.

#### Bảng lớp CSS

| Lớp | Phần tử | Vai trò |
|---|---|---|
| `.admin-shell` | `div` ngoài cùng | Định nghĩa biến kích thước, nền và màu chữ |
| `.admin-sidebar` | `aside` | Khung thanh bên, cố định bên trái |
| `.admin-sidebar-top` | `div` | Hàng trên: thương hiệu và nút thu gọn |
| `.admin-sidebar-brand` | `a` | Logo và tên "LecGen Admin" |
| `.admin-sidebar-toggle` | `button` | Nút thu gọn hoặc mở rộng |
| `.admin-sidebar-nav` | `nav` | Vùng cuộn của các nhóm liên kết |
| `.admin-sidebar-group` | `div` | Một nhóm, cách nhóm kế bằng 18px |
| `.admin-sidebar-group-label` | `div` | Tên nhóm viết hoa nhỏ |
| `.admin-sidebar-link` | `a`, `button` | Một mục điều hướng hoặc nút hành động |
| `.admin-sidebar-bottom` | `div` | Vùng dưới: người dùng và đăng xuất |
| `.admin-sidebar-user` | `div` | Ảnh đại diện và tên |
| `.admin-topbar` | `header` | Thanh trên dính, nền mờ |
| `.admin-main` | `main` | Vùng chứa trang con |

#### Chi tiết kỹ thuật đáng chú ý

**1. Nền mờ của thanh trên.**
`color-mix(in srgb, var(--app-canvas) 88%, transparent)` trộn màu nền theme với trong suốt để lấy nền bán trong suốt
mà vẫn theo theme. Kết hợp `backdrop-filter: blur(8px)`, nội dung cuộn phía dưới mờ đi thay vì chồng chữ lên tiêu đề.
Cách này tránh phải viết hai giá trị `rgba(...)` riêng cho hai theme.

**2. Vì sao dùng `z-index` 110 cho thanh bên và 90 cho thanh trên.**
Thanh bên cần nằm trên thanh trên khi mở phủ lên nội dung ở màn hình hẹp. Con số 110 lấy theo `AppSidebar` hiện có, để
hai thanh bên của hai giao diện hành xử giống nhau so với các lớp phủ khác (hộp thoại, toast).

**3. Mục đang chọn.**
`NavLink` thêm class `active` khi đường dẫn khớp, và CSS dựa vào `.admin-sidebar-link.active`.
Phiên bản theme sáng được ghi đè bằng `html[data-theme='light'] .admin-sidebar-link.active` vì màu tím nhạt
của theme tối khó đọc trên nền sáng.

**4. Nút đăng xuất dùng chung kiểu với liên kết.**
Nó là `button` nên cần xoá viền và nền mặc định (`border: 0`, `background: transparent`) và kế thừa phông chữ
(`font: inherit`). Màu đỏ khi rê chuột là điểm khác duy nhất (`.danger:hover`).

**5. Thu gọn bằng CSS thuần.**
Khi có `.is-collapsed`, các quy tắc ẩn nhãn (`display: none`) và căn giữa biểu tượng được áp dụng. Không cần render
khác đi ở React, nên chuyển trạng thái không làm mất trạng thái của các phần tử con.

#### Trang con và khoảng đệm

`.admin-main` cố ý **không có** `padding`. Mỗi trang con sẽ mang khoảng đệm riêng trong `Admin.css`
(commit 6 trở đi), vì các trang thống kê cần bề rộng tối đa 1240px còn bảng thành viên cần rộng hơn.
Nếu khung đặt sẵn đệm, hai kiểu bố cục sẽ phải triệt tiêu nhau.

#### Kiểm tra thủ công (sau khi commit 12 gắn route)

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | Mở `/admin/revenue` ở màn hình rộng | Thanh bên 256px, thanh trên có tiêu đề "Doanh thu & Giao dịch" |
| 2 | Bấm nút thu gọn | Thanh bên còn 76px, phần thân co giãn mượt |
| 3 | Tải lại trang | Vẫn ở trạng thái thu gọn |
| 4 | Đổi theme sáng/tối bằng nút trên thanh trên | Màu thanh bên, thanh trên và mục đang chọn đổi theo |
| 5 | Thu cửa sổ xuống dưới 760px | Thanh bên về 68px; mở ra thì phủ lên nội dung |
| 6 | Rê chuột lên biểu tượng khi đang thu gọn | Hiện tooltip với tên mục |
| 7 | Dùng phím Tab đi qua menu | Có thể focus từng liên kết và nút |

#### Việc chưa làm ở commit này

- Chưa có kiểu cho trạng thái `:focus-visible` riêng; trình duyệt dùng viền focus mặc định.
- Chưa có hiệu ứng chuyển trang giữa các mục; các trang con có thể tự thêm `page-enter` như `AdminPage` cũ.

#### Ghi chú cho người review

- Tên lớp đều có tiền tố `admin-sidebar-`, `admin-topbar-`, `admin-shell` để không đụng với `app-sidebar-*` của USER.
- Toàn bộ CSS nằm cùng thư mục với component (`components/layout/`), theo cách `AppSidebar.css` đang làm.
- Không dùng thư viện CSS ngoài; chỉ dùng thuộc tính hiện đại mà các trình duyệt đang hỗ trợ (`color-mix`, `backdrop-filter`),
  trùng với những gì `AppSidebar.css` và `AdminPage.css` đã dùng.

---

### Commit 6 — `refactor(front-end): extract shared admin utilities`

#### Mục đích

Khi `AdminPage` được tách thành bốn trang, các hằng số và hàm nhỏ mà nhiều tab cùng dùng (định dạng tiền,
nhãn trạng thái, nhãn gói, phân trang, đọc role của một thành viên...) không thể nằm lại trong file cũ.
Commit này **chép** chúng ra hai file dùng chung để các trang mới import. `AdminPage.jsx` cũ giữ nguyên,
nên ứng dụng chạy như trước và có thể so sánh từng hàm giữa bản cũ và bản mới.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/pages/admin/adminShared.js` | Thêm | 14 export: hằng số và hàm thuần |
| `front-end/src/pages/admin/GrowthBadge.jsx` | Thêm | Huy hiệu tăng trưởng (thay `renderGrowthBadge`) |
| `front-end/tests/adminShared.test.js` | Thêm | 6 test cho các hàm thuần |
| `front-end/package.json` | Sửa | Thêm test mới vào script |

#### Cái gì chuyển đi đâu

```mermaid
flowchart LR
    subgraph OLD["AdminPage.jsx (cũ, nguyên trạng)"]
        o1["toLocalDateInput"]
        o2["USER_STATUS_META, getUserStatusMeta"]
        o3["PACKAGE_META, getPackageMeta, packageTone"]
        o4["roleNamesOf, isAdminMember, planRoleOf"]
        o5["emptyUserForm, initialUserFilters, paginationOf"]
        o6["formatLastLogin"]
        o7["formatCurrency (trong component)"]
        o8["renderGrowthBadge (trong component)"]
    end
    subgraph NEW["pages/admin/"]
        n1["adminShared.js"]
        n2["GrowthBadge.jsx"]
    end
    o1 --> n1
    o2 --> n1
    o3 --> n1
    o4 --> n1
    o5 --> n1
    o6 --> n1
    o7 -->|"đưa ra ngoài component"| n1
    o8 -->|"thành component"| n2
```

#### Bảng các export của `adminShared.js`

| Export | Loại | Dùng ở trang | Mô tả |
|---|---|---|---|
| `toLocalDateInput(date)` | hàm | Revenue, Activity | Đổi `Date` thành `YYYY-MM-DD` theo giờ **địa phương** cho `<input type="date">` |
| `USER_STATUS_META` | hằng | Users | Nhãn và lớp CSS của 4 trạng thái người dùng |
| `getUserStatusMeta(status)` | hàm | Users | Nhận số, chuỗi số hoặc tên (`ACTIVE`...) |
| `PACKAGE_META` | hằng | Users | Nhãn của gói FREE, PRO, ULTRA |
| `getPackageMeta(code)` | hàm | Users | Tra theo mã gói, không phân biệt hoa thường |
| `packageTone(value)` | hàm | Revenue | Suy ra màu gói từ mã hoặc tên tiếng Việt |
| `roleNamesOf(member)` | hàm | Users | Danh sách tên role của một thành viên |
| `isAdminMember(member)` | hàm | Users | Thành viên đó có role ADMIN không |
| `planRoleOf(member)` | hàm | Users | Role gói (`USER_FREE/PRO/ULTRA`), mặc định `USER_FREE` |
| `emptyUserForm` | hằng | Users | Giá trị khởi tạo của form thêm người dùng |
| `initialUserFilters` | hằng | Users | Bộ lọc mặc định: trang 0, 10 dòng |
| `paginationOf(data, fallback)` | hàm | Users | Chuẩn hoá thông tin phân trang từ API |
| `formatLastLogin(...)` | hàm | Users | Định dạng lần đăng nhập gần nhất theo `locale` |
| `formatCurrency(amount, currency)` | hàm | Revenue, Packages | Tiền VNĐ hoặc USD |

#### Hai điểm khác bản gốc

1. **`formatCurrency` nằm ngoài component.** Ở bản cũ hàm này là hàm lồng trong `AdminPage`, nên bị tạo lại mỗi lần
   render. Nó không dùng state hay props nào, nên đưa ra module là an toàn và cho phép test độc lập.
2. **`renderGrowthBadge` thành component `GrowthBadge`.** Hàm trả về JSX gọi trong `{...}` là một mẫu dễ gây nhầm
   với component. Chuyển thành component có tên giúp React DevTools hiển thị rõ và cho phép dùng `<GrowthBadge growth={...} />`.
   Tham số mặc định `growth = 0` thay cho cách gọi cũ `renderGrowthBadge(x ?? 0)`.

#### Mã nguồn `adminShared.js`

`front-end/src/pages/admin/adminShared.js`

```js
// Constants and small helpers shared by the admin pages.

export const toLocalDateInput = (date) => {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

export const USER_STATUS_META = {
  0: { label: 'Mới tạo', className: 'created' },
  1: { label: 'Đã xác thực', className: 'verified' },
  2: { label: 'Hoạt động', className: 'active' },
  3: { label: 'Dừng sử dụng', className: 'deactivated' }
};

export const getUserStatusMeta = (status) => {
  if (typeof status === 'number' || /^\d+$/.test(String(status ?? ''))) {
    return USER_STATUS_META[Number(status)] || { label: `Không xác định (${status})`, className: 'unknown' };
  }

  const normalized = String(status ?? '').toUpperCase();
  const byName = {
    CREATED: USER_STATUS_META[0],
    VERIFIED: USER_STATUS_META[1],
    ACTIVE: USER_STATUS_META[2],
    DEACTIVATED: USER_STATUS_META[3]
  };
  return byName[normalized] || { label: 'Không xác định', className: 'unknown' };
};

export const PACKAGE_META = {
  FREE: { label: 'Gói Miễn Phí', className: 'free' },
  PRO: { label: 'Gói Chuyên Nghiệp', className: 'pro' },
  ULTRA: { label: 'Gói Vô Cực', className: 'ultra' }
};

export const getPackageMeta = (packageCode) => {
  const normalized = String(packageCode ?? '').toUpperCase();
  return PACKAGE_META[normalized] || { label: 'Chưa xác định', className: 'unknown' };
};

// The package a row is about, from its code or its Vietnamese name ("Gói Vô Cực - Hàng năm").
export const packageTone = (value) => {
  const text = String(value || '').toLowerCase();
  if (/ultra|vô cực/.test(text)) return 'ultra';
  if (/pro|chuyên nghiệp/.test(text)) return 'pro';
  return 'free';
};

export const roleNamesOf = (member) => (member?.roles || []).map((role) => role?.name || role?.code).filter(Boolean);
export const isAdminMember = (member) => roleNamesOf(member).some((name) => name === 'ADMIN' || name === 'ROLE_ADMIN');
export const planRoleOf = (member) => roleNamesOf(member).find((name) => /^USER_(FREE|PRO|ULTRA)$/.test(name)) || 'USER_FREE';

export const emptyUserForm = {
  fullName: '', email: '', password: '', phoneNumber: '', dateOfBirth: '', avatarUrl: '',
  status: 2, emailVerified: true, planRole: 'USER_FREE', isAdmin: false
};

export const initialUserFilters = {
  page: 0,
  size: 10,
  search: '',
  status: '',
  role: ''
};

export const paginationOf = (data, fallback) => ({
  page: data?.page ?? fallback.page,
  size: data?.size ?? fallback.size,
  totalElements: data?.totalElements ?? 0,
  totalPages: data?.totalPages ?? 0
});

export const formatLastLogin = (lastLoginAt, locale, tr) => {
  if (!lastLoginAt) return tr('Chưa đăng nhập');
  const date = new Date(lastLoginAt);
  if (Number.isNaN(date.getTime())) return tr('Không hợp lệ');
  return new Intl.DateTimeFormat(locale, {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit'
  }).format(date);
};

export const formatCurrency = (amount, currency = 'VND') => {
  if (amount === undefined || amount === null) return '0';
  if (currency === 'VND') {
    return new Intl.NumberFormat('vi-VN', { style: 'currency', currency: 'VND' }).format(amount);
  }
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(amount);
};
```

#### Mã nguồn `GrowthBadge.jsx`

`front-end/src/pages/admin/GrowthBadge.jsx`

```jsx
import { ArrowDownRight, ArrowUpRight } from 'lucide-react';

// Percentage change against the previous period, green when it rose and red when it fell.
export default function GrowthBadge({ growth = 0 }) {
  const isPositive = growth >= 0;
  return (
    <span className={`growth-badge ${isPositive ? 'positive' : 'negative'}`}>
      {isPositive ? <ArrowUpRight size={14} /> : <ArrowDownRight size={14} />}
      {Math.abs(growth)}%
    </span>
  );
}
```

#### Phần cố ý **không** chép

| Mục của `AdminPage` cũ | Lý do không chép |
|---|---|
| `ADMIN_TABS` | Menu giờ nằm trong `NAV_GROUPS` của `AdminLayout` |
| `SlideTrendTooltip` | Chỉ trang Hoạt động dùng, nên sống cùng trang đó ở commit 9 |
| `getMockUsers()` | Bỏ hẳn: không trả dữ liệu giả khi API lỗi (xem commit 10) |
| Nhánh `configs`, `getAIConfigs` | Bỏ hẳn: `adminService` không có hàm này và không tab nào dùng |
| Kiểm tra `isAdmin` trong `useEffect` | Thay bằng `AdminRoute` ở commit 3 |

#### Phân biệt hai hàm `isAdmin...`

Dễ nhầm giữa hai khái niệm có tên giống nhau, nhưng trả lời hai câu hỏi khác nhau:

| Hàm | Câu hỏi | Nguồn dữ liệu | Nằm ở |
|---|---|---|---|
| `isAdmin(token)` | **Tôi** (người đang đăng nhập) có phải admin không? | JWT trong store | `utils/roles.js` |
| `isAdminMember(member)` | Thành viên **này trong danh sách** có phải admin không? | Dữ liệu trả về của API danh sách | `adminShared.js` |

`isAdminMember` được giữ lại vì nó mô tả một hàng trong bảng thành viên, không phải phiên đăng nhập hiện tại.
Quy tắc "role người đăng nhập phải giải mã từ JWT" chỉ áp dụng cho `isAdmin(token)`.

#### Các hàm có logic đáng chú ý

##### `getUserStatusMeta`

API có thể trả trạng thái dưới ba dạng, hàm chuẩn hoá cả ba:

| Đầu vào | Kết quả `className` |
|---|---|
| `2` | `active` |
| `'3'` | `deactivated` |
| `'verified'` | `verified` |
| `99` | `unknown` |
| `undefined` | `unknown` |

Bảng trạng thái người dùng:

| Giá trị | Tên | Nhãn hiển thị |
|---|---|---|
| 0 | CREATED | Mới tạo |
| 1 | VERIFIED | Đã xác thực |
| 2 | ACTIVE | Hoạt động |
| 3 | DEACTIVATED | Dừng sử dụng |

##### `packageTone`

Báo cáo doanh thu trả tên gói tiếng Việt (ví dụ "Gói Vô Cực - Hàng năm") chứ không phải mã. Hàm dò từ khoá để chọn màu:

```text
  chứa "ultra" hoặc "vô cực"            → ultra
  chứa "pro" hoặc "chuyên nghiệp"       → pro
  còn lại                               → free
```

##### `paginationOf`

Một số API trả đầy đủ `page/size/totalElements/totalPages`, số khác thiếu trường. Hàm điền giá trị mặc định
từ bộ lọc đang áp dụng để bảng phân trang không hiện `undefined`.

#### Mã kiểm thử

`front-end/tests/adminShared.test.js`

```js
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  formatCurrency, getPackageMeta, getUserStatusMeta, isAdminMember, packageTone, paginationOf,
  planRoleOf, roleNamesOf, toLocalDateInput,
} from '../src/pages/admin/adminShared.js';

test('toLocalDateInput pads month and day', () => {
  assert.equal(toLocalDateInput(new Date(2026, 0, 5)), '2026-01-05');
  assert.equal(toLocalDateInput(new Date(2026, 10, 18)), '2026-11-18');
});

test('user status accepts numbers, numeric strings and names', () => {
  assert.equal(getUserStatusMeta(2).className, 'active');
  assert.equal(getUserStatusMeta('3').className, 'deactivated');
  assert.equal(getUserStatusMeta('verified').className, 'verified');
  assert.equal(getUserStatusMeta(99).className, 'unknown');
  assert.equal(getUserStatusMeta(undefined).className, 'unknown');
});

test('package meta and tone resolve codes and Vietnamese names', () => {
  assert.equal(getPackageMeta('pro').className, 'pro');
  assert.equal(getPackageMeta('nope').className, 'unknown');
  assert.equal(packageTone('ULTRA'), 'ultra');
  assert.equal(packageTone('Gói Vô Cực - Hàng năm'), 'ultra');
  assert.equal(packageTone('Gói Chuyên Nghiệp'), 'pro');
  assert.equal(packageTone(''), 'free');
});

test('member roles come from name or code', () => {
  const member = { roles: [{ name: 'ADMIN' }, { code: 'USER_PRO' }, {}] };
  assert.deepEqual(roleNamesOf(member), ['ADMIN', 'USER_PRO']);
  assert.equal(isAdminMember(member), true);
  assert.equal(planRoleOf(member), 'USER_PRO');
  assert.equal(isAdminMember({ roles: [{ name: 'USER_FREE' }] }), false);
  assert.equal(planRoleOf({ roles: [{ name: 'ADMIN' }] }), 'USER_FREE');
  assert.deepEqual(roleNamesOf(null), []);
});

test('paginationOf falls back to the requested page when the API omits fields', () => {
  assert.deepEqual(paginationOf({ totalElements: 25, totalPages: 3 }, { page: 1, size: 10 }), {
    page: 1, size: 10, totalElements: 25, totalPages: 3,
  });
  assert.deepEqual(paginationOf(null, { page: 0, size: 20 }), { page: 0, size: 20, totalElements: 0, totalPages: 0 });
});

test('formatCurrency shows VND and USD and tolerates missing values', () => {
  assert.match(formatCurrency(199000, 'VND'), /199\.000/);
  assert.match(formatCurrency(9.5, 'USD'), /9\.50/);
  assert.equal(formatCurrency(undefined), '0');
  assert.equal(formatCurrency(null, 'USD'), '0');
});
```

#### Chạy kiểm thử

```bash
cd front-end
node --test tests/jwt.test.js tests/roles.test.js tests/adminShared.test.js
```

Kết quả mong đợi: 18 test đạt (5 + 7 + 6).

#### Vì sao `adminShared.js` không import React hay thư viện giao diện

File chỉ chứa hàm thuần và hằng số. Nhờ đó `node --test` nạp được trực tiếp mà không cần Vite, JSX hay
trình duyệt. Mọi thứ cần JSX (như huy hiệu tăng trưởng) nằm ở file `.jsx` riêng.

#### Ghi chú cho người review

- Có thể kiểm tra "chép đúng" bằng cách so từng hàm với `AdminPage.jsx` dòng 21 đến 101; thân hàm giống hệt, chỉ thêm `export`.
- Commit chỉ thêm file nên không thể làm hỏng trang admin hiện tại.
- `GrowthBadge` dùng lớp CSS `growth-badge` đã có trong `AdminPage.css`; file CSS dùng chung cho các trang mới được tạo ở commit 8.

---

### Commit 7 — `refactor(front-end): extract date range filter`

#### Mục đích

Hai trang thống kê (Doanh thu, Hoạt động) cùng cần một khoảng ngày và các nút chọn nhanh "7 ngày / Tháng này /
Năm nay / Tải lại". Ở `AdminPage` cũ, state ngày, hàm `handleApplyPreset` và JSX `dateFilter` nằm trong component lớn.
Commit này tách thành một hook và một component để hai trang dùng lại mà không chép.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/pages/admin/useDateRange.js` | Thêm | Hook giữ `startDate`, `endDate`, `applyPreset` |
| `front-end/src/pages/admin/DateFilterBar.jsx` | Thêm | Thanh lọc ngày dùng hook trên |

#### Từ code cũ sang code mới

| Phần | Ở `AdminPage` cũ | Ở code mới |
|---|---|---|
| State `startDate`, `endDate` | `useState` trong component | `useDateRange()` |
| Tính ngày bắt đầu theo preset | `handleApplyPreset(days)` | `applyPreset(preset)` |
| Tải lại sau khi chọn preset | Gọi `loadTabData(start, end)` ngay trong hàm | Component gọi `onApply(start, end)` |
| JSX của thanh lọc | Biến `dateFilter` | `<DateFilterBar range onApply />` |

#### Luồng khi bấm một nút preset

```mermaid
sequenceDiagram
    actor U as Admin
    participant B as DateFilterBar
    participant H as useDateRange
    participant P as Trang (Revenue / Activity)
    participant A as adminService

    U->>B: Bấm "Tháng này"
    B->>H: applyPreset('month')
    H->>H: setStartDate, setEndDate
    H-->>B: { start, end }
    B->>P: onApply(start, end)
    P->>A: getRevenueDashboard(start, end)
    A-->>P: dữ liệu
    P->>P: setRevenueData(dữ liệu)
```

#### Vì sao `applyPreset` phải trả về `{ start, end }`

`setStartDate` và `setEndDate` của React không đổi giá trị ngay trong lần chạy hiện tại; chúng chỉ lên lịch cập nhật cho lần
render kế. Nếu trang gọi tải dữ liệu bằng `startDate` đọc từ state, nó vẫn thấy **ngày cũ**.
Vì vậy hàm trả luôn khoảng ngày vừa tính, và trang tải dữ liệu bằng giá trị này. Bản cũ làm đúng như vậy bằng cách truyền
`loadTabData(start, end)` thủ công; hook giữ nguyên ý đó nhưng gói gọn lại.

```text
  Sai:  setStartDate(start); load(startDate)   → load nhận ngày CŨ
  Đúng: const r = applyPreset('month'); load(r.start, r.end)
```

#### Các preset

| Preset | Khoảng ngày | Ví dụ khi hôm nay là 2026-11-18 |
|---|---|---|
| `7` | 7 ngày gần nhất, tính cả hôm nay | 2026-11-12 đến 2026-11-18 |
| `'month'` | Từ mùng 1 tháng này đến hôm nay | 2026-11-01 đến 2026-11-18 |
| `'year'` | Từ 1 tháng 1 năm nay đến hôm nay | 2026-01-01 đến 2026-11-18 |
| Mặc định khi mở trang | Giống `'month'` | 2026-11-01 đến 2026-11-18 |

Công thức 7 ngày: `ngày hôm nay - (7 - 1)`, trừ 1 vì hôm nay đã được tính là ngày đầu tiên của khoảng.

#### Mã nguồn hook

`front-end/src/pages/admin/useDateRange.js`

```js
import { useCallback, useState } from 'react';
import { toLocalDateInput } from './adminShared.js';

// The reporting window shared by the revenue and activity pages.
// Starts at the first day of the current month and ends today.
export function useDateRange() {
  const [startDate, setStartDate] = useState(() => {
    const today = new Date();
    return toLocalDateInput(new Date(today.getFullYear(), today.getMonth(), 1));
  });
  const [endDate, setEndDate] = useState(() => toLocalDateInput(new Date()));

  // preset: a number of days (7), 'month' for this month or 'year' for this year.
  // Returns the new range so the caller can reload with it before state has re-rendered.
  const applyPreset = useCallback((preset) => {
    const today = new Date();
    const end = toLocalDateInput(today);
    let start;
    if (preset === 'year') {
      start = `${today.getFullYear()}-01-01`;
    } else if (preset === 'month') {
      start = toLocalDateInput(new Date(today.getFullYear(), today.getMonth(), 1));
    } else {
      const from = new Date(today);
      from.setDate(from.getDate() - (preset - 1));
      start = toLocalDateInput(from);
    }
    setStartDate(start);
    setEndDate(end);
    return { start, end };
  }, []);

  return { startDate, endDate, setStartDate, setEndDate, applyPreset };
}
```

#### Mã nguồn component

`front-end/src/pages/admin/DateFilterBar.jsx`

```jsx
import { RefreshCw } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';

// range: the object returned by useDateRange().
// onApply(start, end): called when the user picks a preset or presses reload.
export default function DateFilterBar({ range, onApply }) {
  const { tr } = useI18n();
  const { startDate, endDate, setStartDate, setEndDate, applyPreset } = range;
  const pick = (preset) => {
    const { start, end } = applyPreset(preset);
    onApply(start, end);
  };

  return (
    <div className="date-filter-bar">
      <div className="date-inputs">
        <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} className="date-input" aria-label={tr('Từ ngày')} />
        <span>{tr('đến')}</span>
        <input type="date" value={endDate} onChange={(e) => setEndDate(e.target.value)} className="date-input" aria-label={tr('Đến ngày')} />
      </div>
      <div className="filter-presets">
        <button type="button" className="preset-btn" onClick={() => pick(7)}>{tr('7 ngày')}</button>
        <button type="button" className="preset-btn" onClick={() => pick('month')}>{tr('Tháng này')}</button>
        <button type="button" className="preset-btn" onClick={() => pick('year')}>{tr('Năm nay')}</button>
        <button type="button" className="refresh-btn" onClick={() => onApply(startDate, endDate)} title={tr('Tải lại')} aria-label={tr('Tải lại')}>
          <RefreshCw size={14} />
        </button>
      </div>
    </div>
  );
}
```

#### Giao diện

```text
┌─────────────────────────────────────────────────────────────────┐
│ [ 2026-11-01 ]  đến  [ 2026-11-18 ]   [7 ngày] [Tháng này]      │
│                                        [Năm nay] [⟳]            │
└─────────────────────────────────────────────────────────────────┘
        date-inputs                          filter-presets
```

Các lớp CSS `date-filter-bar`, `date-inputs`, `date-input`, `filter-presets`, `preset-btn`, `refresh-btn` đã có
trong `AdminPage.css` cũ và được chuyển sang `Admin.css` ở commit 8.

#### Props và hợp đồng

| Prop | Kiểu | Bắt buộc | Ý nghĩa |
|---|---|---|---|
| `range` | Object từ `useDateRange()` | Có | Truyền cả object để thanh lọc đọc và ghi cùng một state với trang |
| `onApply` | `(start, end) => void` | Có | Gọi khi cần tải lại dữ liệu |

Nhập tay vào ô ngày **không** tự tải lại; người dùng phải bấm nút "Tải lại" (hành vi giống bản cũ). Làm vậy tránh gọi
API liên tục khi họ đang gõ hoặc chọn từng phần của ngày.

#### Vì sao hook trả cả `setStartDate` và `setEndDate`

Hai ô `<input type="date">` là input có kiểm soát (controlled), nên cần setter để cập nhật mỗi lần đổi giá trị.
Nếu giấu setter bên trong hook thì thanh lọc không thể ghi giá trị người dùng nhập.

#### Lý do dùng `useCallback` cho `applyPreset`

Hàm không phụ thuộc state hay props nào (mảng phụ thuộc rỗng), nên danh tính ổn định giữa các lần render.
Trang con có thể đưa nó vào mảng phụ thuộc của `useEffect` mà không gây vòng lặp tải lại.

#### Kiểm thử

Hook và component phụ thuộc React nên không nằm trong bộ `node --test` của dự án (chỉ chứa test hàm thuần).
Phần tính ngày dùng `toLocalDateInput` đã được kiểm thử ở commit 6. Phần còn lại kiểm tra thủ công khi trang
Doanh thu hoạt động (commit 8):

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | Mở trang lần đầu | Ô ngày là mùng 1 tháng này đến hôm nay |
| 2 | Bấm "7 ngày" | Hai ô ngày đổi và dữ liệu tải lại với khoảng mới |
| 3 | Bấm "Năm nay" | Ô bắt đầu là 01/01 của năm hiện tại |
| 4 | Sửa tay ô bắt đầu rồi bấm "Tải lại" | Dữ liệu tải lại với khoảng đã sửa |
| 5 | Sửa tay ô bắt đầu, chưa bấm gì | Không có request mới |

#### Múi giờ

`toLocalDateInput` dùng `getFullYear/getMonth/getDate` (giờ địa phương), **không** dùng `toISOString()`.
`toISOString()` trả giờ UTC, nên với người dùng ở UTC+7 vào buổi sáng sớm, ngày hôm nay có thể bị lùi một ngày.

```text
  Hôm nay 2026-11-18 06:00 ở Việt Nam (UTC+7) = 2026-11-17 23:00 UTC
  toISOString().slice(0, 10)  → "2026-11-17"   (sai ngày)
  toLocalDateInput(date)      → "2026-11-18"   (đúng)
```

#### Ghi chú cho người review

- Hai file mới chưa được trang nào import, nên không ảnh hưởng đến ứng dụng.
- Ba lần gọi `tr('...')` cho nút preset dùng các chuỗi đã có trong từ điển (lấy nguyên từ `AdminPage` cũ).
- Thay đổi hành vi duy nhất so với bản cũ: không có (nút "Tải lại" gọi lại với đúng hai ngày đang hiển thị).

---

### Commit 8 — `refactor(front-end): add AdminRevenuePage`

#### Mục đích

Tách tab "Doanh thu & Giao dịch" của `AdminPage` thành một trang riêng `AdminRevenuePage`, kèm khung dùng chung
`AdminPageFrame` và CSS dùng chung `Admin.css`. Nội dung giao diện giữ nguyên; điều thay đổi là trang tự quản lý
dữ liệu của mình, không còn rẽ nhánh theo `activeTab`.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/pages/admin/AdminRevenuePage.jsx` | Thêm | Trang doanh thu |
| `front-end/src/pages/admin/AdminPageFrame.jsx` | Thêm | Khung chung: khoảng đệm, biến theme, lớp phủ đang tải |
| `front-end/src/pages/admin/Admin.css` | Thêm | CSS các trang admin, chép từ `AdminPage.css` |
| `front-end/src/pages/admin/DateFilterBar.jsx` | Sửa | Điều chỉnh để tải lại theo state (xem bên dưới) |

#### Điều chỉnh so với commit 7

Khi viết trang đầu tiên dùng `DateFilterBar`, mình đối chiếu lại với `AdminPage` cũ và thấy một điểm lệch:
ở bản cũ, `loadTabData` phụ thuộc `startDate` và `endDate`, nên **đổi ngày (gõ tay hoặc chọn preset) là tự tải lại**.
Mô tả ở commit 7 ("nhập tay không tự tải lại") và API `onApply(start, end)` làm mất hành vi này.

Cách sửa ở commit 8, để giữ đúng hành vi cũ:

| Thành phần | Commit 7 | Commit 8 |
|---|---|---|
| Trang tải dữ liệu khi nào | Khi gọi `onApply` | Khi `startDate` hoặc `endDate` đổi (qua `useEffect`) |
| Nút preset | `applyPreset` rồi `onApply(start, end)` | Chỉ `applyPreset`; effect lo việc tải |
| Nút tải lại | `onApply(startDate, endDate)` | `onRefresh()` ép tải lại cùng khoảng ngày |
| Prop của `DateFilterBar` | `range`, `onApply` | `range`, `onRefresh` |

Nhờ vậy một lần chọn preset chỉ gây **một** request, và gõ ngày vẫn tải lại như trước. Phần mô tả ở commit 7 về
luồng `onApply` nên đọc kèm mục này.

#### Cấu trúc trang

```mermaid
flowchart TD
    P["AdminRevenuePage"] --> F["AdminPageFrame<br/>loading overlay + tab-pane"]
    F --> H["pane-header-with-filter<br/>tiêu đề + DateFilterBar"]
    F --> B["dashboard-body (khi có dữ liệu)"]
    B --> W["Cảnh báo giao dịch cũ chưa phân loại"]
    B --> K["kpi-grid: 3 thẻ KPI"]
    B --> G["dashboard-grid-2"]
    K --> K1["Doanh thu VNĐ (PayOS)"]
    K --> K2["Doanh thu USD (Stripe)"]
    K --> K3["Gói cước đang hoạt động"]
    G --> G1["Phân bổ gói dịch vụ"]
    G --> G2["Trạng thái giao dịch"]
```

#### Luồng dữ liệu

```mermaid
sequenceDiagram
    participant P as AdminRevenuePage
    participant R as useDateRange
    participant S as adminService
    participant B as statistic-service
    P->>R: lấy startDate, endDate
    P->>P: useEffect (setTimeout 0)
    P->>S: getRevenueDashboard(start, end)
    S->>B: GET dashboard doanh thu
    B-->>S: { summary, package_distribution, transaction_status_distribution, ... }
    S-->>P: dữ liệu
    alt có summary
        P->>P: setRevenueData
    else lỗi hoặc thiếu summary
        P->>P: setRevenueData(null) + toast lỗi
    end
```

#### Hai điểm đáng chú ý trong mã

**1. `setTimeout(..., 0)` trong `useEffect`.** Bản cũ cũng làm vậy. Quy tắc `react-hooks/set-state-in-effect` của dự án
không cho gọi hàm đổi state đồng bộ ngay trong thân effect; trì hoãn một nhịp vừa qua lint vừa gom các lần đổi ngày liên tiếp
(khi gõ tay) thành một lần gọi, vì hàm dọn dẹp `clearTimeout` huỷ lần chờ trước đó.

**2. Dữ liệu không hợp lệ được coi là lỗi.** Nếu API trả về nhưng thiếu `summary`, trang ném lỗi và hiện toast thay vì
vẽ một dashboard rỗng gây hiểu nhầm là "doanh thu bằng 0".

#### Mã nguồn khung dùng chung

`front-end/src/pages/admin/AdminPageFrame.jsx`

```jsx
import { Loader2 } from 'lucide-react';
import { useI18n } from '../../i18n/I18nContext';

// Common wrapper of every admin page: spacing, theme variables and the loading overlay.
export default function AdminPageFrame({ loading = false, children }) {
  const { tr } = useI18n();
  return (
    <div className="admin-page page-enter">
      <div className="admin-inner">
        <div className="admin-layout">
          <div className="admin-content">
            {loading && (
              <div className="admin-loading-overlay">
                <Loader2 className="spin" size={24} />
                <span>{tr('Đang tải dữ liệu báo cáo...')}</span>
              </div>
            )}
            <div className="tab-pane">{children}</div>
          </div>
        </div>
      </div>
    </div>
  );
}
```

#### Mã nguồn phần đầu của trang (state, tải dữ liệu, tiêu đề)

`front-end/src/pages/admin/AdminRevenuePage.jsx`

```jsx
import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CreditCard, DollarSign, Sparkles } from 'lucide-react';
import { useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { useI18n } from '../../i18n/I18nContext';
import { formatCurrency, packageTone } from './adminShared.js';
import { useDateRange } from './useDateRange.js';
import AdminPageFrame from './AdminPageFrame.jsx';
import DateFilterBar from './DateFilterBar.jsx';
import GrowthBadge from './GrowthBadge.jsx';
import './Admin.css';

export default function AdminRevenuePage() {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  const range = useDateRange();
  const [loading, setLoading] = useState(false);
  const [revenueData, setRevenueData] = useState(null);

  const load = useCallback(async (start, end) => {
    setLoading(true);
    try {
      const data = await adminService.getRevenueDashboard(start, end);
      if (!data?.summary) throw new Error('Dữ liệu dashboard doanh thu không hợp lệ');
      setRevenueData(data);
    } catch (error) {
      console.error('[AdminRevenuePage] Gọi API Revenue Dashboard thất bại:', error);
      setRevenueData(null);
      addToast(tr('Không thể tải dữ liệu doanh thu. Vui lòng kiểm tra các service.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast, tr]);

  // Reload whenever the reporting window changes (typed dates, presets, first visit).
  useEffect(() => {
    const timer = window.setTimeout(() => void load(range.startDate, range.endDate), 0);
    return () => window.clearTimeout(timer);
  }, [load, range.startDate, range.endDate]);

  return (
    <AdminPageFrame loading={loading}>
      {/* Header & Date Filter */}
      <div className="pane-header-with-filter">
        <div>
          <h3>{tr('Báo cáo Doanh Thu & Giao Dịch')}</h3>
          <p>{tr('Theo dõi doanh thu VNĐ/USD, số gói cước đang hoạt động và trạng thái giao dịch.')}</p>
        </div>
        <DateFilterBar range={range} onRefresh={() => load(range.startDate, range.endDate)} />
      </div>

      {revenueData && (
```

Phần còn lại của file (thẻ KPI, hai bảng phân bổ) là JSX chép từ `AdminPage` cũ, với hai thay thế cơ học:

| Trong `AdminPage` cũ | Trong trang mới |
|---|---|
| `{dateFilter}` | `<DateFilterBar range={range} onRefresh={...} />` |
| `{renderGrowthBadge(x ?? 0)}` | `<GrowthBadge growth={x ?? 0} />` |

#### Về `Admin.css`

File được chép từ `AdminPage.css` (235 dòng) và bỏ ba nhóm không còn dùng, còn 213 dòng:

| Đã bỏ | Lý do |
|---|---|
| Tiêu đề trang `admin-header`, `admin-heading-icon`, `admin-title`, `admin-desc` | Thanh trên của `AdminLayout` đã hiển thị tiêu đề mục |
| Thanh tab `admin-tabs`, `admin-tab` | Menu giờ nằm ở thanh bên |
| `min-height: 100vh` và đệm trên 42px của `.admin-page` | Thanh trên đã chiếm chỗ; đệm trên giảm còn 28px |

Mọi lớp còn lại (`kpi-card`, `panel-card`, `admin-table`, `role-switch`, `admin-modal-*`...) giữ nguyên tên
để JSX chép sang không cần đổi class. Biến màu `--adm-*` vẫn được khai báo trên `.admin-page`, và `AdminPageFrame`
chính là phần tử mang class này.

#### Vì sao có `AdminPageFrame`

Bản cũ lồng bốn cấp thẻ (`admin-page > admin-inner > admin-layout > admin-content`) và đặt lớp phủ "Đang tải" ngay trong
`admin-content`. Bốn trang mới đều cần đúng cấu trúc này; chép lại bốn lần sẽ dễ lệch. Khung nhận hai thứ:

| Prop | Ý nghĩa |
|---|---|
| `loading` | `true` thì hiện lớp phủ mờ với biểu tượng quay |
| `children` | Nội dung trang, đặt trong `div.tab-pane` |

#### Đối chiếu hành vi với bản cũ

| Hành vi | Bản cũ | Trang mới |
|---|---|---|
| Khoảng ngày mặc định | Mùng 1 tháng này đến hôm nay | Giống |
| Đổi ngày thì tải lại | Có | Có |
| Dữ liệu lỗi | Toast, `revenueData = null` | Giống |
| Cảnh báo giao dịch chưa phân loại | Có | Có |
| Kiểm tra quyền admin trong trang | Có, rồi `navigate('/dashboard')` | Không; `AdminRoute` lo (commit 12 gắn vào router) |
| Tiêu đề lớn "Quản trị hệ thống" | Có | Không; thanh trên hiển thị tên mục |

#### Kiểm tra

```bash
cd front-end
npx eslint src/pages/admin
```

Trang chưa được router dùng nên chưa mở được trong trình duyệt ở commit này; việc kiểm tra bằng mắt thực hiện sau
commit 12. Các điểm cần xem lúc đó:

| # | Mục | Kết quả mong đợi |
|---|---|---|
| 1 | Mở `/admin/revenue` | Ba thẻ KPI và hai bảng phân bổ hiển thị |
| 2 | Bấm "7 ngày" | Một request duy nhất tới API doanh thu |
| 3 | Tắt `statistic-service` rồi tải lại | Toast "Không thể tải dữ liệu doanh thu", không còn số liệu cũ |
| 4 | Chuyển theme sáng/tối | Thẻ KPI đổi màu theo theme |

#### Ghi chú cho người review

- Trang này chưa được import ở đâu nên `vite build` không đóng gói nó; ESLint là bước kiểm tra cú pháp ở commit này.
- `Admin.css` được import trực tiếp trong từng trang, nên trang nào được tải cũng kéo theo CSS (Vite loại bỏ trùng lặp).
- File `AdminPage.css` cũ vẫn còn đến commit 12; hai file CSS không xung đột vì chỉ một trong hai được import tại một thời điểm.

---

### Commit 9 — `refactor(front-end): add AdminActivityPage`

#### Mục đích

Tách tab "Hoạt động & AI Usage" thành trang `AdminActivityPage`. Trang này hiển thị cảnh báo hệ thống, ba thẻ KPI về người
dùng và slide AI, biểu đồ xu hướng tạo slide 10 ngày gần nhất và bảng người dùng hoạt động nhiều nhất.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/pages/admin/AdminActivityPage.jsx` | Thêm | Trang hoạt động (239 dòng) |

Trang dùng lại `AdminPageFrame`, `DateFilterBar`, `useDateRange`, `GrowthBadge` và `Admin.css` từ các commit trước,
nên commit này chỉ thêm đúng một file.

#### Bố cục trang

```text
┌─────────────────────────────────────────────────────────────────┐
│ Báo cáo Hoạt Động Người Dùng & AI Usage      [ngày] [preset] [⟳] │
├─────────────────────────────────────────────────────────────────┤
│ ⚠ N người dùng không tạo slide   ⏱ N gói sắp hết hạn  ⚠ N chưa  │  ← warnings-container
│                                                    xác thực email│
├───────────────┬───────────────┬─────────────────────────────────┤
│ Người dùng mới│ Slide AI đã tạo│ Trung bình slide / người dùng   │  ← kpi-grid
├───────────────┴───────────────┴─────────────────────────────────┤
│ Xu hướng tạo slide theo ngày            [10 ngày gần nhất]      │
│   ╱╲    ╱╲___╱╲                                                 │  ← AreaChart
├─────────────────────────────────────────────────────────────────┤
│ Top người dùng hoạt động năng nổ nhất                            │
│ Email | Gói cước | Số slide | Tăng trưởng                        │  ← admin-table
└─────────────────────────────────────────────────────────────────┘
```

#### Nguồn dữ liệu

Trang gọi `adminService.getUsersDashboard(start, end)`. Các trường đáng chú ý của phản hồi:

| Trường | Dùng cho |
|---|---|
| `summary.total_users` | Thẻ "Tổng người dùng mới" (`current_value`, `previous_value`, `growth`) |
| `summary.slides_generated` | Thẻ "Tổng Slide AI đã tạo" |
| `summary.average_slides_per_user` | Thẻ "Trung bình Slide / Người dùng" |
| `user_warnings.inactive_users_30d` | Cảnh báo người dùng không tạo slide |
| `user_warnings.package_expiring_3d` | Cảnh báo gói sắp hết hạn trong 3 ngày |
| `user_warnings.unverified_emails` | Cảnh báo tài khoản chưa xác thực email |
| `daily_slides_chart[]` | Biểu đồ xu hướng (`date`, `total_slides`) |
| `top_active_users[]` | Bảng xếp hạng (`email`, `package_tier`, `slides_count`, `growth`) |

#### Xử lý dữ liệu biểu đồ

```js
const dailySlides = usersDashboardData?.daily_slides_chart || [];
const trendSlides = dailySlides.slice(-10).map((item) => ({
  date: item.date,
  displayDate: item.date ? item.date.split('-').reverse().slice(0, 2).join('/') : '',
  slides: Number(item.total_slides) || 0,
}));
const hasTrendData = trendSlides.some((item) => item.slides > 0);
```

| Bước | Ví dụ với `date = "2026-11-18"` |
|---|---|
| `split('-')` | `['2026', '11', '18']` |
| `reverse()` | `['18', '11', '2026']` |
| `slice(0, 2)` | `['18', '11']` |
| `join('/')` | `"18/11"` (nhãn trục X) |

Lấy `slice(-10)` để chỉ vẽ 10 ngày cuối dù khoảng lọc dài hơn, khớp với nhãn "10 ngày gần nhất" trên giao diện.
`hasTrendData` quyết định có phủ dòng "Chưa có slide được tạo trong 10 ngày gần nhất" lên biểu đồ rỗng hay không.

#### Màu biểu đồ và theme

Thư viện Recharts vẽ bằng SVG và nhận màu dưới dạng thuộc tính, không đọc được biến CSS. Vì vậy trang lấy `theme` từ
`useTheme()` rồi chọn bảng màu cho lưới và nhãn trục:

| Thành phần | Theme tối | Theme sáng |
|---|---|---|
| Đường lưới | `rgba(255,255,255,0.06)` | `rgba(47,58,78,0.1)` |
| Nhãn trục X | `rgba(255,255,255,0.55)` | `#69758c` |
| Nhãn trục Y | `rgba(255,255,255,0.45)` | `#8a94a8` |

Màu đường và vùng tô (hồng `#f72585`, tím `#6c63ff`) giống nhau ở hai theme.

#### Mã nguồn phần đầu của trang

`front-end/src/pages/admin/AdminActivityPage.jsx`

```jsx
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="trend-tooltip">
      <span>{point.displayDate}</span>
      <strong>{point.slides} slide</strong>
    </div>
  );
};

export default function AdminActivityPage() {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  const { theme } = useTheme();
  const range = useDateRange();
  const [loading, setLoading] = useState(false);
  const [usersDashboardData, setUsersDashboardData] = useState(null);

  // Axis and grid ink for the chart, which cannot read CSS variables.
  const chartInk = theme === 'light'
    ? { grid: 'rgba(47,58,78,0.1)', x: '#69758c', y: '#8a94a8' }
    : { grid: 'rgba(255,255,255,0.06)', x: 'rgba(255,255,255,0.55)', y: 'rgba(255,255,255,0.45)' };

  const dailySlides = usersDashboardData?.daily_slides_chart || [];
  const trendSlides = dailySlides.slice(-10).map((item) => ({
    date: item.date,
    displayDate: item.date ? item.date.split('-').reverse().slice(0, 2).join('/') : '',
    slides: Number(item.total_slides) || 0,
  }));
  const hasTrendData = trendSlides.some((item) => item.slides > 0);

  const load = useCallback(async (start, end) => {
    setLoading(true);
    try {
      const data = await adminService.getUsersDashboard(start, end);
      if (!data?.summary) throw new Error('Dữ liệu dashboard hoạt động không hợp lệ');
      setUsersDashboardData(data);
    } catch (error) {
      console.error('[AdminActivityPage] Gọi API Users Dashboard thất bại:', error);
      setUsersDashboardData(null);
      addToast(tr('Không thể tải dữ liệu project. Vui lòng kiểm tra document-service.'), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast, tr]);

  // Reload whenever the reporting window changes (typed dates, presets, first visit).
  useEffect(() => {
    const timer = window.setTimeout(() => void load(range.startDate, range.endDate), 0);
    return () => window.clearTimeout(timer);
  }, [load, range.startDate, range.endDate]);

  return (
    <AdminPageFrame loading={loading}>
      {/* Header & Date Filter */}
      <div className="pane-header-with-filter">
        <div>
          <h3>{tr('Báo cáo Hoạt Động Người Dùng & AI Usage')}</h3>
          <p>{tr('Thống kê số lượng Slide tạo ra, tần suất sử dụng AI và cảnh báo hệ thống.')}</p>
        </div>
        <DateFilterBar range={range} onRefresh={() => load(range.startDate, range.endDate)} />
      </div>

      {usersDashboardData && (
        <div className="dashboard-body">
          {/* System Warnings Banners */}
```

Phần JSX bên dưới (cảnh báo, thẻ KPI, biểu đồ, bảng) chép từ `AdminPage` cũ với hai thay thế cơ học giống commit 8
(`{dateFilter}` và `renderGrowthBadge`).

#### Đối chiếu với tab cũ

| Hành vi | Tab cũ | Trang mới |
|---|---|---|
| Tải khi vào tab | `loadTabData` rẽ nhánh theo `activeTab` | `useEffect` riêng của trang |
| Đổi ngày thì tải lại | Có | Có |
| Lỗi API | Toast, `usersDashboardData = null` | Giống |
| `SlideTrendTooltip` | Định nghĩa trong `AdminPage.jsx` | Định nghĩa trong file trang này |
| Trạng thái `loading` | Dùng chung cho cả bốn tab | Riêng của trang, không ảnh hưởng trang khác |

Điểm cuối cùng giải quyết một lỗi tiềm ẩn của bản cũ: một biến `loading` dùng chung có thể làm lớp phủ "Đang tải"
của tab này hiện khi tab khác đang gọi API.

#### Kiểm tra

```bash
cd front-end
npx eslint src/pages/admin
```

Lần đầu viết, ESLint báo `Activity` được import nhưng không dùng (biểu tượng này chỉ cần cho menu, đã nằm ở
`AdminLayout`); import thừa đã được bỏ trước khi commit.

Kiểm tra bằng mắt sau commit 12:

| # | Mục | Kết quả mong đợi |
|---|---|---|
| 1 | Mở `/admin/activity` | Ba cảnh báo, ba thẻ KPI, biểu đồ và bảng top người dùng |
| 2 | Khoảng lọc không có slide nào | Biểu đồ rỗng kèm dòng thông báo phủ lên |
| 3 | Rê chuột lên điểm trên biểu đồ | Tooltip hiện ngày (`dd/MM`) và số slide |
| 4 | Đổi theme | Nhãn trục và lưới đổi màu theo theme |
| 5 | `document-service` tắt | Toast "Không thể tải dữ liệu project..." |

#### Ghi chú cho người review

- File chứa 239 dòng, phần lớn là JSX trình bày; logic nằm gọn ở khoảng 60 dòng đầu.
- Các `className` (`warning-banner`, `kpi-card`, `trend-panel`...) đã có sẵn trong `Admin.css` từ commit 8.
- Chuỗi dịch giữ nguyên bản tiếng Việt của tab cũ nên không cần cập nhật từ điển.

---

### Commit 10 — `refactor(front-end): add AdminUsersPage`

#### Mục đích

Tách tab "Quản lý thành viên" thành trang `AdminUsersPage`. Đây là trang phức tạp nhất: danh sách có lọc, tìm kiếm và phân trang
phía server, đổi vai trò, xem/sửa/xoá người dùng và hộp thoại thêm mới. Commit này cũng thực hiện quyết định **bỏ dữ liệu
người dùng giả**.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/pages/admin/AdminUsersPage.jsx` | Thêm | Trang thành viên (347 dòng) |

#### Chức năng của trang

| Nhóm | Chức năng | Gọi API |
|---|---|---|
| Danh sách | Tìm theo tên hoặc email, lọc trạng thái, lọc vai trò, đổi số dòng, chuyển trang | `getUsers(filters)` |
| Vai trò | Chuyển một thành viên giữa User và Admin | `updateUserRoles(id, roles)` |
| Thêm | Mở hộp thoại tạo người dùng | `createUser(payload)` |
| Xem, sửa | Mở hộp thoại chi tiết, tải bản đầy đủ trước khi hiển thị | `getUser(id)`, `updateUser(id, payload)` |
| Xoá | Xác nhận rồi xoá | `deleteUser(id)` |

#### Bỏ dữ liệu giả

Bản cũ có hàm `getMockUsers()` và dùng nó ở hai chỗ: khi API trả dữ liệu không có `items`/`content`, và khi API ném lỗi.
Kết quả là bảng vẫn hiện 4 tài khoản như `admin@aislide.com` hay `userpro@example.com` dù không có kết nối tới server.
Quản trị viên dễ tưởng đó là người dùng thật và thao tác trên chúng.

| Tình huống | Bản cũ | Trang mới |
|---|---|---|
| API lỗi khi mở trang | Hiện 4 người dùng giả | Toast lỗi, bảng trống |
| API lỗi khi chuyển trang | Toast lỗi (đã đúng) | Giống |
| API trả rỗng | Hiện 4 người dùng giả | Bảng trống |

```mermaid
flowchart TD
    M["Mở /admin/users"] --> L["loadUsersPage({})"]
    L --> A["adminService.getUsers"]
    A -->|"thành công"| T["Hiện danh sách + phân trang"]
    A -->|"lỗi"| E["Toast lỗi, bảng trống"]
```

#### Luồng đổi vai trò

```mermaid
sequenceDiagram
    actor A as Admin
    participant P as AdminUsersPage
    participant D as confirmDialog
    participant S as adminService
    A->>P: Bấm "Admin" trên một hàng
    P->>D: Hỏi xác nhận (nêu rõ có hiệu lực từ lần đăng nhập sau)
    D-->>P: đồng ý
    P->>P: Giữ nguyên role gói USER_*, thêm hoặc bớt ADMIN
    P->>S: updateUserRoles(id, roles)
    S-->>P: user đã cập nhật
    P->>P: Cập nhật hàng trong bảng + toast thành công
```

Ba ràng buộc ngăn thao tác nguy hiểm, thể hiện bằng nút bị vô hiệu hoá kèm gợi ý (`title`):

| Ràng buộc | Điều kiện | Lý do |
|---|---|---|
| Không tự đổi vai trò của chính mình | `u.email === user?.email` | Tránh vô tình tự hạ quyền |
| Phải giữ ít nhất một Admin | Admin cuối cùng (`adminCount <= 1`) | Tránh khoá cả hệ thống ngoài khu vực quản trị |
| Không tự xoá tài khoản của mình | Nút xoá `disabled` ở hàng của mình | Cùng lý do |

Ghi chú quan trọng: vai trò được đổi ở server, nhưng token đang dùng của người bị đổi vẫn mang `scope` cũ cho đến khi
được cấp lại. Đó là lý do hộp thoại xác nhận ghi "có hiệu lực từ lần đăng nhập tiếp theo của họ".

#### Quyền gói không sửa ở đây

Form chỉ gửi `roles: [planRole, ...(isAdmin ? ['ADMIN'] : [])]` trong đó `planRole` lấy từ dữ liệu hiện có (`planRoleOf(member)`),
người dùng không chọn được. Việc cấp gói FREE, PRO, ULTRA phải đi qua luồng subscription và thanh toán, đúng như
quy ước của dự án.

#### Những gì lấy từ người đăng nhập

Trang vẫn đọc `user?.email` từ store, nhưng **chỉ để** nhận ra hàng của chính mình (không tự đổi vai trò, không tự xoá).
Việc "tôi có phải admin không" không còn được trang quyết định; `AdminRoute` đã làm trước khi trang được hiển thị.

#### Phần mã quan trọng

Hàm tải trang, được bọc `useCallback` để dùng làm phụ thuộc của `useEffect` mà không gây vòng lặp:

`front-end/src/pages/admin/AdminUsersPage.jsx`

```jsx
  const loadUsersPage = useCallback(async (filters) => {
    const nextFilters = { ...userFiltersRef.current, ...filters };
    userFiltersRef.current = nextFilters;
    setUserFilters(nextFilters);
    setLoading(true);
    try {
      const data = await adminService.getUsers(nextFilters);
      setUsersList(data?.items || data?.content || []);
      setUsersPagination(paginationOf(data, nextFilters));
    } catch (err) {
      addToast(err.message || tr('Không thể tải danh sách người dùng'), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast, tr]);
```

Hiệu ứng tải lần đầu:

`front-end/src/pages/admin/AdminUsersPage.jsx`

```jsx
  // First visit: load page 0. Errors show a toast and leave the table empty (no placeholder users).
  useEffect(() => {
    const timer = window.setTimeout(() => void loadUsersPage({}), 0);
    return () => window.clearTimeout(timer);
  }, [loadUsersPage]);

```

#### Đối chiếu với tab cũ

| Hạng mục | Tab cũ | Trang mới |
|---|---|---|
| Tải lần đầu | `loadTabData` nhánh `users` | `loadUsersPage({})` trong `useEffect` |
| Dữ liệu giả | `getMockUsers()` | Không còn |
| Trạng thái `loading` | Dùng chung bốn tab | Riêng của trang |
| Kiểm tra quyền admin | Trong `useEffect` của `AdminPage` | `AdminRoute` |
| Hộp thoại người dùng | Trong `AdminPage`, cùng cấp với tab | Trong trang, truyền cho `AdminPageFrame` làm `children` |
| `isAdminMember`, `planRoleOf`... | Hàm cục bộ | Import từ `adminShared.js` |

#### Kiểm tra

```bash
cd front-end
npx eslint src/pages/admin
```

Kiểm tra bằng mắt sau commit 12:

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | Mở `/admin/users` | Bảng 10 dòng, phân trang đúng tổng số |
| 2 | Gõ từ khoá, bấm "Áp dụng" | Danh sách lọc, trở về trang 1 |
| 3 | Bấm "Đặt lại" | Bộ lọc về mặc định |
| 4 | Tắt `user-service`, tải lại | Toast lỗi, **không** có người dùng giả |
| 5 | Chuyển một user sang Admin | Có hộp thoại xác nhận, hàng đổi trạng thái |
| 6 | Thử đổi vai trò của chính mình | Nút vô hiệu hoá, có gợi ý |
| 7 | Bấm biểu tượng mắt | Hộp thoại chi tiết ở chế độ chỉ đọc |
| 8 | Thêm người dùng với mật khẩu 5 ký tự | Toast "Mật khẩu phải có ít nhất 6 ký tự" |

#### Ghi chú cho người review

- Logic nghiệp vụ (validate form, chuẩn bị payload, cập nhật bảng cục bộ) được chép nguyên văn từ `AdminPage`; chỉ thay đổi
  `loadUsersPage` thành `useCallback` và bỏ nhánh dùng dữ liệu giả.
- Các chuỗi báo lỗi và xác nhận không đổi nên không phải cập nhật từ điển i18n.
- Việc xoá hàm `getMockUsers` khỏi mã nguồn xảy ra ở commit 12, khi `AdminPage.jsx` cũ bị xoá hoàn toàn.

---

### Commit 11 — `refactor(front-end): add AdminPackagesPage`

#### Mục đích

Tách tab "Giá gói cước" thành trang `AdminPackagesPage`: bảng các gói (theo từng chu kỳ tháng hoặc năm) và hộp thoại sửa giá
VNĐ và USD. Đây là trang cuối trong bốn trang; sau commit này mọi nội dung của `AdminPage` đã có bản mới tương ứng.

#### File thay đổi

| File | Loại | Nội dung |
|---|---|---|
| `front-end/src/pages/admin/AdminPackagesPage.jsx` | Thêm | Trang giá gói cước (137 dòng) |

#### Phạm vi chỉnh sửa

Trang chỉ cho sửa **giá**. Tên, mô tả, chu kỳ và quyền lợi của gói được giữ cố định để không làm lệch với luồng
thanh toán. Khi lưu, payload gửi lên vẫn mang đủ các trường cũ, chỉ hai giá trị tiền thay đổi:

```js
await adminService.updateSubscriptionPackage(packageDialog.id, {
  name: packageDialog.name,
  description: packageDialog.description,
  billingCycle: packageDialog.billingCycle,
  priceVnd,
  priceUsd,
});
```

| Trường | Sửa được | Ghi chú |
|---|---|---|
| `priceVnd` | Có | Số không âm, bước 1 |
| `priceUsd` | Có | Số không âm, bước 0,01 |
| `name`, `description` | Không | Gửi lại nguyên giá trị hiện có |
| `billingCycle` | Không | `0` là tháng, `1` là năm |

Hai loại tiền đi theo hai nhà cung cấp thanh toán: VNĐ qua PayOS và USD qua Stripe, nên cả hai giá đều phải hợp lệ.

#### Luồng sửa giá

```mermaid
sequenceDiagram
    actor A as Admin
    participant P as AdminPackagesPage
    participant S as adminService
    participant B as subscription-service
    A->>P: Bấm biểu tượng bút ở một dòng
    P->>P: openPackagePriceEditor → mở hộp thoại với giá hiện tại
    A->>P: Nhập giá mới, bấm "Lưu giá"
    P->>P: Kiểm tra số hữu hạn và không âm
    alt không hợp lệ
        P-->>A: Toast "Giá phải là số không âm"
    else hợp lệ
        P->>S: updateSubscriptionPackage(id, payload)
        S->>B: PUT gói cước
        B-->>S: gói đã cập nhật
        S-->>P: gói đã cập nhật
        P->>P: Thay dòng tương ứng trong bảng, đóng hộp thoại
        P-->>A: Toast "Đã cập nhật giá gói"
    end
```

#### Bảng hiển thị

```text
┌───────────────────────┬──────────┬──────────────┬──────────┬──────────┐
│ Gói                   │ Chu kỳ   │ Giá VNĐ      │ Giá USD  │ Thao tác │
├───────────────────────┼──────────┼──────────────┼──────────┼──────────┤
│ Gói Chuyên Nghiệp     │ Hằng tháng│ 199.000 ₫    │ $9.00    │   ✎      │
│ Gói Chuyên Nghiệp     │ Hằng năm │ 1.990.000 ₫  │ $90.00   │   ✎      │
│ Gói Vô Cực            │ Hằng tháng│ 399.000 ₫    │ $17.00   │   ✎      │
└───────────────────────┴──────────┴──────────────┴──────────┴──────────┘
  (số liệu minh hoạ, giá thật lấy từ subscription-service)
```

Khi danh sách trống và không đang tải, bảng hiện một dòng "Chưa có gói cước" thay vì để trống.

#### Mã nguồn phần đầu của trang

`front-end/src/pages/admin/AdminPackagesPage.jsx`

```jsx
import { useCallback, useEffect, useState } from 'react';
import { Loader2, Pencil, Save, X } from 'lucide-react';
import { useUIStore } from '../../store';
import { adminService } from '../../services/adminService';
import { useI18n } from '../../i18n/I18nContext';
import { formatCurrency } from './adminShared.js';
import AdminPageFrame from './AdminPageFrame.jsx';
import './Admin.css';

export default function AdminPackagesPage() {
  const { tr } = useI18n();
  const { addToast } = useUIStore();
  const [loading, setLoading] = useState(false);
  const [packages, setPackages] = useState([]);
  const [packageDialog, setPackageDialog] = useState(null);
  const [packageForm, setPackageForm] = useState({ priceVnd: '', priceUsd: '' });
  const [packageSaving, setPackageSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setPackages(await adminService.getSubscriptionPackages());
    } catch (error) {
      addToast(error.message || tr('Không thể tải danh sách gói cước'), 'error');
    } finally {
      setLoading(false);
    }
  }, [addToast, tr]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const openPackagePriceEditor = (subscriptionPackage) => {
    setPackageDialog(subscriptionPackage);
    setPackageForm({
      priceVnd: String(subscriptionPackage.priceVnd ?? ''),
      priceUsd: String(subscriptionPackage.priceUsd ?? '')
    });
  };

  const handleSavePackagePrice = async (event) => {
    event.preventDefault();
    const priceVnd = Number(packageForm.priceVnd);
```

#### Bỏ cấu hình AI

Ở `AdminPage` cũ còn hai dấu vết của một tính năng "cấu hình AI theo gói" chưa bao giờ hoàn thiện:

| Dấu vết | Tình trạng |
|---|---|
| State `aiConfigs` với hai bản ghi mẫu (`USER_FREE`, `USER_PRO`) | Không có JSX nào hiển thị |
| Nhánh `activeTab === 'configs'` gọi `adminService.getAIConfigs()` | `adminService` **không có** hàm này, và không tab nào đặt `activeTab = 'configs'` |

Cả hai là code chết, không được chép sang trang mới. Nếu sau này cần quản lý cấu hình AI, nên thiết kế lại như một trang
riêng với API rõ ràng thay vì phục hồi đoạn này.

#### Khác biệt với tab cũ

| Hạng mục | Tab cũ | Trang mới |
|---|---|---|
| Lỗi khi tải gói | Chỉ ghi `console.error`, bảng trống không báo | Hiện toast lỗi và vẫn ghi log nếu cần |
| Trạng thái `loading` | Dùng chung bốn tab | Riêng của trang |
| Hàm `formatCurrency` | Lồng trong `AdminPage` | Import từ `adminShared.js` |
| Chuỗi mới | Không | `Không thể tải danh sách gói cước` (dùng khi tải lỗi) |

Điểm "toast khi lỗi" là cải thiện nhỏ có chủ ý: bản cũ không báo gì khi `subscription-service` tắt, nên quản trị viên
thấy bảng "Chưa có gói cước" và không biết nguyên nhân thật là lỗi kết nối.

#### Kiểm tra

```bash
cd front-end
npx eslint src/pages/admin
```

Kiểm tra bằng mắt sau commit 12:

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | Mở `/admin/packages` | Bảng gói với chu kỳ, giá VNĐ và USD |
| 2 | Bấm bút, đặt giá VNĐ là `-1`, lưu | Toast "Giá phải là số không âm", hộp thoại giữ nguyên |
| 3 | Đặt giá hợp lệ rồi lưu | Dòng cập nhật, hộp thoại đóng, toast thành công |
| 4 | Mở trang `/pricing` của người dùng | Giá mới được hiển thị |
| 5 | Tắt `subscription-service`, tải lại | Toast lỗi tải gói |

#### Ghi chú cho người review

- Sau commit 11, bốn trang mới đã đủ thay thế `AdminPage`, nhưng router vẫn dùng bản cũ cho đến commit 12.
- Việc sửa giá không ảnh hưởng các đơn đang thanh toán dở: đơn lưu số tiền tại thời điểm tạo.
- Quy tắc nghiệp vụ payment (đơn PENDING cũ chuyển EXPIRED, không hoàn tiền chênh lệch) hoàn toàn không đổi.

---

### Commit 12 — `feat(front-end): route admin pages under /admin`

#### Mục đích

Đây là commit **chuyển hẳn** sang cấu trúc mới: gắn `AdminRoute`, `AdminLayout` và bốn trang vào router, rồi xoá
`AdminPage` cũ cùng CSS của nó. Từ commit này, khu vực quản trị có giao diện riêng và mỗi mục có URL riêng.

#### File thay đổi

| File | Loại | Thay đổi |
|---|---|---|
| `front-end/src/App.jsx` | Sửa | +13 dòng, nhóm route `/admin` mới và các import |
| `front-end/src/pages/AdminPage/AdminPage.jsx` | Xoá | 1064 dòng |
| `front-end/src/pages/AdminPage/AdminPage.css` | Xoá | 235 dòng |

Tổng: 13 dòng thêm, 1305 dòng xoá. Toàn bộ nội dung của hai file bị xoá đã có bản tương ứng ở các commit 6 đến 11.

#### Nhóm route mới

`front-end/src/App.jsx`

```jsx
        <Route path="/admin" element={<AdminRoute><AdminLayout /></AdminRoute>}>
          <Route index element={<Navigate to="/admin/revenue" replace />} />
          <Route path="revenue" element={<AdminRevenuePage />} />
          <Route path="activity" element={<AdminActivityPage />} />
          <Route path="users" element={<AdminUsersPage />} />
          <Route path="packages" element={<AdminPackagesPage />} />
        </Route>
```

Đây là **route cha có route con** của React Router. Phần tử của route cha (`AdminRoute` bọc `AdminLayout`) được render một
lần, còn `<Outlet />` trong `AdminLayout` hiển thị trang con khớp với URL.

```mermaid
flowchart TD
    R["/admin"] --> G["AdminRoute"]
    G --> L["AdminLayout"]
    L --> O["Outlet"]
    O --> I["index → Navigate /admin/revenue"]
    O --> A["revenue → AdminRevenuePage"]
    O --> B["activity → AdminActivityPage"]
    O --> C["users → AdminUsersPage"]
    O --> D["packages → AdminPackagesPage"]
```

Lợi ích so với cách cũ (một trang, bốn tab bằng state):

| | Cách cũ | Cách mới |
|---|---|---|
| Mỗi mục có URL riêng | Không (luôn `/admin`) | Có (`/admin/users`...) |
| Tải lại trang | Về tab đầu tiên | Giữ nguyên mục đang xem |
| Chia sẻ đường dẫn | Không thể trỏ tới một tab | Có thể |
| Nút Back của trình duyệt | Rời cả trang admin | Quay lại mục trước |
| Chuyển mục | Giữ state của cả bốn tab trong một component | Mỗi trang giữ state riêng, tải lại khi vào |

#### Vì sao `Navigate` dùng đường dẫn tuyệt đối

`<Navigate to="/admin/revenue" replace />` được viết đầy đủ thay vì `to="revenue"` để không phụ thuộc vào cách React Router
tính đường dẫn tương đối trong route cha. `replace` giúp `/admin` không nằm trong lịch sử: bấm Back từ `/admin/revenue`
không bị đẩy ngược lại `/admin` rồi chuyển hướng tiếp một lần nữa.

#### Điều gì thay đổi với người dùng

| Người dùng | Trước | Sau |
|---|---|---|
| Chưa đăng nhập, mở `/admin/...` | Về `/login` | Về `/login` |
| USER thường mở `/admin/...` | Vào được khung admin rồi bị `navigate('/dashboard')` từ trong trang | `AdminRoute` chuyển về `/dashboard` kèm toast, **không bao giờ** render khung admin |
| ADMIN mở `/admin` | Trang admin trong layout của USER | Layout admin riêng, vào `/admin/revenue` |
| Các URL của USER (`/generate`, `/documents`...) | Không đổi | Không đổi |

Mục "Quản trị Admin" trong `AppSidebar` và `Navbar` vẫn trỏ về `/admin`, nay dẫn tới giao diện admin mới.
Việc đổi cách kiểm tra quyền và nhãn của các mục này nằm ở commit 13 và 14.

#### Code đã bị xoá nằm ở đâu bây giờ

| Trong `AdminPage.jsx` cũ | Chuyển tới | Commit |
|---|---|---|
| Hằng số, hàm định dạng, nhãn | `pages/admin/adminShared.js` | 6 |
| `renderGrowthBadge` | `pages/admin/GrowthBadge.jsx` | 6 |
| State ngày, preset, `dateFilter` | `useDateRange.js`, `DateFilterBar.jsx` | 7 |
| Tab doanh thu | `AdminRevenuePage.jsx` | 8 |
| Tab hoạt động, `SlideTrendTooltip` | `AdminActivityPage.jsx` | 9 |
| Tab thành viên, hộp thoại người dùng | `AdminUsersPage.jsx` | 10 |
| Tab giá gói, hộp thoại giá | `AdminPackagesPage.jsx` | 11 |
| Kiểm tra quyền admin trong `useEffect` | `AdminRoute.jsx` | 3 |
| `ADMIN_TABS` | `NAV_GROUPS` trong `AdminLayout.jsx` | 4 |
| `getMockUsers()` | **Bỏ** | 12 |
| State `aiConfigs`, nhánh `configs` | **Bỏ** | 12 |
| `AdminPage.css` | `Admin.css` (bỏ phần tab và tiêu đề) | 8 |

#### Kết quả kiểm tra

Đã chạy `vite` ở chế độ phát triển và thử trên trình duyệt nhúng. Không có backend nên các lệnh gọi API báo lỗi kết nối,
đúng như thiết kế; phần được kiểm tra là **điều hướng và bố cục**:

| # | Tình huống | Kết quả thực tế |
|---|---|---|
| 1 | Chưa đăng nhập, mở `/admin/users` | Chuyển về `/login` |
| 2 | Token có `scope = ROLE_USER_FREE`, mở `/admin/users` | Chuyển về `/dashboard`, đúng **1** toast (không lặp ở StrictMode) |
| 3 | Token có `scope = ROLE_ADMIN ROLE_USER_FREE`, mở `/admin` | Chuyển sang `/admin/revenue`, khung admin hiện đủ, tiêu đề "Doanh thu & Giao dịch" |
| 4 | Ở bước 3, API doanh thu lỗi | Log lỗi `[AdminRevenuePage]`, không vỡ giao diện |
| 5 | Admin mở `/admin/users`, API lỗi | Bảng trống, "Hiển thị 0 / 0", **không** có người dùng giả |

Token trong thử nghiệm là chuỗi dựng tay (không có chữ ký thật). Việc các bước 2 và 3 phân biệt đúng quyền chứng minh
giao diện đọc role từ `scope` của token chứ không từ dữ liệu khác.

Chưa kiểm tra được với backend thật: dữ liệu thống kê, thao tác thêm, sửa, xoá người dùng và sửa giá gói. Phần mã xử lý
những thao tác này được chép nguyên văn từ `AdminPage` cũ nên rủi ro thấp, nhưng nên thử trên môi trường có backend.

#### Kiểm tra tĩnh

```bash
cd front-end
npx eslint src/App.jsx src/pages/admin src/components/layout/AdminLayout.jsx src/components/layout/AdminRoute.jsx
npx vite build
node --test tests/jwt.test.js tests/roles.test.js tests/adminShared.test.js
```

Các file thuộc phạm vi thay đổi không có lỗi lint. Toàn dự án còn một số lỗi lint có từ trước (ví dụ quy tắc
`set-state-in-effect` ở `App.jsx` phần `GoogleCallback`, `TemplatesPage`, `ThemeContext`); commit này không thêm lỗi mới.

#### Ghi chú cho người review

- Diff của commit này chủ yếu là xoá. Để thấy nội dung thay đổi thật, đọc 13 dòng thêm vào `App.jsx`.
- Không còn file nào import `AdminPage`; tìm chuỗi `AdminPage/` trong `src` sẽ không có kết quả.
- Commit 13 đến 15 hoàn thiện phần còn lại: kiểm tra role bằng JWT ở sidebar và navbar, nút chuyển giao diện, điều hướng sau đăng nhập.

---

### Commit 13 — `refactor(front-end): use JWT roles in sidebar and navbar`

#### Mục đích

Thay bốn đoạn kiểm tra quyền viết tay ở giao diện USER bằng một lời gọi `isAdmin(token)`. Từ commit này, **không còn
nơi nào** dựa vào `user.roles` hay email `admin@aislide.com` để quyết định hiện mục Admin.

#### File thay đổi

| File | Loại | Thay đổi |
|---|---|---|
| `front-end/src/components/layout/AppSidebar.jsx` | Sửa | +5, −4 dòng |
| `front-end/src/components/layout/Navbar.jsx` | Sửa | +6, −4 dòng |

#### Trước và sau

Ở `AppSidebar`:

```jsx
// Trước
const isAdmin = user?.roles?.some((role) =>
  ['ADMIN', 'ROLE_ADMIN'].includes(role?.name) || ['ADMIN', 'ROLE_ADMIN'].includes(role?.code),
) || user?.email === 'admin@aislide.com';

// Sau
const { user, token, logout } = useAuthStore();
const canManage = isAdmin(token);
```

Ở `Navbar`, cùng một điều kiện dài bị lặp **ba lần** (menu ngang, menu thả xuống của tài khoản, menu di động):

```jsx
// Trước (lặp 3 lần)
{user?.roles?.some(r => r.name === 'ADMIN' || r.code === 'ADMIN' || r.name === 'ROLE_ADMIN' || user?.email === 'admin@aislide.com') && (
  <Link to="/admin" ...>

// Sau (tính một lần ở đầu component, dùng 3 lần)
const canManage = isAdmin(token);
{canManage && (
  <Link to="/admin" ...>
```

#### Vì sao đặt tên `canManage` thay vì `isAdmin`

Tên `isAdmin` đã được import từ `utils/roles.js`. Biến cục bộ trùng tên sẽ che hàm import và gây lỗi khó thấy
(`isAdmin is not a function`). `canManage` cũng diễn đạt đúng nghĩa hơn: biến này quyết định có hiện **lối vào quản trị** hay không.

#### Năm nơi kiểm tra quyền nay còn lại một

```mermaid
flowchart LR
    subgraph Truoc["Trước"]
        A1["AppSidebar<br/>user.roles + email"]
        A2["Navbar (menu ngang)<br/>user.roles + email"]
        A3["Navbar (menu thả xuống)<br/>user.roles + email"]
        A4["Navbar (menu di động)<br/>user.roles + email"]
        A5["AdminPage<br/>user.roles + email"]
    end
    subgraph Sau["Sau"]
        R["utils/roles.js<br/>isAdmin(token)"]
        B1["AppSidebar"]
        B2["Navbar x3"]
        B3["AdminRoute"]
    end
    B1 --> R
    B2 --> R
    B3 --> R
```

#### Hệ quả

| Tình huống | Trước | Sau |
|---|---|---|
| Quyền admin bị thu hồi ở server, token đã được cấp lại | Mục Admin vẫn hiện (dữ liệu `user.roles` cũ trong localStorage) | Mục Admin biến mất ngay khi token mới được lưu |
| Ai đó đăng ký bằng email `admin@aislide.com` | Thấy mục Admin | Không thấy, trừ khi token có `ROLE_ADMIN` |
| Cùng tài khoản đăng nhập hai nơi | Hai nơi có thể thấy hai kết quả khác nhau | Cùng một nguồn là token của từng phiên |

Việc "email cố định `admin@aislide.com`" là lối tắt tạm của giai đoạn đầu; khi bỏ đi, tài khoản quản trị mặc định
vẫn hoạt động bình thường vì backend cấp cho nó role `ADMIN` và token mang `ROLE_ADMIN`.

#### Kiểm tra

```bash
cd front-end
grep -rn "admin@aislide\|ROLE_ADMIN\|roles?.some" src/components/layout
```

Lệnh trên không được trả kết quả nào trong thư mục `layout`. ESLint báo một lỗi `set-state-in-effect` ở `AppSidebar.jsx`
(dòng `setProfileOpen(false)` trong effect), đây là lỗi **có sẵn từ trước** và không liên quan đến thay đổi này.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | Đăng nhập USER thường | Sidebar và menu không có mục quản trị |
| 2 | Đăng nhập ADMIN | Sidebar có mục "Quản trị Admin"; Navbar có "Admin" ở cả ba menu |
| 3 | Xoá `auth-storage` rồi đăng nhập lại bằng USER | Không còn dấu vết của mục Admin |

#### Ghi chú cho người review

- Diff chỉ thay điều kiện; không đổi bố cục, nhãn hay đường dẫn. Nhãn và nút quay lại giao diện admin được chỉnh ở commit 14.
- `useAuthStore()` vẫn được dùng không selector ở hai component này như trước, để không đổi hành vi render ngoài phạm vi.

---

### Commit 14 — `feat(front-end): add admin and user view switch buttons`

#### Mục đích

Cho phép ADMIN đi lại giữa hai giao diện bằng một cú bấm, đúng quyết định "Admin vẫn là một tài khoản bình thường":

- Trong giao diện **Admin**: nút "Chuyển sang giao diện người dùng".
- Trong giao diện **USER**: lối vào "Vào trang quản trị", chỉ hiện với ADMIN (đã có từ commit 13, nay đổi nhãn cho rõ).

#### File thay đổi

| File | Loại | Thay đổi |
|---|---|---|
| `front-end/src/components/layout/AdminLayout.jsx` | Sửa | Thêm nút chuyển sang giao diện người dùng |
| `front-end/src/components/layout/AppSidebar.jsx` | Sửa | Nhãn mục quản trị thành "Vào trang quản trị" |
| `front-end/src/components/layout/Navbar.jsx` | Sửa | Đổi nhãn ở menu ngang, menu thả xuống và menu di động |
| `front-end/src/i18n/I18nProvider.jsx` | Sửa | Thêm 6 chuỗi tiếng Anh cho các nhãn mới |

#### Hai chiều chuyển

```mermaid
flowchart LR
    A["Giao diện ADMIN<br/>/admin/*"] -->|"Chuyển sang giao diện người dùng"| U["Giao diện USER<br/>/dashboard"]
    U -->|"Vào trang quản trị<br/>(chỉ hiện nếu isAdmin(token))"| A
```

| Nút | Ở đâu | Điều kiện hiện | Đích |
|---|---|---|---|
| Chuyển sang giao diện người dùng | Cuối thanh bên admin | Luôn (đã qua `AdminRoute`) | `/dashboard` |
| Vào trang quản trị | Sidebar USER, menu ngang, menu thả xuống, menu di động | `isAdmin(token)` | `/admin` (rồi sang `/admin/revenue`) |

Nút chuyển sang giao diện người dùng là một `Link` thường, không phải `NavLink`: nó không bao giờ ở trạng thái "đang chọn" vì
đích nằm ngoài khu vực admin.

#### Vì sao đây là lựa chọn đúng

Nếu tải lại trang luôn đưa Admin về `/admin`, nút chuyển giao diện sẽ vô nghĩa: Admin sang giao diện người dùng, nhấn F5
và bị kéo ngược lại. Vì redirect về `/admin` chỉ xảy ra sau **đăng nhập** (commit 15), việc chuyển giao diện là một lựa chọn
bền vững cho đến khi người dùng chủ động đổi lại hoặc đăng nhập lại.

```mermaid
stateDiagram-v2
    [*] --> Admin: Đăng nhập bằng tài khoản ADMIN
    Admin --> User: Bấm "Chuyển sang giao diện người dùng"
    User --> User: F5 (ở lại giao diện USER)
    User --> Admin: Bấm "Vào trang quản trị"
    Admin --> Admin: F5 (ở lại giao diện Admin)
    Admin --> [*]: Đăng xuất
    User --> [*]: Đăng xuất
```

#### Mã nguồn nút mới trong `AdminLayout`

`front-end/src/components/layout/AdminLayout.jsx`

```jsx
            <Link to="/dashboard" className="admin-sidebar-link" title={tr('Chuyển sang giao diện người dùng')}>
              <ArrowLeftRight size={19} />
              <span>{tr('Chuyển sang giao diện người dùng')}</span>
            </Link>
```

Nút tái sử dụng lớp `admin-sidebar-link` của commit 5, nên không cần CSS mới. Khi thanh bên thu gọn, chỉ còn biểu tượng
`ArrowLeftRight` và nhãn hiện qua `title`.

#### Bảng nhãn sau thay đổi

| Vị trí | Nhãn cũ | Nhãn mới |
|---|---|---|
| `AppSidebar`, mục trong nhóm "Không gian làm việc" | Quản trị Admin | Vào trang quản trị |
| `Navbar`, menu thả xuống | Quản trị Admin | Vào trang quản trị |
| `Navbar`, menu ngang trên máy tính | Admin | Quản trị |
| `Navbar`, menu di động | Admin | Vào trang quản trị |
| `AdminLayout` (mới) | không có | Chuyển sang giao diện người dùng |

Menu ngang đổi thành "Quản trị" (ngắn) vì thanh đã có nhiều mục; ba vị trí còn lại đủ chỗ cho nhãn đầy đủ.

#### Chuỗi i18n thêm mới

| Khoá (tiếng Việt) | Tiếng Anh |
|---|---|
| Vào trang quản trị | Go to admin console |
| Chuyển sang giao diện người dùng | Switch to user interface |
| Quản trị | Admin |
| Thống kê | Statistics |
| Quản lý | Management |
| Không thể tải danh sách gói cước | Could not load the package list |

Ba chuỗi cuối thực ra thuộc commit 4 và 11 (nhóm menu admin và thông báo lỗi tải gói). Chúng được bổ sung ở đây cùng lúc để
gom việc dịch vào một chỗ. Các chuỗi khác dùng ở khu vực admin (tên mục, tiêu đề, nút lọc) đã có bản dịch từ `AdminPage` cũ.

#### Kiểm tra

```bash
cd front-end
npx eslint src/components/layout/AdminLayout.jsx src/components/layout/Navbar.jsx
npx vite build
```

`I18nProvider.jsx` có 4 lỗi `no-dupe-keys` (khoá `Thư viện`, `Xem trước`, `Xóa template`, `Đăng nhập Google thất bại`) có từ
trước; số lỗi không đổi sau thay đổi này, và 6 khoá mới không trùng với khoá nào.

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | ADMIN ở `/admin/users`, bấm "Chuyển sang giao diện người dùng" | Sang `/dashboard` với sidebar USER |
| 2 | Ở bước 1, bấm "Vào trang quản trị" | Về giao diện admin |
| 3 | Ở giao diện USER, nhấn F5 | Ở lại giao diện USER |
| 4 | USER thường | Không thấy "Vào trang quản trị" ở bất kỳ menu nào |
| 5 | Chuyển ngôn ngữ sang tiếng Anh | Nhãn hiện "Go to admin console" và "Switch to user interface" |

#### Ghi chú cho người review

- Nút mới đặt trên cùng của khối dưới thanh bên, ngay trên hồ sơ người dùng, để dễ thấy nhưng không lẫn với nút đăng xuất.
- Không thêm route hay logic mới; đây chỉ là liên kết giữa hai giao diện đã tồn tại.

---

### Commit 15 — `feat(front-end): redirect admins to /admin after login`

#### Mục đích

Hoàn tất luồng: ngay sau khi đăng nhập, ADMIN được đưa vào `/admin`, USER vào `/dashboard`. Quy tắc này được viết một lần
trong `utils/roles.js` và dùng ở cả ba điểm đăng nhập cùng `PublicOnlyRoute`.

#### File thay đổi

| File | Loại | Thay đổi |
|---|---|---|
| `front-end/src/utils/roles.js` | Sửa | Thêm `homePathFor(token)` (+3 dòng) |
| `front-end/tests/roles.test.js` | Sửa | Thêm 1 test |
| `front-end/src/pages/AuthPage/AuthPage.jsx` | Sửa | Hai chỗ `navigate('/dashboard')` thành `navigate(homePathFor(result.token))` |
| `front-end/src/App.jsx` | Sửa | `GoogleCallback` và `PublicOnlyRoute` dùng `homePathFor` |

#### Hàm quyết định đích đến

`front-end/src/utils/roles.js`

```js
// Where a user lands right after signing in: admins start in the admin area.
export const homePathFor = (token) => (isAdmin(token) ? '/admin' : '/dashboard');
```

#### Bốn nơi dùng chung một quy tắc

| Nơi | Tình huống | Trước | Sau |
|---|---|---|---|
| `AuthPage` | Đăng nhập email và mật khẩu | `/dashboard` | `homePathFor(result.token)` |
| `AuthPage` | Đăng nhập Google qua tham số `code` trên trang auth | `/dashboard` | `homePathFor(result.token)` |
| `App.jsx` → `GoogleCallback` | Đăng nhập Google qua `/auth/google/callback` | `/dashboard` | `homePathFor(result.token)` |
| `App.jsx` → `PublicOnlyRoute` | Đã đăng nhập mà mở `/login`, `/register`... | `/dashboard` | `homePathFor(token)` |

```mermaid
sequenceDiagram
    autonumber
    actor U as Người dùng
    participant A as AuthPage
    participant S as useAuthStore
    participant R as homePathFor
    participant Router as React Router
    U->>A: Gửi form đăng nhập
    A->>S: login(user, token, refreshToken)
    A->>R: homePathFor(result.token)
    R-->>A: '/admin' hoặc '/dashboard'
    A->>Router: navigate(đích)
    Router-->>U: Hiện giao diện tương ứng
```

#### Vì sao `PublicOnlyRoute` cũng phải đổi

Ngay khi `login(...)` ghi store, `isAuthenticated` thành `true`. Nếu `PublicOnlyRoute` vẫn luôn đẩy về `/dashboard`,
nó có thể "thắng" cuộc chạy đua với `navigate('/admin')` của `AuthPage` và ADMIN sẽ rơi vào giao diện USER dù mọi thứ khác đúng.
Cho `PublicOnlyRoute` dùng cùng `homePathFor` thì dù bên nào chạy trước, kết quả vẫn cùng một đích.

```text
  Không đổi PublicOnlyRoute:
    login()  →  isAuthenticated = true  →  PublicOnlyRoute: Navigate /dashboard
    navigate('/admin')                          (có thể bị ghi đè)

  Đổi PublicOnlyRoute:
    login()  →  isAuthenticated = true  →  PublicOnlyRoute: Navigate homePathFor(token) = /admin
    navigate('/admin')                          (cùng đích, không xung đột)
```

#### Hành vi theo từng trường hợp

| Trường hợp | Đích |
|---|---|
| Token có `ROLE_ADMIN` (kể cả khi có thêm `ROLE_USER_*`) | `/admin`, sau đó tự sang `/admin/revenue` |
| Token chỉ có `ROLE_USER_FREE/PRO/ULTRA` | `/dashboard` |
| Token không giải mã được hoặc không có `scope` | `/dashboard` (mặc định an toàn) |
| Admin tải lại trang khi đang ở giao diện USER | Ở lại giao diện USER (xem commit 14) |

Điểm cuối cùng được bảo đảm vì `homePathFor` **chỉ** được gọi ở các thời điểm đăng nhập và khi mở trang chỉ dành cho khách
(`/login`, `/register`...). Không có lời gọi nào ở các trang của USER, nên tải lại ở đó không bị kéo về `/admin`.

#### Kết quả kiểm tra

Đã chạy `vite` và thử trên trình duyệt nhúng bằng token dựng tay (không cần backend):

| # | Tình huống | Kết quả thực tế |
|---|---|---|
| 1 | Đã đăng nhập với `scope = ROLE_ADMIN ROLE_USER_FREE`, mở `/login` | Chuyển tới `/admin/revenue` |
| 2 | Đã đăng nhập với `scope = ROLE_USER_FREE`, mở `/login` | Chuyển tới `/dashboard` |

Bộ kiểm thử hàm thuần: 19 test đạt (5 jwt, 8 roles, 6 adminShared).

```bash
cd front-end
node --test tests/jwt.test.js tests/roles.test.js tests/adminShared.test.js
```

Chưa kiểm tra được luồng đăng nhập thật qua form và Google vì cần backend và tài khoản thật. Cần thử thủ công với backend:

| # | Thao tác | Kết quả mong đợi |
|---|---|---|
| 1 | Đăng nhập email, mật khẩu bằng tài khoản ADMIN | Vào `/admin/revenue` |
| 2 | Đăng nhập bằng USER thường | Vào `/dashboard` |
| 3 | Đăng nhập Google bằng tài khoản ADMIN | Vào `/admin/revenue` |
| 4 | Admin bấm "Chuyển sang giao diện người dùng", nhấn F5 | Ở lại `/dashboard` |
| 5 | Đăng xuất rồi đăng nhập lại bằng ADMIN | Lại vào `/admin/revenue` |

---

## Tổng kết

### Những gì đã đổi

| Hạng mục | Trước | Sau |
|---|---|---|
| Giao diện admin | Một trang, bốn tab, dùng chung layout USER | `AdminLayout` riêng, bốn trang, mỗi trang một route |
| Nguồn role | `user.roles` và email cố định, kiểm tra ở 5 nơi | `isAdmin(token)` đọc từ claim `scope` của JWT, một nơi |
| Điều hướng sau đăng nhập | Luôn `/dashboard` | ADMIN vào `/admin`, USER vào `/dashboard` |
| Chuyển giao diện | Không có | Hai nút, hai chiều |
| Dữ liệu giả khi API lỗi | Hiện 4 người dùng giả | Báo lỗi, bảng trống |
| Code chết (cấu hình AI) | Còn trong `AdminPage` | Đã bỏ |

### Kích thước thay đổi

| Phạm vi | Số liệu |
|---|---|
| `front-end/` so với `fix/backend` | 1712 dòng thêm, 1111 dòng xoá (`git diff --numstat`) |
| Kiểm thử mới | 3 file, 19 test |
| Tài liệu này | hơn 3500 dòng |

Số dòng xoá (1111) thấp hơn tổng hai file cũ (1299 dòng) vì git coi `AdminPage.css` thành `Admin.css` là một lần đổi tên kèm
sửa nhỏ, nên phần giữ nguyên không bị tính là xoá rồi thêm.

### Điều chưa kiểm tra với backend thật

- Dữ liệu thống kê doanh thu và hoạt động.
- Thêm, sửa, xoá người dùng và đổi vai trò.
- Sửa giá gói cước.
- Đăng nhập qua form và Google.

Phần mã xử lý các thao tác này được chép nguyên văn từ `AdminPage` cũ, nên rủi ro thấp, nhưng nên chạy thử một vòng trên
môi trường có backend trước khi hợp nhất.

### Việc backend vẫn cần giữ

Mọi API quản trị phải tiếp tục có `@PreAuthorize("hasRole('ADMIN')")`. Giao diện chỉ điều hướng; hàng rào bảo mật thật nằm ở server.

### Gợi ý việc tiếp theo (không nằm trong phạm vi nhánh này)

| Việc | Lý do |
|---|---|
| Sửa các lỗi lint có từ trước (`set-state-in-effect`, khoá i18n trùng) | Giảm nhiễu khi chạy `npm run lint` toàn dự án |
| Tách bảng dịch i18n thành nhiều file theo khu vực | `I18nProvider.jsx` đang gần 1000 dòng |
| Thêm kiểm thử giao diện cho `AdminRoute` | Hiện chỉ kiểm tra bằng tay |

---

## Chỉnh sửa sau khi xem giao diện thật

Sau khi xem giao diện chạy thực tế, có ba điểm được tinh chỉnh (ghi đè một phần các mô tả ở commit 4, 5 và 14):

| Hạng mục | Trước | Sau |
|---|---|---|
| Tiêu đề trang ở thanh trên (`.admin-topbar-title`, `AdminLayout.css`) | Cỡ nhỏ `1.05rem`, chữ thường | Cỡ to `clamp(1.4rem, 2.4vw, 2rem)`, đậm 800, **in hoa**, cùng phông với tiêu đề "Xin chào" của người dùng; thanh trên cao 84px. Tiêu đề phụ trong nội dung (`h3`) giữ cỡ nhỏ như cũ |
| Nút trong thanh bên admin | Biểu tượng `ArrowLeftRight`, nhãn "Chuyển sang giao diện người dùng" | Biểu tượng `Home`, nhãn "Trang người dùng" |
| Lối vào admin ở giao diện USER | Mục "Vào trang quản trị" trong nhóm menu của sidebar | Nút gọn "Quản trị" (biểu tượng khiên) nằm cùng hàng với nút ngôn ngữ và nút theme, chỉ hiện với ADMIN |
| Nhãn trong `Navbar` (menu thả xuống, menu di động) | Vào trang quản trị | Quản trị |

`InterfaceSwitchers` nhận thêm `children` để sidebar USER đặt nút "Quản trị" vào cùng hàng với hai nút chuyển đổi.
Khi sidebar thu gọn, nút chỉ còn biểu tượng. Chuỗi tiếng Anh tương ứng: "User site" và "Admin".
