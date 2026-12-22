# 本次更新验证 / Update validation

在独立的公开版源码副本上执行，使用 Windows PowerShell 5.1、conda Python 3.13 和 PySide6 6.9.2。测试数据、监听端口和临时配置与实际部署分开。

| 测试范围 | 结果 |
| --- | --- |
| 协作客户端、登记服务与迁移脚本 | 43 项通过 |
| 协作传输回退与证书校验行为 | 6 项通过 |
| 桌面页面、表单、请求和窗口恢复 | 4 项通过 |
| 使用用户权限控制的命名管道唤回 | 1 项因测试沙箱权限限制跳过 |

协作测试使用临时 Caddy、FRPC 和本机模拟网站，验证真实 HTTPS 请求、HTTP/WebSocket 路由、地址争用、过期释放、迁移恢复及配置保留。所需第三方程序只用于本机验证，不提交到仓库。

桌面测试验证关闭窗口后保留表单、恢复时不重载页面或重新发布、串行状态请求、列表行保留、子域名前缀保存、重复提交保护与 HTTPS 后端配置编辑。

系统托盘和重复启动唤回需要在普通 Windows 桌面会话中继续验收。此记录不代表已在任意云服务器部署，也不替代各部署自己的 DNS、证书和公网连通性检查。

## English

The sanitized source checkout was tested independently using Windows PowerShell 5.1, conda Python 3.13 and PySide6 6.9.2.

- 43 coordination, client and migration tests passed.
- 6 transport-fallback and certificate-validation tests passed.
- 4 desktop tests passed. The user-scoped named-pipe test was skipped because the test sandbox denies its creation.
- Real Caddy/FRPC processes were used with temporary files and loopback websites. Their executables are excluded from the repository.

Desktop checks cover preserved drafts, restore without page reload or republishing, serialized polling, retained list rows, subdomain prefixes, duplicate-submit prevention and existing HTTPS settings. Native tray activation still requires a normal Windows desktop session. Cloud deployment and public reachability are outside these local checks.
