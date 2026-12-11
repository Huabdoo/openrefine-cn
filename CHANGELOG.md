# 版本更新说明

## v3.10.1-cn1（2026-12-11）

首个中文整理版。

- 上游软件：OpenRefine 3.10.1 官方 Windows 免安装包（自带 Java），原样打包，未修改上游程序文件。
- 新增中文资料：安装说明（INSTALL.md）、新手教程（TUTORIAL.md）、常见问题（FAQ.md）、示例数据与 GREL 常用配方（examples/）。
- 许可证文件完整保留：上游 `LICENSE.txt`（BSD-3-Clause）与第三方许可证清单（THIRD_PARTY_NOTICES.md）；源码包作为 Release 附件提供（见 SOURCE.md）。
- 附带领取码兑换系统代码（redeem-system/），供卖家侧部署使用。

## 版本对应关系

| 中文整理包版本 | 上游 OpenRefine 版本 | 上游发布日期 | 说明 |
| --- | --- | --- | --- |
| v3.10.1-cn1 | 3.10.1 | 2026-03-04 | 3.10 系列第二个稳定版（与 3.10.0 功能一致，差异为 Mac 包公证） |

## 上游 3.10 系列要点（摘录）

- 导出错误报告恢复，XLS/XLSX 错误处理清理。
- 列改名同步到分面；应用配方时有撤销通知；可“只保留匹配行并删除其余”。
- 新增 GREL 字符串规范化函数；导入支持 XZ、LZMA、7zip、ZStandard 等压缩格式。
- Windows 安装包会移除旧版本安装；`refine.bat` 在外部程序出错时正确退出。
- 完整变更见上游发布说明：https://github.com/OpenRefine/OpenRefine/releases/tag/3.10.1
