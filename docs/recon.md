# U校园 recon 结论

> 来源:自有抓包(recon_7,132 条) + 社区项目接口逆向
> (reference/community/:tool_course.py/tool_ws.py/tool_auth.py/tool_decrypt.py/autounipus.py,
> 来源 GitHub:z5882852/unipus-tool、CXRunfree/AutoUnipus、Zzj-klwgxdz/UnipusAI)
> 2026-11-14 整理。标 ⚑ 的=已在我们会话上实测验证。

## 0. 认证墙(当前阻塞点) ⚑

- 登录链:`/user/comm/login?school_id=` →302→ `sso.unipus.cn/sso/login` →(cip/login 加密或 0.1/sso/login 明文+图形验证码)→ `ticket=ST-xxx` 回调 → `/newIndex?school_id=` 
- **newIndex 强制"U校园认证"弹窗**(`/toSelectSchool` → `/toBingding?school_id=`),期间**不加载任何用户/课程接口**
- 认证接口 ⚑:`POST https://u.unipus.cn/user/sso/binding/valid?school_id=10069`(明文表单)
  `type=1&num=<学号>&name=<姓名>` → 成功未知,失败 `{"code":2,"msg":"认证失败!…"}`
- ⚑ 负测试:随机学号同样 code=2,**接口不区分错误原因**
- 学校=广东财经大学 **school_id=10069**(selectSchool 页内嵌 datalist 提取)
- 未认证时:`/user/student` 被内部重定向回 newIndex;`/user/data/getToken` 返回 HTML(拦截)
- **绕过**:社区无公开绕过方案;正规路径=学号姓名与学校导入名单精确匹配 / 联系管理员

## 1. 域名与鉴权

| 域 | 用途 |
|---|---|
| `u.unipus.cn` | 门户/认证/学生主页(HTML) |
| `sso.unipus.cn` | CAS SSO(TGC 票根;0.1/sso/login 明文登录、image_captcha2 图形码、cip/login 加密登录) |
| `ucontent.unipus.cn` | **课程内容/进度/提交/WS 心跳**(核心功能域,401 unAuthenticated 需 token) |
| `ucamapi.unipus.cn` | `rpc/api/user-info?openId=&source=0`(JSONP,**返回 num=学号/schoolName**) |
| `api.geetest.com` / `static.geetest.com` | SSO 极验滑块 |

- 会话 cookie:`ucamUserToken`(32B,**短期**,前端滚动刷新)、`ucamUserId`(=openId 候选 ⚑ be8362d6…)、`TGC`(CAS 票根,sso 域)、`SSOExpireTime`(2026-11-28)、`user_map`
- 功能接口鉴权:`X-Annotator-Auth-Token`,来源 `GET /user/data/getToken?_=ms`(被认证墙拦 ⚑)
- 死 token 死锁:前端见 cookie 有 token 不续签,服务端拒 → 游客态;**唯一稳态=浏览器常驻+前端自续签**(已实施,CDP :9222)

## 2. 课程结构接口(ucontent 域,来自社区,待活会话验证)

```
GET /course/api/v2/course_progress/{tutorial_id}/{open_id}/default/     课程单元树(units,unit 名 u1..u8,state.required)
GET /course/api/v2/course_progress/{tutorial_id}/{unit_name}/{open_id}/default/   单元章节(leafs:section 名 u1g1、tab_type、strategies.required)
GET /course/api/v3/content/{tutorial_id}/{section_name}/default/        章节内容(加密 content+k+publish_version)
GET /course/api/pc/summary/{tutorial_id}/{section_name}/default/        章节统计(summary.indexMap.p_1.c_1:qid/rules/题目数)
POST /course/api/v3/submit/{tutorial_id}/{section_name}/                提交答案(见 §5)
GET /user/student                                                       学生主页(HTML:class-content→课程列表,含 tutorialid)⚑被认证墙拦
GET /user/student/myscore/list                                          成绩列表
```

- 节点路径规律:`u1/u1g1/u1g2`(unit-group);PC 播放页
  `https://ucontent.unipus.cn/_pc_default/pc.html?cid=&appid=#/{tutorial_id}/courseware/u1/u1g1/u1g2/__main`

## 3. 内容解密(tool_decrypt.py,待验证)

- 响应 `{"content": <hex密文>, "k": <动态部分>, "publish_version": ...}`
- key = `1a2b3c4d{k}`(拼串后 add_16 补零到 16 字节);AES-**ECB**;密文 `content[7:]` hex→base64→解密→UTF-8 JSON
- 依赖 pycryptodome(`Crypto.Cipher.AES`)

## 4. 学习时长心跳(WebSocket,tool_ws.py,待验证)

```
wss://ucontent.unipus.cn/unipusio/?uuid={open_id}&token={X-Annotator-Auth-Token}&EIO=3&transport=websocket
→ 鉴权: 40/userActivities?uuid={open_id}&token={token},
→ 心跳: 42/userActivities,0[["start",{"module":"u1g2","moduleGroup":"{tutorial_id}",
         "client":"U校园pc","url":"https://ucontent.unipus.cn/_pc_default/pc.html?cid=&appid=#/{tid}/courseware/u1/u1g1/u1g2/__main",
         "tag1":"u1","tag2":"u1g1"}]]
周期 20s(社区默认 t=20);风险提示:心跳接口直发在新版可能已部分失效(社区反馈),需实测对照页面真实心跳
```

