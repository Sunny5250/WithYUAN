# WithYUAN 数据同步

## 更新线上网站

在 [发布工作流](https://github.com/Sunny5250/WithYUAN/actions/workflows/deploy.yml) 选择 **Run workflow**，使用 `main` 分支运行。仓库维护者可以随时发起这项操作。推送到 `main` 也会立即采集并发布。

网页上的「检查更新」会读取最新的公开数据文件。浏览器处于前台时每 5 分钟检查一次，回到页面时也会检查，间隔至少 1 分钟。填写表单、查看详情或展开动态时会暂停后台检查。超过 45 分钟未同步时，时间旁会出现橙色圆点。

## 自动同步与补跑

- `deploy.yml` 在每小时第 13 和 43 分钟请求同步。定时任务以线上文件的 `sync.synced_at` 为准，25 分钟内有成功记录便跳过。时间按北京时间计算。
- `clock.yml` 用 GitHub 环境的等待计时器补跑。每次推送到 `main` 启动一批 24 轮串行检查。每隔 6 小时申请接续一批，同时只运行一批。新版本会替换旧版本的补跑任务。正常发布独立运行。
- 仓库设置中的 [sync-interval 环境](https://github.com/Sunny5250/WithYUAN/settings/environments) 需设置 **Wait timer** 为 **28 分钟**。这段等待发生在分配执行机器之前。GitHub Actions 里显示 **Waiting** 属于正常状态。迁移仓库时须重新配置环境，调整 `clock.yml` 中的仓库名以及站点地址。
- 如果所有来源都没有取回数据，构建会失败并保留线上版本。部分来源失败时仍会发布，在采集步骤的日志里可查看成功来源数和返回记录数。小红书浏览器同步仍由本机按需执行。

## 作品与日程变化

十个勤天只采集团体来源。原成员名单用于识别历史记录和排除个人动态。旧关注会合并到团体，原先收藏过的成员日程从 `docs/data/previous-events.json` 读取已公开的摘要，仅在「我的收藏」展示。旧的 `group-sgqt` 订阅和 `sgqt` 订阅内容一致。

网易云按艺人 ID 和署名核对作品。请求失败时会尝试对应的 Apple Music 发行目录。公开数据里，`fallback` 表示已切换到备用来源，`cached` 表示保留已核验的作品目录。缓存不会计入成功采集。日程变化按稳定标识对比两次发布，保留最近 14 天的记录。只有明确的取消信息才会标为取消。

## 日历订阅

在[日历](https://sunny5250.github.io/WithYUAN/#calendar)选择「订阅日历」，按艺人或组合选择全部日程或仅票务，再选择提前提醒时间。打开日历应用或复制链接订阅，更新频率由日历应用决定。下载文件只导入一次。

每次构建都会重新生成 `docs/calendars/`。订阅只包含公开日程，个人收藏和手动添加的日程保留在本机。未公布具体时间的日程按全天展示。网页上的关注、收藏、已读和隐藏记录按浏览器保存。

## 关注、追演和回顾

在艺人主页打开「关注偏好」，可以选择想看的内容和添加日历时默认的提醒时间。现有日历订阅沿用订阅时选择的提醒时间。首页「每日速览」根据上次访问时的同步记录展示变化。新增频道及票务状态的判断方式见[公开来源和行程判断](data-sources.md)。

从演出详情选择「加入追演」，也可以在[追演计划](https://sunny5250.github.io/WithYUAN/#plan)手动添加。票夹、关注偏好和追演记录只保存在当前浏览器。清除站点数据会移除这些记录。[年度回顾](https://sunny5250.github.io/WithYUAN/#year)按「已参加」统计。回顾卡在浏览器中生成，只分享汇总数字。

## 构建与发布检查

React 和 Glisse 组件位于 `frontend/`。修改这些组件或依赖后，用 `pnpm install --frozen-lockfile` 和 `pnpm run build` 更新 `static/glass.js` 与 `static/libraries.txt`，提交源文件和生成文件。日常同步直接使用打包好的代码。

导出先生成首屏 `current.json`，内含近期、未来日程和按艺人均衡选取的 96 条动态。网页空闲时再请求 `history.json`。两份数据的批次不一致时，网页尝试读取同一时间的完整快照。完整文件 `site-data.json` 继续用于发布间回填和手动刷新。

推送到 main 后运行 `python3 -m unittest discover` 和 `node --test tests/*.test.js`。每次发布前还会检查脚本语法并运行 `python3 verify_site.py docs`，核对资源、分片、团体名单、公开数据字段和日历 UID。校验失败时保留上次已发布的版本。

## 排查延迟

先看[公开数据](https://sunny5250.github.io/WithYUAN/data/site-data.json)中的 `sync.synced_at`，再看[工作流记录](https://github.com/Sunny5250/WithYUAN/actions)。日志中出现 `Sync is current` 表示这次检查跳过了重复采集。若没有等待中的补跑任务，可在[补跑工作流](https://github.com/Sunny5250/WithYUAN/actions/workflows/clock.yml)手动启动一批。GitHub 服务中断或持续排队仍可能造成延迟。
