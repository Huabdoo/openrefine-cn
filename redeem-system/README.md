# 领取码兑换系统（redeem-system）

为现有 Flask 网站准备的领取码下载模块：商家批量生成一次性领取码，顾客在领取页面输入领取码后获得短期有效的下载链接，文件由后端流式提供，GitHub 私有仓库地址不暴露给顾客。

> 当前状态：代码已完成并通过自动化测试，随本仓库保存，**尚未部署上线**。需要上线时按下面步骤接入现有网站即可，约 10 分钟。

## 技术栈（沿用现有网站）

- Flask 3.1.3 蓝图（Blueprint），无新增第三方依赖（仅标准库 + Flask）
- SQLite，与现有网站同一数据库文件亦可（自动新建 3 张表，不影响原有表）
- 管理接口沿用现有网站的 `X-Admin-Key` 请求头鉴权（共用 `ADMIN_KEY`）
- 部署方式不变：gunicorn + nginx + systemd

## 接入步骤

1. 把 `redeem.py` 复制到网站根目录（与 `app.py` 同级）。页面模板内嵌在模块中，无需复制 templates 文件。
2. 在 `app.py` 顶部加一行：

   ```python
   import redeem
   ```

3. 在 `app.py` 的 `init_db()` 调用之后加一行：

   ```python
   redeem.register(app)
   ```

4. 在网站 `.env` 中增加配置（见下），重启服务（`systemctl restart anxingheyan`）即可。首次启动会自动建表。

## 环境变量

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `ADMIN_KEY` | 是 | 管理密钥（与现有网站共用，已配置则无需重复） |
| `DOWNLOAD_FILE_PATH` | 二选一 | 服务器本地产品文件绝对路径，如 `/opt/anxingheyan/files/OpenRefine-3.10.1-Windows中文整理包.zip`（推荐：国内下载快、不依赖 GitHub 连通性） |
| `DOWNLOAD_FILENAME` | 否 | 顾客看到的下载文件名（默认取文件 basename） |
| `GITHUB_OWNER` / `GITHUB_REPO` / `GITHUB_ASSET_ID` / `GITHUB_TOKEN` | 二选一 | 不放本地文件时，后端用此 Token 流式代理私有仓库 Release 附件；顾客只看到本站 `/download/<token>` 地址 |
| `REDEEM_DB_PATH` | 否 | 领取码数据库路径；不填则复用网站 `DB_PATH` |

下载方式优先级：本地文件存在时用本地文件，否则走 GitHub 代理，两者都没配时下载接口返回 503。

## 路由一览

| 路由 | 方法 | 说明 |
| --- | --- | --- |
| `/redeem` | GET | 顾客领取页面（输入领取码 + 可选订单号） |
| `/redeem` | POST | 验证领取码，成功返回短期下载链接（JSON 或页面） |
| `/download/<token>` | GET | 下载文件（令牌 30 分钟有效、最多 3 次） |
| `/admin/redeem` | GET | 管理页面（页面内输入密钥，不出现在网址里） |
| `/admin/redeem/codes/batch` | POST | 批量生成领取码 `{count, product, expires_days, order_no}`，单次上限 500 |
| `/admin/redeem/codes` | GET | 领取码列表（含状态：可使用/已使用/已过期/已禁用） |
| `/admin/redeem/codes/<code>/toggle` | POST | 启用/禁用领取码 |
| `/admin/redeem/export.csv` | GET | 导出全部领取码与兑换记录（CSV） |
| `/admin/redeem/logs` | GET | 最近 200 条兑换尝试日志 |

管理接口全部要求请求头 `X-Admin-Key: <ADMIN_KEY>`。

## 业务规则

- 领取码格式：`ORCN-XXXXXX-XXXXXX`（避开易混淆字符），每个码只能成功兑换一次（数据库原子更新防并发重复领取）。
- 可设有效期天数（不设 = 不过期），可随时禁用/启用。
- 兑换成功记录：兑换时间、顾客 IP、订单号、商品名；失败尝试同样记日志。
- 防刷：同一 IP 10 分钟内失败 10 次后限流（429）。
- 下载令牌随机生成、仅存哈希，30 分钟过期，最多下载 3 次（防中断重下）。

## 安全注意事项

- 领取码明文保存在数据库中（商家需导出发卡），请确保数据库文件与 `.env` 不在 Web 可访问目录内，并做好服务器备份。
- `GITHUB_TOKEN` 若使用，请用最小权限（仅该私有仓库的只读权限），且只放在服务器 `.env`，不要写进代码或仓库。
- 管理页面与接口建议只通过 HTTPS 访问；上线前请确认站点已启用 HTTPS。
- 大文件经服务器带宽下载：184MB 文件在 3Mbps 带宽下约需 9 分钟，属正常现象；可考虑把文件放到对象存储再改下载源。

## 测试

```
python -m unittest test_redeem -v
```

覆盖：管理鉴权、批量生成格式、兑换→下载字节一致、二次兑换拒绝、不存在/过期/禁用、下载次数与令牌过期、CSV 导出与日志。