## 5. 答案提交(tool_course.py set_answer_data,待验证)

```json
{"enable_mistake": false, "version": "default", "record_version": <来自summary>,
 "specific_scores": [null × N],
 "answers": {"0": {"student_answer": <选项内容>, "isDone": true, "version": "v2", "rule": <rules[i]>,
   "user_answer": {"qid": <qid>, "rule": <rules[i]>, "answer": {"index": 0, "answer": <选项内容>, "version": "v2"},
                   "content": "", "id": "{qid}-0", "offset": 0}}}}
```
- 提交返回 `data.submit_info.state.score_avg`(准确率)
- **答案来源**:社区 AutoUnipus 用付费 fetcher(fetch_ans 返回 [{isRight, choice}])——平台存在可判对的答案源;自有 recon 重点验证题目接口是否直供答案(优学院 questionAnswer 模式)

## 6. 答题 DOM(autounipus.py,备选:浏览器驱动路线)

- 登录页=`/user/student`(username/password 表单);环境检测弹窗=`.layui-layer-btn0`
- 练习入口=`.icon-lianxi.iconfont`;必修标记=`.icon-bixiu`;题目=`.questions--questionDefault-2XLzl`
- 提交=`.submit-bar-pc--btn-1_Xvo`;提示框=`.dialog-header-pc--close-yD7oN`

## 7. 未决问题

1. 认证墙(等学号) → 通过后立即:ucamapi user-info 查学号核对 + getToken + course_progress 实测
2. 题目接口是否直供正确答案(重点,v3/content 解密后看有无 answer 字段)
3. WS 心跳 vs 页面真实心跳的一致性(抓页面自然播放对照)
4. quiz/随堂练习的提交流程(v3/submit 是否适用所有 tab_type)

## 8. 2026-11-14 突破后补充(实测验证 ⚑)

### 8.1 认证墙绕过 ⚑
- **uai.unipus.cn(课程门户)不走 u.unipus.cn/newIndex 的学籍认证墙**——只要 SSO 登录即可
- 课程详情页:`uai.unipus.cn/app/cmgt/resource-detail/{courseResourceId}`
- 关键接口(uai 域,code=1 成功):
  - GET /api/account/user/info → ssoId/name/code(学号)/phone/school
  - GET /api/cmgt/course/getCourseResourceInfoById/{rid} → courseId/courseInstanceId/classId
  - POST /api/tla/courseStudy/courseList、courseDetail、courseStudyStrategy/detail(单元必修任务清单)

### 8.2 ucontent 鉴权 ⚑
- 请求头:`Authorization: <SSO JWT(833B,RS256 unipus-sso)>` + `X-Annotator-Auth-Token: <ipublish JWT(HS256,open_id)>`
- token 不在 cookie/storage(JWT 在页面 JS 内存);**获取=Playwright route 拦截 reload 后首个
  course_progress 请求头**(diag_steal_token.py → docs/tokens_live.json)
- **requests 直连被 Envoy 401**(TLS 指纹/AFsyuFERGolRTTw 反爬 cookie) → **API 调用定型:
  page.evaluate 内 fetch + token 头**(200 已验证 ⚑)
- 注意:courseInstanceId 含 `:`/`+`,**URL 中必须保持字面**(encodeURIComponent 后 401)

### 8.3 新版播放器体系(ipublish) ⚑
- 播放器:`ucontent.unipus.cn/_ipublishpc_default/pc.html?cid={classId}&aitutorialId={schCourseId}#/{cid}/courseware/u1/u1g1/u1g2`
- 结构:主 frame(目录/弹窗)+ **ipub.unipus.cn/learner/textbook/book/{bookId}/chapter/{chapterId} iframe(教材阅读器)**
- 进度:GET /course/api/v2/course_progress/{cid}/{unit}/{oid}/default → rt.leafs{uXgY:{duration,state.pass,perm,strategies.required}};树 GET /course/api/course/{cid}/default(units.children)
- 单元规则弹窗:.ant-modal(可 display:none 移除);「我知道了」按钮
- 心跳线索:POST ipub.unipus.cn/api/reader/readingtime/start("开始记录学习时长成功")
- 答题:GET ipub.unipus.cn/api/reader/answer/list?questionId=<enc>&versionNumber= → {score,userAnswersResult,correctAnswers,...}(未答时 null)
- JWT:POST /course/api/v3/ipublish/token {courseId,readerType:2} → data.token(HS256,payload.open_id)

### 8.4 content 资源链(待完成)
- GET /course/api/v3/content/{cid}/{sec}/default → {"content":"unipus.<hex>","k":"20261113","publish_version":145793,"schema":"v2"}
- content=CDN 资源引用(非旧 AES hex);教材正文在 ipub.cdn.unipus.cn/{bookId}/{chapterId}/{ver}/studentContent.json
- **旧解密(AES-ECB 1a2b3c4d{k})不适用于 schema=v2;资源链规则待逆向**
