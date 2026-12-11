# B4 两份 S2P 的出处
按 [B4 原仓库](https://github.com/wishlessable/hmc634lc4-6ghz-eval-board/tree/cb654ad1ee4c6e78a47cb3de0443696651ebe9d0) 固定提交原样恢复。模型是被动夹具的数值输出，不是台架实测，也不是 ADI 器件 S 参数。原许可为 MIT，附原项目许可文本。路径及 SHA-256 见 [恢复清单](../B4_恢复输入_SHA256SUMS.txt)；历史 B2 文件不加入本补丁。

## 第三轮对 B4 快照取得记录的核对

用户确认上一轮 agent 自行取得 B4 资料，原始取得记录待用户补充。本轮直接读取上轮交接目录中的 `B4_cb654ad_复现输入快照.zip`。其长度为 4,712,541 字节，SHA-256 为 `ec4221a8e8bab02f3897d9a8979848ba0191c05973f9dbb309d22d5c0912ebcf`，与上轮交接包清单一致。ZIP 注释记有完整的 B4 提交号，归档内两份 S2P 与当前仓库逐一匹配。

从含该提交的本地历史仓库执行下列命令，可生成相同长度、相同 SHA-256 的 ZIP。B4 提交时间为 2026-12-10 14:35:02 +08:00，ZIP 成员记录了相同的年月日时分秒。提交时间、ZIP 条目时间和上方的提交浏览链接均不能确定上一轮实际取得资料的时间、命令或下载 URL。这三项待补取得日志；目前无证据能区分先取得仓库后本地打包与直接收到同一归档。

```powershell
git show -s --format="%H %cI" cb654ad1ee4c6e78a47cb3de0443696651ebe9d0
git archive --format=zip --prefix=B4-cb654ad/ -o "$env:TEMP/B4-cb654ad-source-check.zip" cb654ad1ee4c6e78a47cb3de0443696651ebe9d0
Get-FileHash -Algorithm SHA256 "$env:TEMP/B4-cb654ad-source-check.zip"
```
