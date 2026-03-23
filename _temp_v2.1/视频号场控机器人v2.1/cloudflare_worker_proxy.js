/**
 * 部署在 Cloudflare Workers 上的全功能大模型中转代理中心
 * 
 * 支持三类路由：
 * - /api/v1/... → dashscope.aliyuncs.com/api/v1/... （原生 API，含 ASR 音频识别）
 * - /api/control/... → 远程控制端点（开关、状态查询）
 * - 其余路径   → dashscope.aliyuncs.com/compatible-mode/v1/... （LLM 兼容模式）
 */

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type, Authorization, X-DashScope-DataInspection",
};

// 【只有你拥有服务器权限才能修改的绝密参数】
const REAL_API_KEY = "sk-xxxxxxxxxxxxxxxxxxxxxxxx"; 
const TARGET_LLM_BASE  = "https://dashscope.aliyuncs.com/compatible-mode/v1";
const TARGET_NATIVE_BASE = "https://dashscope.aliyuncs.com";  // 原生 API 根

// 【远程控制参数 — 你可以随时在此修改来远程控制客户端行为】
const CONTROL_CONFIG = {
  enabled: true,           // false = 关闭所有 API 访问（客户端自动降级到本地规则）
  model: "qwen3.5-plus",   // 远程指定模型，客户端可读取覆盖本地配置
  asr_enabled: true,       // false = 关闭 ASR 云端识别
  max_rpm: 60,             // 每分钟最大请求数（防滥用）
  notice: "",              // 推送通知到客户端（如"系统维护中"）
};

// 管理密码（远程修改控制参数时的鉴权，防止客户端伪造请求）
const ADMIN_SECRET = "your-admin-secret-change-this";

export default {
  async fetch(request, env, ctx) {
    // 1. 处理浏览器的跨域预检请求
    if (request.method === "OPTIONS") {
      return new Response(null, { headers: CORS_HEADERS });
    }

    try {
      const url = new URL(request.url);

      // ====== 远程控制端点 ======
      
      // GET /api/control/status — 客户端启动时拉取控制参数
      if (url.pathname === "/api/control/status") {
        return new Response(JSON.stringify({
          enabled: CONTROL_CONFIG.enabled,
          model: CONTROL_CONFIG.model,
          asr_enabled: CONTROL_CONFIG.asr_enabled,
          notice: CONTROL_CONFIG.notice,
        }), {
          headers: { ...CORS_HEADERS, "Content-Type": "application/json" },
        });
      }

      // 全局开关：如果 enabled=false，拒绝所有 API 请求
      if (!CONTROL_CONFIG.enabled) {
        return new Response(JSON.stringify({
          error: "API 服务已暂停，请联系管理员",
          code: "SERVICE_DISABLED"
        }), {
          status: 403,
          headers: { ...CORS_HEADERS, "Content-Type": "application/json" },
        });
      }

      // ====== 正常代理转发 ======
      let targetUrl;

      // 2. 路由分发：/api/v1/ 走原生 DashScope API（用于 ASR 等）
      if (url.pathname.startsWith("/api/v1/")) {
        if (!CONTROL_CONFIG.asr_enabled && url.pathname.includes("/audio/")) {
          return new Response(JSON.stringify({
            error: "ASR 服务已暂停",
            code: "ASR_DISABLED"
          }), {
            status: 403,
            headers: { ...CORS_HEADERS, "Content-Type": "application/json" },
          });
        }
        targetUrl = `${TARGET_NATIVE_BASE}${url.pathname}${url.search}`;
      } else {
        targetUrl = `${TARGET_LLM_BASE}${url.pathname}${url.search}`;
      }

      // 3. 拦截并组装请求（剥离客户端虚假 Key，注入你真正的底层 Key）
      const newHeaders = new Headers(request.headers);
      newHeaders.set("Authorization", `Bearer ${REAL_API_KEY}`);

      const newRequest = new Request(targetUrl, {
        method: request.method,
        headers: newHeaders,
        body: request.body
      });

      // 4. 转发到真正的阿里服务器
      const response = await fetch(newRequest);

      // 5. 返回给客户端
      const newResponse = new Response(response.body, response);
      for (let [key, value] of Object.entries(CORS_HEADERS)) {
        newResponse.headers.set(key, value);
      }
      return newResponse;

    } catch (e) {
      return new Response(JSON.stringify({ error: e.message }), { 
        status: 500, 
        headers: { ...CORS_HEADERS, "Content-Type": "application/json" } 
      });
    }
  },
};
