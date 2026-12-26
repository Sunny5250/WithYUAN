# WithYUAN 数据同步

## 更新线上网站

在 [发布工作流](https://github.com/Sunny5250/WithYUAN/actions/workflows/deploy.yml) 选择 **Run workflow**，使用 `main` 分支运行。仓库维护者可以随时发起这项操作。推送到 `main` 也会立即采集并发布。

网页上的「检查更新」会读取最新的公开数据文件。浏览器处于前台时每 5 分钟检查一次，回到页面时也会检查，间隔至少 1 分钟。填写表单、查看详情或展开动态时会暂停后台检查。超过 45 分钟未同步时，时间旁会出现橙色圆点。

## 自动同步与补跑

- `deploy.yml` 在每小时第 13 和 43 分钟请求同步。定时任务以线上文件的 `sync.synced_at` 为准，25 分钟内有成功记录便跳过。时间按北京时间计算。
- `clock.yml` 用 GitHub 环境的等待计时器补跑。每次推送到 `main` 启动一批 24 轮串行检查。每隔 6 小时申请接续一批，同时只运行一批。新版本会替换旧版本的补跑任务。正常发布独立运行。
- 仓库设置中的 [sync-interval 环境](https://github.com/Sunny5250/WithYUAN/settings/environments) 需设置 **Wait timer** 为 **28 分钟**。这段等待发生在分配执行机器之前。GitHub Actions 里显示 **Waiting** 属于正常状态。迁移仓库时须重新配置环境，调整 `clock.yml` 中的仓库名以及站点地址。
- 如果所有来源都没有取回数据，构建会失败并保留线上版本。部分来源失败时仍会发布，在采集步骤的日志里可查看成功来源数和返回记录数。小红书浏览器同步仍由本机按需执行。

## 排查延迟

先看[公开数据](https://sunny5250.github.io/WithYUAN/data/site-data.json)中的 `sync.synced_at`，再看[工作流记录](https://github.com/Sunny5250/WithYUAN/actions)。日志中出现 `Sync is current` 表示这次检查跳过了重复采集。若没有等待中的补跑任务，可在[补跑工作流](https://github.com/Sunny5250/WithYUAN/actions/workflows/clock.yml)手动启动一批。GitHub 服务中断或持续排队仍可能造成延迟。
