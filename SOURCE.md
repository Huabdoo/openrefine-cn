# 源码说明

## 上游项目

- 仓库：https://github.com/OpenRefine/OpenRefine
- 本包对应版本标签：`3.10.1`（2026-03-04 发布）
- 许可证：BSD-3-Clause（见 `LICENSE.txt`）

## 源码获取

本仓库的 Release 中附带源码包 `OpenRefine-3.10.1-source.tar.gz`，即上游标签 `3.10.1` 的源码快照。也可以直接从上游仓库按标签下载或克隆：

```
git clone https://github.com/OpenRefine/OpenRefine.git
git checkout 3.10.1
```

## 文件校验（SHA256）

| 文件 | SHA256 |
| --- | --- |
| `openrefine-win-with-java-3.10.1.zip`（上游官方 Windows 包） | `6155b20a8103244a26a8f21d41698ee52251538a838e3d5f2d5af507c8b6f3c8` |
| `OpenRefine-3.10.1-source.tar.gz`（上游源码快照） | `ed14d83322331e597f6e1ecbd67a83c232d6f4eedddd41b15dd1bcc4ab41b8fd` |

校验方法（PowerShell）：`Get-FileHash 文件名 -Algorithm SHA256`，与上表比对一致即为官方原文件。

## 自行构建（简要）

OpenRefine 使用 Maven 构建，需要 JDK 11 或更高版本：

```
mvn clean package
```

构建产物与官方发布包的对应关系、模块结构说明见上游仓库的构建文档。本中文整理包未修改上游源码，Windows 成品为上游官方构建原样再分发。
