# 第三方组件许可证说明

OpenRefine 本体采用 BSD-3-Clause 许可证（见 `LICENSE.txt`）。Windows 成品包中还捆绑了若干第三方开源组件（前端库、Java 依赖、内嵌 JRE 等），它们各自的许可证文件随官方包一同发布在本包内，未做任何修改：

- `openrefine-3.10.1/licenses/`：前端与通用组件的许可证文件（共 20 个，清单见下）。
- `openrefine-3.10.1/licenses.xml`：上游生成的依赖许可证汇总清单。
- `openrefine-3.10.1/webapp/extensions/database/licenses/jdbc-client.LICENSE.txt`：数据库扩展的许可证。
- `openrefine-3.10.1/server/target/jre/legal/`：内嵌 Java 运行时各模块的 LICENSE 与 ADDITIONAL_LICENSE_INFO，及 `server/target/jre/NOTICE`。

## licenses/ 目录文件清单（20 个）

1. `jquery.i18n.LICENSE.txt`
2. `simile-ajax.2.3.0.LICENSE.txt`
3. `jquery.LICENSE.txt`
4. `datejs.LICENSE.txt`
5. `jquery_ui.LICENSE.txt`
6. `jquery.eventstack.LICENSE.txt`
7. `freebase_suggest.LICENSE.txt`
8. `imgareaselect.LICENSE.txt`
9. `chrome_frame.LICENSE.txt`
10. `apache-2.0 - license-2.0.txt`
11. `eclipse public license - version 1.0 - epl-v10.html`
12. `mit - mit.html`
13. `apache software license - version 2.0 - license-2.0.txt`
14. `apache license, version 2.0 - license-2.0.txt`
15. `bsd-3-clause - license.txt`
16. `the mit license - mit-license.html`
17. `eclipse public license - version 2.0 - epl-2.0.html`
18. `mozilla public license, version 2.0 - index.txt`
19. `cddl + gplv2 with classpath exception - cddl+gpl-1.1.txt`
20. `new bsd license - bsd-license.html`

上述文件均为上游官方包内原样文件；再分发本包时请勿删除或改动这些许可证文件。各组件的版权归其各自作者所有，本包不对第三方组件做任何背书声明。
