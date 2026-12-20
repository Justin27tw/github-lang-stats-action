1. 建立個人讀取用 Token（推薦 Fine-grained PAT，最小權限）
前往 GitHub 右上角頭像 → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token：

Token name： 填好記的名稱，例如 lang-stats-readonly。

Expiration： 設定有效期限（建議 90 天或 1 年，到期後更新 Secret 即可）。

Repository access： 選擇 All repositories（才會自動涵蓋現有與未來的 Public + Private 儲存庫）。

Repository permissions： 展開後設定 Metadata: Read-only（最小唯讀權限）。若之後測試發現某些私有庫未被統計到或語言為空，再補開 Contents: Read-only（仍是唯讀，不會給予寫入或刪除權限）。

產生後立刻複製這組 Token（關閉頁面後無法再看到）。

若需要一次涵蓋多個組織（Organization）底下的私有庫，Fine-grained PAT 單次只能綁一個 Resource owner，那時才改用 Tokens (classic) 並勾選 repo 與 read:org（請務必注意 Classic repo 含寫入權限，風險較高）。

驗證方式： 已複製 github_pat_...（或 ghp_...）開頭的 Token 字串。

2. 將 Token 存進自己的 Profile repo Secret
前往自己的 Profile repo（名稱與帳號相同，例如 你的帳號/你的帳號）：

點擊上方 Settings → Secrets and variables → Actions。

點擊 New repository secret。

Name 填 STATS_TOKEN，Secret 貼上剛剛複製的 Token，儲存。

驗證方式： Repository secrets 列表中出現 STATS_TOKEN。