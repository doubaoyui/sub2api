# Apple / Xcode 本地 OAuth 模拟

日期：2026-12-05。实验目录独立于插件生产代码，不修改已构建的 0.2.143 安装包。

**最新结论：Apple OAuth/Team 授权成功；根据用户提供的 Mac 地址，`GET https://api.chatgpt.com/v1/models` 已返回 200。结合 Anvil 路径还原，`POST https://api.chatgpt.com/v1/sessions/responses` 已完成真实短推理：Apple GPT-4.1 mini 返回 `APPLE_PROBE_OK`，收到 `session.response.done` 且 choice 状态 completed。同域名标准 `/v1/responses` 返回 404。原生压缩、密文、写缓存仍未验证；本次完整流未观察到 usage。下方早期失败和“尚未测试”表述为当时记录，以文末新结果为准。**

## 已执行

- 通过本机代理 127.0.0.1:7897 读取 `https://auth.openai.com/.well-known/openid-configuration`，返回 HTTP 200。
- 元数据返回 issuer `https://auth.openai.com`、authorization endpoint `/api/accounts/authorize`、token endpoint `/api/accounts/oauth/token`，支持 PKCE S256。该公开列表没有列出 `apple.v1.request`；不能据此推断它不受支持。
- 按用户提供的 Apple 授权参数保留客户端 `app_M0w6toBhiL3u1tcDWuhPjp3n`、`apple.v1.request openid offline_access` 以及 `apple-chatgpt://authorize/callback`，重新生成独立 state 和 PKCE verifier/challenge。没有复用来自 Xcode 的原始授权事务。
- 用内置浏览器打开本地生成的 `/oauth/authorize` 请求，成功到达 `https://auth.openai.com/start`，页面显示“在通过 Apple 使用 ChatGPT 时你的数据情况”。点击登录后进入 `/log-in`，可输入电子邮件地址。
- 仅在这个授权标签页启用 CDP Network 事件观察，准备核对后续跳转；没有读取其他标签页的 Cookie，没有修改页面脚本、系统代理、TLS 校验或系统自定义协议处理器。

## 当前状态及边界

首次事务在用户登录后进入 `/workspace`，页面返回 `invalid_state`（登录会话已失效）。当时本地事务约 281 秒；网络事件缓冲发生截断，缺少失败之前的完整跳转，不能把原因确定为超时、账户资格、Apple 平台限制或 PKCE 不支持。

已重新生成独立事务并进入 Apple 对应 `/start`，再点击登录进入 `/log-in`。当前页面仍要求输入邮箱，没有可直接复用的已登录会话。后续应登录到工作区选择页先暂停，按服务端实际返回继续，不能手工跳转 `/workspace` 或复用失败事务。

前三次检查时尚未获得授权码或 token。第四次已取得 token 并完成 ID token 校验，详见文末。刷新、推理入口、usage、写缓存、agent_message 或 compaction_trigger 均未验证。

已证明当前 Windows 环境可以发起这条 Apple 授权请求并进入对应登录页面，不能将此等同于完整 OAuth 或推理验证成功，也未证明服务端在后续阶段不需要其他应用／设备凭证。

本地事务保存在本目录 `private/`，已加入本目录忽略规则；公共授权地址保存在 `authorization-url.txt`。`create_authorization.py` 只创建事务，不发请求、不登录、不兑换或保存账户 token。下一步使用同一事务核对回调 state，再结合实际登录结果确定兑换步骤，不随意把已注册回调改成 localhost。

## 对照本项目 Codex 授权流程

代码来源：`plugins/codex-turn-state/rust/transport/src/import_auth/codex.rs` 和同目录 `oauth.rs`、`client.rs`。

