# 荣耀驾校介绍站

荣耀驾校（HONOUR DRIVING SCHOOL）的报名介绍页。页面说明驾校费用、国家考试费、训练学时、拿证奖励和服务保障，并可以预约到校咨询。数据存在本机 SQLite 里。

只使用 Python 3 标准库，没有第三方包。

## 运行

在项目目录执行：

```bash
python3 server.py
```

浏览器打开 <http://127.0.0.1:8741/> 。

静态预览（只有介绍、费用和实拍，不能预约）：<https://3338323533.github.io/rongyao-driving-school/>

仓库：<https://github.com/3338323533/rongyao-driving-school>

- 首页：<http://127.0.0.1:8741/>
- 预约查询：<http://127.0.0.1:8741/query.html>
- 管理后台：<http://127.0.0.1:8741/admin.html>

可选：把 `.env.example` 复制为 `.env` 后再改端口或密码。`.env` 不要提交。

```bash
cp .env.example .env
```

预约日期和营业状态按北京时间计算。

## 管理后台

未设置 `ADMIN_PASSWORD` 时，使用本地演示密码：

```text
change-me-before-deploy
```

这个密码只适合在自己的电脑上演示。公开部署之前必须换成新密码，可以写进 `.env`：

```text
ADMIN_PASSWORD=换成你自己的长密码
```

后台可以做两件事：

- 查看、筛选咨询预约，并修改状态。每日名额默认 20 人，填 0 表示不限制。已取消的预约不占名额。
- 修改驾校名称、英文名、地址、电话、微信 / 企业微信和营业时间。

费用、学时、奖励和退费标准写在首页里，后台不能改，避免数字被误改。

## 还没填的联系方式

电话、微信和企业微信目前是「待补充」。不要在公开页面上猜测号码或链接。确定之后，登录管理后台，在「驾校信息」里修改，首页会跟着更新。

当前已写入的信息：

- 名称：荣耀驾校
- 英文名：HONOUR DRIVING SCHOOL
- 地址：江西省九江市永修县恒丰企业集团·荣耀驾校
- 营业时间：待补充。若在后台填成 `08:30–17:30` 这种格式，首页会显示是否在营业时间内。

## 实拍图片

把驾校照片放到 `assets/photos/`，文件名需要是：

- `01-fleet-lot.jpg` 训练车停放区
- `02-reception-logo.jpg` 接待前台
- `03-indoor-briefing.jpg` 室内讲解
- `04-culture-wall.jpg` 文化墙
- `05-coach-fleet.jpg` 教练与训练车
- `06-simulators.jpg` 室内驾驶模拟器
- `07-fleet-line.jpg` 训练场车辆列队（仓库里的这张已裁掉下沿相机水印）
- `08-gate.jpg` 校门
- `09-reception-hall.jpg` 接待大厅

图片缺失时，对应位置会显示色块和文字，不影响预约和费用说明。

## 数据

SQLite 文件在 `data/school.sqlite`，已加入 `.gitignore`。删除这个文件后重新运行，会按当前默认校名和地址重新建库。
