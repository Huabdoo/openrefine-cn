# GREL 常用配方（复制粘贴即可用）

用法：在列下拉菜单 →「Edit cells」→「Transform」里粘贴表达式，点 OK。`value` 代表当前单元格内容。先在预览里看效果再确认。

## 文本清理

| 目的 | 表达式 |
| --- | --- |
| 去掉首尾空格 | `value.trim()` |
| 去掉所有空格 | `value.replace(" ", "")` |
| 转大写 | `value.toUppercase()` |
| 转小写 | `value.toLowercase()` |
| 首字母大写 | `value.toTitlecase()` |
| 替换某个词 | `value.replace("有限公司", "公司")` |
| 删掉某个后缀 | `value.replace(/市$/, "")` |
| 只保留数字 | `value.replace(/[^0-9]/, "")` |
| 只保留中文 | `value.replace(/[^\u4e00-\u9fa5]/, "")` |
| 全角转半角（数字字母） | `value.replace("０","0").replace("１","1").replace("２","2")`（按需增删） |
| 空值填默认值 | `if(isBlank(value), "无", value)` |

## 拆分与拼接

| 目的 | 表达式 |
| --- | --- |
| 按 `-` 拆开取第一段 | `value.split("-")[0]` |
| 按 `-` 拆开取最后一段 | `value.split("-")[-1]` |
| 取前 3 个字符 | `value[0,3]` |
| 取最后 4 位（手机号尾号） | `value[-4:]` |
| 拼接两列（在新列里用） | `cells["姓"].value + cells["名"].value` |
| 拼接并加分隔符 | `cells["城市"].value + "-" + cells["区县"].value` |

## 数字处理

| 目的 | 表达式 |
| --- | --- |
| 文本转数字 | `value.toNumber()` |
| 去掉千分位逗号后转数字 | `value.replace(",", "").toNumber()` |
| 保留两位小数 | `value.toNumber().toString("%.2f")` |
| 金额加税（×1.13） | `(value.toNumber() * 1.13).toString("%.2f")` |

## 日期处理

| 目的 | 表达式 |
| --- | --- |
| 中文日期转标准格式 | `value.replace("年","-").replace("月","-").replace("日","")` |
| 统一成 yyyy-MM-dd | `value.toDate("yyyy-M-d").toString("yyyy-MM-dd")` |
| 斜杠日期统一 | `value.toDate("yyyy/M/d").toString("yyyy-MM-dd")` |
| 只取年份 | `value.toDate("yyyy-MM-dd").year()` |
| 只取年月 | `value.toDate("yyyy-MM-dd").toString("yyyy-MM")` |

## 条件判断

| 目的 | 表达式 |
| --- | --- |
| 含某词则标“是” | `if(value.contains("VIP"), "是", "否")` |
| 手机号长度校验 | `if(value.length() == 11, "正常", "异常")` |
| 金额分档 | `if(value.toNumber() >= 10000, "大额", "普通")` |
| 多条件（嵌套） | `if(value == "北京", "华北", if(value == "上海", "华东", "其他"))` |

## 小提醒

- 正则表达式写在 `/.../` 之间，如 `/[^0-9]/` 表示“非数字字符”。
- 表达式报错时，先检查引号是否为英文半角引号、括号是否配对。
- 改错不用怕：左侧 Undo 面板可逐步撤销。