- Codex 与 Excel 已共用 `authorize_transaction` 状态机：隔离 Cookie、限定跳转、密码与 MFA、会话选择、工作区选择、捕获回调、PKCE 兑换；这是 Apple 探针可参考的骨架。
- 不能只替换 client_id：`Product` 目前只有 Codex / Excel，scope、redirect_uri、授权地址、兑换地址、附加参数以及回调识别均按产品分支。
- Codex 专有参数 `codex_cli_simplified_flow`、`originator=codex_cli_rs`、`id_token_add_organizations` 不在用户提供的 Apple 请求中，本次没有添加。
- Apple callback 是 `apple-chatgpt://authorize/callback`。当前生产校验会拒绝它；独立 `callback.py` 已参照 `Transaction::code` / `exchange_form` 实现严格目标地址、唯一 state/code、授权错误、事务状态和 PKCE 参数校验。不调用自定义协议，不注册系统处理器。
- 生产 `parse_tokens` 要求 access_token / id_token 都有一致的 Codex 工作区声明，并要求三个 token 字段。Apple 返回结构尚未知；不能套用这一校验后把缺少 Codex 专用字段等同于 Apple 授权失败，也不能把未验证 Apple token 导入 Codex 账号。
- `callback.py` 目前仅构造兑换表单，不发送请求；调用者仍需在发送前单次消费事务、处理超时，并在任何凭证使用之前验证 ID token 签名、issuer、audience、到期时间等。
- 2026-12-05 执行 `python -m unittest -v test_callback.py`，5 项测试全部通过。覆盖独立 PKCE、正确兑换参数、非法回调目标、state/code 重复或错误、授权拒绝以及已结束事务。测试不证明真实 Apple token 兑换成功。

## 官方资料边界

- https://developers.openai.com/siwc/native-mobile ：通用 native OAuth 要求新的 state/PKCE、匹配回调及原 verifier。
- https://developers.openai.com/siwc/website ：说明事务恢复、state 校验及 token 兑换。
- 这些资料支持通用 OAuth 实现方法，不证明 Apple 私有 client 的权限、兼容 token endpoint 或推理协议。

本轮修改仅在研究目录，未修改生产插件、未重新构建安装包。

`exchange_once.py` 和 `verify_tokens.py` 是后续新增的独立研究脚本，分别用于一次性兑换与验证；没有放宽生产回调或凭证导入校验。

## 第二次用户反馈

用户再次提供 `invalid_state` 截图。核对时，最近一次浏览器事务从生成至检查已过 2264 秒（37 分 44 秒）；这不是精确的失败时刻，也不是用户实际操作耗时。已将该事务标记失败，禁止用于兑换。长时间等待使过期成为合理解释，但首次失败约 281 秒，且未掌握 Apple 授权事务的实际服务端 TTL，不能据此判定两次均由超时造成。下一次应在用户准备好之后再即时生成新事务，并连续完成登录以排除等待因素。

## 第三次快速重试

- 用户要求重新开始后创建全新 state / PKCE，仍在 `/workspace` 显示 `invalid_state`。
- 浏览器检查时距本次事务创建为 200 秒（3 分 20 秒）；用户截图早于检查，不能把这个数当作实际出错时延。不能再仅凭第二次等待 37 分钟来解释全部失败。
- 失败发生在 OpenAI 认证页面；尚无 Apple 自定义回调，未收 code，也未执行 token 兑换。不能将该错误直接归为本地 callback state 校验失败。
- 认证域 Cookie 元数据表明 unified session Cookie 存在，失败后的 `oai-client-auth-session` 不存在。只读取了名称、属性、长度，未输出 Cookie 值。没有失败前的 Cookie 变化记录，因此不把“错误页上缺少 Cookie”认定为根因。
- CDP 网络历史再次报告 `truncated: true` 且相关事件为空，无法还原密码/MFA/工作区请求。当前采集方式不适合跨人工登录后追溯完整网络链，后续必须改进采集或使用授权隔离的 HTTP 流程。
- 尝试读取当前页面预加载的公开 JS 模块返回 HTTP 403，未取得源码；该失败不能解释浏览器登录问题。
- 使用独立 CookieJar、代理 7897、不提交任何账户凭据，对用户原始 `/oauth/authorize` 和 discovery 的 `/api/accounts/authorize` 各做一次入口对照，均返回 HTTP 530 JSON，未进入登录状态机。结果存于 `entry-endpoint-comparison.json`；不能据此断定哪个授权入口正确或 Apple profile 不支持。
- 等待确认报错在输入密码/验证码之后直接出现，还是选择 Team 之后出现；下一步针对确认的阶段采集，不重复盲目登录。

