# Rev B5 优化备份分支

本分支在旧的 Rev B5 审阅分支上并列增加优化后的工程。新版从 [NextOptimization 总报告](RevB5_dot_v2/NextOptimization/README.md) 进入，主板工程是 [RevB5_dot_v2/KiCad](RevB5_dot_v2/KiCad/)，保留原样的打样文件在 [RevB5_dot_v2_打样目录](RevB5_dot_v2_打样目录/)。旧目录 `RevB5/` 保留作历史参考，不是本轮优化入口。

本次工程以用户提供的 Windows Git 归档 `a8b4c7a539e28f1a2b9b3392d31586011274242d` 为输入，应用并验证同版优化补丁。该归档不含 Git 提交对象，因此 GitHub 分支的父提交是原仓库的 Rev B5 审阅提交，不冒作 Windows 提交历史。两个 B4 S2P 与仓库中现有同路径文件逐字节一致，沿用现有文件。

未重复收录 KiCad 本机偏好和两个大波形 ZIP；ZIP 中的 54 份原始波形逐字节比对均已包含于 [历史原始波形目录](RevB5/sim/evidence/raw/)。这三项原本不纳入工程 SHA256SUMS。

**只做版本备份，不代表可投板。** 新校准片的 Gerber 均禁止下单；仍需 Windows/MATLAB 原生签核和校准片 CAM 可制造性确认。
