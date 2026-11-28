# 纸雕灯罩双桌课堂

教师从备课模板载入固定纸样，发布试剪带课卡，再把实剪动作发给甲、乙两桌。两桌从浏览器领取并提交，教师按原号核实，结清后签存一张课后图。下一班可以用图号查原剪痕、连通情况和收据。桌端首次实剪事务代替实体剪具，提交成功即算剪断纸桥。

## 运行

使用 Python 3.11 标准库。完整回归和示例如下。

```text
python3 -B check_project.py
python3 -B -m tests.scenarios
```

完整回归使用仓库的 `tests/test_*.py`。演示用临时 SQLite 库和本机 HTTP 走完真实课堂，输出经过核对的待查裁决、实剪收据和课后图。程序退出后清理临时目录。

## 开一节课

所有教师命令用 `python3 -B -m teacher.workbench` 启动。通过全局参数 `--db` 指定 SQLite 文件，默认使用当前目录的 `classroom.sqlite3`。`init` 可重复执行，并保留已有资料、领用、结果和图。初始化后纸样仍需显式载入。

```text
python3 -B -m teacher.workbench --db classroom.sqlite3 load samples/lantern.json
python3 -B -m teacher.workbench --db classroom.sqlite3 bind lesson lantern
```

在项目目录准备 `steps.json`。每项提供工序名称 `label` 和有序候选桥号数组 `bridges`。下面这张卡预演从单剪到失连的对照。

```json
[
  {"label": "试剪甲桥", "bridges": ["x"]},
  {"label": "对照两桥同剪", "bridges": ["y"]},
  {"label": "修去外缘", "bridges": ["z"]}
]
```

发布卡，在一个终端启动网页服务，再从另一终端运行发单命令。

```text
python3 -B -m teacher.workbench --db classroom.sqlite3 brief lesson lantern steps.json
python3 -B -m teacher.workbench --db classroom.sqlite3 serve --port 8000
```

```text
python3 -B -m teacher.workbench --db classroom.sqlite3 offer lesson A x
```

在服务打印的本机地址后打开发单 JSON 的 `desk_url`。页面有实剪和放弃两个按钮。保留在浏览器里的动作按原号提交，旧页可以复领同号的既成结果。在初次发单的空库中，x 的原动作号是 1。点击确认实剪后按输出的原号核实，再让 B 桌领取 z。B 桌提交后可以签图。

```text
python3 -B -m teacher.workbench --db classroom.sqlite3 reconcile lesson A 1
python3 -B -m teacher.workbench --db classroom.sqlite3 offer lesson B z
python3 -B -m teacher.workbench --db classroom.sqlite3 finish lesson first
python3 -B -m teacher.workbench --db classroom.sqlite3 read-review first
```

## 接口与结果

- `load FILE` 读取 UTF-8 JSON。见 `samples/lantern.json`。`nodes` 为整数标识数组，`frame` 为外框节点，`centers` 从花心名称映射到节点，`bridges` 各有独立 `id` 和两个已登记的 `ends`。同号等价纸样可重取，节点、桥次序与单桥端点顺序不影响等价。端点错误、花心失连或同号异内容会拒绝载入。
- `bind CLASSROOM SHEET` 固定课堂和纸样。`brief CLASSROOM SHEET FILE` 全卡核对工序并发布，未知剪线使请求失败。课堂开放时可发布完整的新卡。网页 `GET /brief?classroom=lesson` 读取已发布卡。预演允许展示失连，发单按课堂实际剪痕和未结原单独立核定。
- `offer CLASSROOM DESK BRIDGE` 按 A 或 B 桌发单。`offered` 给出固定原单及其地址。`pending` 表示待查原动作影响资格。`blocked` 表示课堂未开剪、已封班、纸桥已剪或已知支撑不足。两种拒绝均无新原单。已发未领也占用可能剪切范围。同一桥待查时不另发。
- `GET /desk?classroom=lesson&desk=A&action=1` 领取并显示纸桥原单。对应 `POST /desk` 使用同一地址与原生表单字段 `classroom`、`desk`、`action`、`choice`，选择为 `cut` 或 `decline`。表单字段和地址必须一致。未领用无法首次提交。实剪与放弃只会有一个持久终局，复领和重投显示原结局。错桌、未知原号或缺失网页返回 404，表单或参数错误返回 400。
- `reconcile CLASSROOM DESK ACTION` 凭原号核实实剪原收据或稳定的放弃结局。缺少可信终局时返回 `pending`。默认读取同库桌端记录。也可在命令前传 `--desk-url http://127.0.0.1:8000`，按原号通过 `GET /desk/outcome` 核实本机桌端的 JSON 回报。该查询不会领取或提交动作。
- `finish CLASSROOM REVIEW` 核实已发原单，再核对签存时的完整原单集合。有待查时返回原号清单，可用原图号重试。签图和封班一起生效。`read-review REVIEW` 或 `GET /review?id=first` 可重领固定图。图号不可覆盖，同一课堂的签图请求用原图号重试可重领。
- 教师命令的业务输出为 JSON。`pending`、`blocked` 和 `error` 返回退出码 2，成功返回 0。信息校验失败不产生新原单、发布卡或最终图。

## 如何核对支撑

x、y 分别连接外框 0 与莲心所在的节点 1，z 只连接外框和无花心的节点 2。排除任意一条并联桥，仍可沿另一条到莲心。两条都排除才失连。系统按独立桥号删边，从外框查找可达节点，逐一报告具名花心。空删边保留原连接。预演按工序累积，课后图按实际剪线记账，桥按桥号、收据按原动作号排列。

甲桌的 x 待查时，乙桌可以剪 z。乙桌的 y 需等到能确认 x 已放弃且此后无法首次剪断。若核实 x 已实剪，y 无法办理。最终图列出每条纸桥的端点和剪痕，实剪才有原收据出处。