## 第四次事务：真实授权成功（关键纠正）

用户报告此前同一 Team 账号已于 2026-12-04 在 Xcode 登录并完成推理。本次按用户要求换账号，并在工作区选择页暂停后由代理点击 Team 工作区 `2026-11-26 12:07`。

1. 点击前，`auth-session-minimized` 与其 client-checksum Cookie 均存在。
2. 实际 `POST /api/accounts/workspace/select` 返回 HTTP 200，JSON 的 `page.type=external_url`，`method=GET`。
3. `continue_url` 是 `apple-chatgpt://authorize/callback`，携带 code、scope、state、iss；state 与本次事务严格一致，iss 为 `https://auth.openai.com`。
4. 浏览器随后仍显示 `/workspace` 的 `invalid_state`，但本次已经获得真正授权码。因此该页面错误不能代表本次账号/Team 资格被拒绝。
5. 使用同一事务的原 verifier、client_id、redirect_uri，向 discovery 公布的 `/api/accounts/oauth/token` 进行一次表单兑换。通过代理 7897，返回 HTTP 200。
6. 返回 access_token、id_token、refresh_token；token_type=Bearer；scope=`apple.v1.request openid offline_access`；expires_in=864000 秒。
7. 从官方 discovery / JWKS 取得签名公钥，验证 ID token 的 RS256 签名、issuer、Apple client audience、有效期、subject 存在及 at_hash。验证全部通过；未请求 nonce，与用户原始 Apple 参数保持一致，因此未宣称完成 nonce 校验。
8. access_token 是 JWT，aud 声明为 `https://api.openai.com/v1`，auth 命名空间的 plan_type 为 `team`。其哈希与已验证 ID token 的 at_hash 一致；没有另外执行 access_token 签名校验，也不能仅凭 audience 推定 `/v1/responses` 或原生 compaction 可用。
9. 只读检查 Windows 的 HKCR/HKCU，均未找到 `apple-chatgpt` 自定义协议注册。结合成功回调与浏览器页面错误，应用回调未被本地 Apple 应用接管是当前最符合证据的解释；没有完整导航证据证明错误页的所有内部形成步骤。
10. 前三次缺少完整选择响应，不能倒推它们一定同样成功；之前把页面 invalid_state 当成授权失败过于保守且不完整，后续必须先查看 workspace/select 的实际 JSON。

证据：`1796446865-d91290b9.exchange-summary.json`、`1796446865-d91290b9.verification-summary.json`、`1796446865-d91290b9.access-metadata-summary.json`。原始事务、已消费授权码和 token 回包保存在被忽略的 `private/`；未写入生产账号池，未改变系统协议注册。

下一阶段才是确认 Apple 推理入口、是否需要 Apple 设备侧信息以及 Responses/密文/压缩/cache 的实际支持。本次没有推理、refresh 或套餐消耗测试。

## 标准 OpenAI API 的真实请求结果

2026-12-05，`probe_standard_api.py` 使用第四次事务的 Apple access token，通过本机代理 7897、验证 TLS、禁止自动重试及重定向，执行两个有明确地址的测试。

| 请求 | 结果 | 能说明什么 |
| --- | --- | --- |
| `GET https://api.openai.com/v1/models` | HTTP 403，缺少 `api.model.read` | 这枚凭证不能直接使用该模型列表请求 |
| `POST https://api.openai.com/v1/responses` | HTTP 429，`credit_balance_exhausted`，`insufficient_quota` | 此次普通 API 请求进入 API credits 相关错误分支；没有得到模型结果 |

