# 更新记录 / Changes

## 桌面托盘与连接体验 / Desktop tray and connection updates

- 新增桌面窗口和托盘入口，复用现有网页，保留独立浏览器模式。
- 关闭窗口时保留页面，恢复时保留未完成表单；退出桌面界面不停止隧道。
- 状态请求串行执行，隐藏时暂停界面轮询；映射列表按行更新，操作期间阻止重复提交。
- 公开版桌面入口支持 conda、PATH 和显式 Python 路径，不使用开发机固定目录。
- 同步协作 HTTPS 传输的本机代理回退及临时连接故障处理，保留证书和服务身份校验。
- 更新中英文安装、启停、依赖和测试说明。仓库继续只包含项目源码、示例配置和文档。

- Added a desktop tray window sharing the browser UI, with browser mode still available.
- Preserved the page and unsaved forms when hiding or restoring the desktop. Exiting the desktop leaves the tunnel backend running.
- Serialized status requests, paused hidden-page polling and updated existing rows. Pending operations prevent duplicate submissions.
- Made desktop Python discovery portable across conda, PATH and an explicitly selected interpreter.
- Included loopback proxy fallback for coordination transport failures while retaining certificate and service authentication.
- Updated Chinese and English setup, lifecycle, dependency and test documentation. Private configuration, runtime data and third-party executables remain excluded.