推理测试指定 `gpt-5.6-terra`，提示仅要求返回 `APPLE_PROBE_OK`，`max_output_tokens=64`、`stream=false`、`store=false`。没有更换昂贵模型，没有自动退回其他渠道。

这不是 ChatGPT 套餐耗尽的证据，也不能否定用户在真实 Xcode 中已经完成的 Team 推理。JWT audience 为 `https://api.openai.com/v1`，仍不足以证明某个 API 路由可用。补查 access token 的实际 `scp` 字段为 `apple.v1.request`、`openid`、`offline_access`，与 token 兑换回包一致；此前摘要查看 `scope` 而不是 `scp` 得到 null，不代表凭证没有权限范围。

证据：`1796447358-standard-api-summary.json`、`1796446865-d91290b9.scope-summary.json`。原始响应保存在 `private/1796447358-standard-*.json`。两个请求均未成功推理，不能报告 usage、cache 或消费金额。

## Anvil 框架：新的静态证据

来源为公开二进制反编译和版本差异，不是 Apple 官方源码：

- `EthanArbuckle/iPhone18-3_26.1_23B85_Restore`，固定提交 `90aa0cfe59d9682b4265e1354c8b19ec3c7823ab`，iOS 26.1。
- `blacktop/ipsw-diffs`，固定提交 `f2051b9dfd7c5dd8f5112e6a86f5e054bf6db99a`，所选 macOS/iOS 版本差异。
- `thatmarcel/macOS-26.4-headers`，固定提交 `4d5d4f5eba9020ff6bf2879071d565dcce0f4db1`，macOS runtime headers。

下载文件保存在 `public-evidence/`。`manifest-*.json` 记录原始 URL、文件大小与 SHA256。文件只用于静态阅读，没有执行第三方代码。

已确认材料中包含：

1. 授权 UI 调用 Anvil 的 `ExternalPartnerAuthenticator` / `OpenAIAuthenticationService`，并存在 `Overrides.ChatGPTXcode` 分支。
2. Xcode 分支字符串包括用户提供的 Apple client_id、`apple-chatgpt://authorize/callback`、`com.apple.openai.xcode`、`xcode.intelligence-chat` 和 `xcode.intelligence-chat.configuration`。证据：`ios-anvil-xcode-diff.md:453-505`。这把当前 OAuth profile 与 Xcode 线索联系起来，但不是当前版本的线上请求证明。
3. `Anvil_05.mm` 的 `sub_1DD983354` 在 base URL 后拼接 `/sessions`、可选的 `/{session_id}` 和调用者提供的后缀。`Anvil_06.mm:8015` 为响应调用传入 `/responses`。因此静态可还原候选路径形态 **`<base>/sessions/{id}/responses`**，以及无 ID 时的 `<base>/sessions/responses`；不把未解析的 `<base>` 猜成某个 OpenAI 域名或 `/v1/apple`。
4. 路径短字符串采用 Swift 小字符串表示：`0x6E6F69737365732F` 加后续字节 `0x73` 为 `/sessions`；`0x736E6F707365722F` 加后续字节 `0x65 0x73` 为 `/responses`。`anvil-ascii-fragments.json` 只是离线解码辅助材料，单个八字节片段不是完整路由。
5. 创建会话及回包有 `CreateSessionResponse`、`ChatChunk`、`ChoiceResource`、`previousChoiceID`；事件名包括 `session.response.choices[].items[]...`。这表明材料中的协议并非直接照搬标准 Responses 事件。是否所有 Xcode 版本都走此协议，仍需实机核对。
6. 请求相关材料包含 configuration、model、instructions、input、client/server tools、tool choice、stream、include、reasoning 等；存在服务端配置/模板相关线索。尚未抓到完整请求或返回的 instructions，**不能据此宣布已经证明服务端提示词注入或注入内容**。
7. 登录分支使用保存的 access token 构造 Bearer 认证；匿名分支才看到 `OpenAI-App` 的构造。相关函数位于 `Anvil_01.mm:1390-1500`。因此不把匿名分支的头盲目添加到登录请求。
8. 框架同时包含 `FraudTicketing`、Privacy Pass 与限流票据逻辑。没有证据证明当前已登录 Xcode 的每次请求都强制需要这些票据，不能据此判定 Windows 无法模拟，也不尝试伪造票据。

关键缺口：`sub_1DD910E48` 的默认 base URL 常量在该反编译输出中未解析，只有地址引用；当前 Xcode 的确切版本、真实 host/path、配置值、请求头和返回事件尚缺。继续堆叠猜测 URL/头部没有可复现价值，本轮没有对猜测私有路由批量发送凭证。

## 当前能力结论

| 能力 | 状态 |
| --- | --- |
| Windows 发起 Apple OAuth、选择 Team、兑换 token | 已成功 |
| ID token 校验 | 已成功 |
| Apple token 直接调用普通模型列表 | 本次 403 |
| Apple token 直接调用普通 Responses | 本次 API credits 相关 429 |
| Xcode 内置 ChatGPT 的独立推理复现 | 未完成 |
| `compaction_trigger`、加密 `agent_message`、加密压缩回包 | 未验证 |
| usage、缓存读写、30 MiB 图片请求 | 未验证 |
| refresh token 实际刷新 | 未验证 |

官方 Apple 文档把内置 ChatGPT、Codex agent 和自定义 Chat Provider 区分开；自定义 Provider 的 `/v1/models` 和 `/v1/chat/completions` 要求不能用来证明内置 ChatGPT 的上游路由。OpenAI 的 Apple 集成帮助文档也说明可连接付费工作区，不能把上述普通 API 错误解释成 Team 一律不支持。

下一步见 `mac-handoff.zh-CN.md` 与 `collect_xcode_static.sh`：先从用户已经能推理的 Mac 读取 Xcode 版本、相关应用内框架的公开静态字符串，再决定是否需要收集一次正常请求的网络元数据。采集脚本已在 Windows 的 Git Bash 中通过语法检查，但尚未在 macOS 实机执行。

## 用户提供真实模型地址后：独立推理成功

2026-12-05，用户补充 Mac 观察到的地址为 `https://api.chatgpt.com/v1/models`。用第四次事务取得且验证过的 Apple 凭证，在 Windows 经普通 HTTP CONNECT 代理 7897 进行验证；没有 Apple 中继配置，没有客户端额外附加 Privacy Pass/RLT 票据，未携带浏览器 Cookie。

| 实际请求 | 结果 |
| --- | --- |
| `GET https://api.chatgpt.com/v1/models` | HTTP 200，4 个模型，`has_more=false` |
| `POST https://api.chatgpt.com/v1/sessions/responses` | HTTP 200 SSE，短推理完整完成 |
| `POST https://api.chatgpt.com/v1/responses` | HTTP 404，`Invalid URL (POST /v1/responses)` |

列表分别为 GPT-5 (Thinking)、GPT-5、GPT-4.1 mini、GPT-4.1。GPT-4.1 mini 的 `is_user_selectable=false`，但后续直接调用实际成功；UI 是否显示与接口是否可调用不可混同。模型列表给出的 GPT-5 名称，与响应接口模型枚举错误给出的名称不完全一致；尚未验证 GPT-5，应保留此差异，不能宣称列表全部模型可直接使用。

逐步按实际参数错误修正（每步原始请求、回包均在 private 中保存）：

1. `max_output_tokens` 不被接受，400 `unknown_parameter`。
2. `gpt-5.6-terra` 不被接受，400 `invalid_value`；回包列出的合法值包含 `gpt-4.1-mini-apple-2025-04-14-ev3`。
3. 按用户“便宜模型，例如 terra”的既有偏好，显式改用 Apple GPT-4.1 mini，不选择昂贵或服务端默认模型。没有测算 Apple 套餐内部成本。
4. 输入消息必须提供 `type=message`，并把 role/content 放入嵌套的 `message`。
5. content 的 `input_text` 被拒绝，服务端列出的类型为 `text`、`text_selection`、`image_url`、`code_context`；改成 `text` 后成功。

成功请求（Bearer 凭证未写入示例）：

```http
POST https://api.chatgpt.com/v1/sessions/responses
Authorization: Bearer <Apple access token>
Content-Type: application/json
Accept: text/event-stream, application/json
```

```json
{
  "model": "gpt-4.1-mini-apple-2025-04-14-ev3",
  "input": [{
    "type": "message",
    "message": {
      "role": "user",
      "content": [{"type": "text", "text": "Reply only APPLE_PROBE_OK."}]
    }
  }],
  "stream": true
}
```

成功 request_id：`ffd386ad-7c21-457a-b54b-c7308af7a669`。总请求耗时 1.573 秒，响应 15,701 字节；这是该次总耗时，不是首 token 时间。收到 `session.created`、文本 delta/done、choice completed、`session.response.done` 和 `session_rate_limits.updated`。终态 model 与指定模型一致，文本为 `APPLE_PROBE_OK`。

终态有 `response_configuration_id=null`、`response_configuration_rule_id=null`；只能证明本次回包没有非空配置 ID，不能证明完全无服务端系统提示词。完整流中未观察到 token usage/cache 计量；`session_rate_limits.updated` 不是 token 账单 usage。回包还存在 continue_url 和票据相关字段，原值仅留在 private，公开摘要不复制这些值。

证据：`1796448441124703800-chatgpt-models-summary.json`、`1796448617749518700-chatgpt-session-response-summary.json`、`1796448684952398900-chatgpt-standard-response-summary.json`。脚本 `probe_chatgpt_models.py` 与 `probe_chatgpt_session_response.py` 可复现；后者会发推理，请勿作为静态检查重复运行。

这次已经证明 **同一 Apple OAuth 身份能在 Windows 独立完成这一短文本请求**。没有证明 Linux 实机、任意模型、长上下文、多轮工具、原生 compaction、加密 agent_message、大图片或写缓存；也没有取得 Business 工作区后台账单，所以不宣称已经核实扣费归属。

## 与用户 Mac 调研报告交叉核对

用户提供 `README.zh-CN.md`，记录时间为 2026-12-04，环境 macOS 26.6.2 / Xcode 27.2。原文副本及来源摘要存于 `user-evidence/`。该 README 引用了 `capture.zh-CN.md`、`independent-request.zh-CN.md`、`evidence.json` 和 `matrix.csv`，这些伴随文件在用户给定目录未找到，不能声称已经读过。

| Mac 报告证据 | Windows 结果与解释 |
| --- | --- |
| 内置 ChatGPT Chat，provider=gms，未调用 Codex Agent | 与 Apple OAuth profile、Anvil 会话路径相符；不是复用现有 Codex rust 路径 |
| 会话保存模型 `gpt-5-2025-08-07-apple-ev3` | 精确出现在本次模型列表，但 Windows 尚未对该 GPT-5 发起推理 |
| Anvil / BlackPowder / `xcode.intelligence-chat` | 与静态研究定位吻合；Windows 最小请求没有发送 Xcode configuration，因此不宣称与官方请求逐字段相同 |
| 系统日志含 `session.response...`、`session_rate_limits.updated` | 与 Windows 实际 HTTP SSE 事件命名吻合；不是只依赖日志推测 |
| Mac 客户端成功获取 Privacy Pass、RLT、Token-Request 票据 | 这是官方客户端实际行为；Windows 本次成功请求未额外提供这些票据，不能再把它们当成本次独立调用的必需条件 |
| 中继解密阶段失败，没有完整 HTTP 请求 | 不否定 Windows 成功；Windows 直接访问 api.chatgpt.com，不需要继续解密 Apple 中继才能证明最小可调用性 |
| 尚未确认独立重放/可移植性 | 更新为 Windows 独立短文本调用成功；Linux 及完整协议移植仍未验证 |
| #tokenperf 不是计费 usage，cache/压缩未验证 | 保持；Windows 成功回包也未观察到 usage，仍无写缓存和原生压缩证据 |

当前优先级改为研究已跑通的会话协议、明细 usage、工具和压缩能力；不再以重新授权或收集更多静态字符串为基础推理验证的前置条件。用户后续若提供 `independent-request.zh-CN.md`，可继续核对 Anvil 的实际服务地址、版本常量与请求头。

## 写缓存专项验证（2026-12-05）

结论：**当前已验证的 Apple mini 会话接口，没有观察到可用于宿主计量的缓存读写或 token usage。不能据此断言模型后端完全没有缓存；不能将这条渠道标记为已经支持可观测写缓存。**

使用 `probe_cache.py`，显式模型 `gpt-4.1-mini-apple-2025-04-14-ev3`，同一 Apple 凭证，合成记录前缀，输出只要求 `CACHE_PROBE_OK`。没有切换模型，没有自动重试。

- 请求体 25,210 字节，240 条合成记录，实验独立前缀。未计算精确 token 数，也未假设 Apple 路径与标准 API 的缓存最小长度一致。
- 三次发送字节完全一致（SHA256 `d29dd4c37b980832bc5b458c50291ad169d5d768ef3d78970b0000a25e0dd61b`）。前两次向 `/v1/sessions/responses` 创建不同会话，第三次向第一次返回的 `/v1/sessions/{id}/responses` 发送相同内容，没有传 previous choice。
- 三次均 HTTP 200，收到终态，输出正确。逐个解析所有 SSE JSON 及响应头查找 usage/cache/input_tokens/output_tokens/total_tokens。

| 请求 | 总耗时 | 首段响应体耗时 | token usage / cache 字段 | responses.usage |
| --- | --- | --- | --- | --- |
| 第一次，新会话 | 1.085s | 0.690s | 未观察到 | 2 |
| 第二次，相同内容、新会话 | 0.870s | 0.586s | 未观察到 | 3 |
| 第三次，相同内容、复用第一次会话 | 0.849s | 0.683s | 未观察到 | 4 |

首段响应体不等于首个文本 token，可能只是 session.created。测试复用 HTTP 客户端，因此耗时也受连接复用、调度、网络影响；这三次耗时不能证明缓存写入或命中。

唯一包含 usage 的路径是 `session_rate_limits.updated.responses.usage` 与 `image_generator_calls.usage`。前者每次增加 1，并有 limit/reset 字段，是响应次数预算；不是输入/输出 token 或缓存账单。本次响应头 `cf-cache-status=DYNAMIC` 是 CDN/HTTP 层信息，不能解释为模型缓存关闭。

额外两个参数验证：

1. `include=["usage"]`：HTTP 400，`invalid_value`，接口列出可选值 `instructions`、`image_gen_instructions`、`resolved_template_instructions`、`choices[].raw_conversation_json`，没有 usage。
2. `include=["choices[].raw_conversation_json"]`：HTTP 400，明确提示 not supported；不能因枚举出现该项就声称可以导出原始计量。

证据：`1796448955010185000-cache-summary.json`（usage include）、`1796448966242861200-cache-summary.json`（三次对照）、`1796448980272507200-cache-summary.json`（raw conversation include）。原始请求和回包保存在 private 对应 cache 文件。没有请求任何图片/工具，没有尝试读取别人的会话。

对项目选型的含义：如果条件是“像已有渠道那样明确返回 cache write/read token，宿主可以准确显示和计量”，这条 Apple 路径目前尚不满足；不得用请求次数或估算数伪装缓存 token。是否其他 Apple 模型、非流式模式或其他已授权接口提供计量，尚未验证，不把本次结论外推为整个产品永远不支持。
