/**
 * Cloudflare Worker：隐藏 API Key，转发到智谱 GLM（OpenAI 兼容接口）。
 * 国内直连，默认模型 glm-4.7-flash（官网免费，替代 glm-4.5-flash）。
 *
 * 部署：Settings → Secrets → ZHIPU_API_KEY
 */

const UPSTREAM = 'https://open.bigmodel.cn/api/paas/v4/chat/completions';
const DEFAULT_MODEL = 'glm-4.7-flash';

const HOURLY_LIMIT = 25;

const ALLOWED_ORIGINS = new Set([
  'https://q2126221702-ux.github.io',
  'http://localhost:8080',
  'http://127.0.0.1:8080',
]);

export default {
  async fetch(request, env) {
    const allowedOrigin = resolveAllowedOrigin(request);
    const cors = buildCors(allowedOrigin);

    if (request.method === 'OPTIONS') {
      if (allowedOrigin === false) {
        return new Response(null, { status: 403 });
      }
      return new Response(null, { status: 204, headers: buildCors(allowedOrigin) });
    }

    const pathname = new URL(request.url).pathname;

    if (request.method === 'GET' && (pathname === '/v1/health' || pathname === '/health')) {
      return json({ ok: true, service: 'quiz-ai-proxy' }, 200, buildCors(allowedOrigin));
    }

    if (request.method !== 'POST') {
      return json({ error: 'Method Not Allowed' }, 405, cors);
    }

    if (!pathname.endsWith('/chat/completions')) {
      return json({ error: 'Not Found' }, 404, cors);
    }

    // 能识别来源则校验；手机端偶发无 Origin/Referer 时仍放行（靠 IP 限流）
    if (allowedOrigin === false) {
      return json({ error: 'Origin not allowed' }, 403, cors);
    }

    const apiKey = env.ZHIPU_API_KEY;
    if (!apiKey) {
      return json(
        { error: { message: 'Worker 未配置 ZHIPU_API_KEY，请在 Settings → Secrets 添加智谱 API Key' } },
        500,
        cors
      );
    }

    const ip = request.headers.get('CF-Connecting-IP') || 'unknown';
    const limited = await rateLimit(env, ip);
    if (!limited.ok) {
      return json(
        { error: { message: `站点 AI 配额繁忙，请 ${limited.retryMin} 分钟后再试` } },
        429,
        cors
      );
    }

    let payload;
    try {
      payload = JSON.parse(await request.text());
    } catch {
      return json({ error: { message: 'Invalid JSON body' } }, 400, cors);
    }

    normalizePayload(payload);

    return forwardToZhipu(payload, apiKey, cors);
  },
};

function normalizePayload(payload) {
  // 站点默认代理统一走免费模型；旧版前端缓存的 glm-4-flash 也强制升级
  payload.model = DEFAULT_MODEL;
  if (payload.stream !== true) {
    payload.stream = false;
  }
  // GLM-4.7 默认强制思考，站点代理需关闭否则短请求会极慢或看似卡死
  if (String(payload.model).startsWith('glm-4.7')) {
    payload.thinking = { type: 'disabled' };
  }
  const want = Number(payload.max_tokens) || 0;
  payload.max_tokens = Math.max(want, 256);
}

const MAX_UPSTREAM_ATTEMPTS = 3;
const UPSTREAM_TIMEOUT_MS = 30000;

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function retryDelay(attempt) {
  // 1302 账户限速、1305 平台过载或超时：退避后重试，避免立即高频重试
  const base = attempt === 1 ? 1000 : 2500;
  const jitter = Math.floor(Math.random() * (attempt === 1 ? 500 : 900));
  return base + jitter;
}

function isRetryableUpstream(status, bodyText) {
  if (status >= 500 && status <= 599) return true;
  if (status !== 429) return false;
  try {
    const parsed = JSON.parse(bodyText);
    const code = String(parsed?.error?.code ?? parsed?.code ?? '');
    return code === '1302' || code === '1305';
  } catch {
    return false;
  }
}

async function forwardToZhipu(payload, apiKey, cors) {
  for (let attempt = 1; attempt <= MAX_UPSTREAM_ATTEMPTS; attempt++) {
    let upstream;
    try {
      upstream = await fetch(UPSTREAM, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${apiKey}`,
        },
        body: JSON.stringify(payload),
        signal: AbortSignal.timeout(UPSTREAM_TIMEOUT_MS),
      });
    } catch (err) {
      if (attempt < MAX_UPSTREAM_ATTEMPTS) {
        await sleep(retryDelay(attempt));
        continue;
      }
      const timedOut = Boolean(err && (err.name === 'TimeoutError' || err.name === 'AbortError'));
      return json(
        { error: { message: timedOut ? '智谱 API 响应超时，请稍后再试' : '无法连接智谱 API 上游' } },
        timedOut ? 504 : 502,
        cors
      );
    }

    const resHeaders = new Headers(cors);
    const ct = upstream.headers.get('Content-Type');
    if (ct) resHeaders.set('Content-Type', ct);

    if (upstream.ok && payload.stream === true && upstream.body) {
      return new Response(upstream.body, { status: upstream.status, headers: resHeaders });
    }

    const body = await upstream.text();
    if (!upstream.ok && attempt < MAX_UPSTREAM_ATTEMPTS && isRetryableUpstream(upstream.status, body)) {
      await sleep(retryDelay(attempt));
      continue;
    }
    if (!ct) resHeaders.set('Content-Type', 'application/json');
    return new Response(body, { status: upstream.status, headers: resHeaders });
  }
  return json({ error: { message: '智谱 API 暂时繁忙，请稍后重试' } }, 502, cors);
}

function resolveAllowedOrigin(request) {
  const origin = request.headers.get('Origin') || '';
  if (origin && origin !== 'null') {
    if (ALLOWED_ORIGINS.has(origin) || origin.endsWith('.github.io')) return origin;
  }

  const referer = request.headers.get('Referer') || '';
  for (const allowed of ALLOWED_ORIGINS) {
    if (referer === allowed || referer.startsWith(`${allowed}/`)) {
      return allowed;
    }
  }
  if (referer.includes('github.io')) {
    try {
      const u = new URL(referer);
      if (u.hostname.endsWith('.github.io')) return `${u.protocol}//${u.hostname}`;
    } catch {
      /* ignore */
    }
  }

  // 无法识别来源：允许（移动端兼容），返回 null 表示用 * CORS
  if (!origin && !referer) return null;
  if (origin === 'null' && !referer) return null;
  return false;
}

function buildCors(allowedOrigin) {
  const headers = {
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Content-Type',
    'Access-Control-Max-Age': '86400',
  };
  if (allowedOrigin === false) return headers;
  headers['Access-Control-Allow-Origin'] = allowedOrigin || '*';
  return headers;
}

function json(data, status, cors) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { ...cors, 'Content-Type': 'application/json' },
  });
}

async function rateLimit(env, ip) {
  const hour = Math.floor(Date.now() / 3600000);
  const key = `rl:${ip}:${hour}`;
  let count;

  if (env.AI_RATE) {
    count = Number((await env.AI_RATE.get(key)) || '0') + 1;
    if (count > HOURLY_LIMIT) {
      const retryMin = Math.ceil((hour + 1) * 3600000 - Date.now()) / 60000;
      return { ok: false, retryMin: Math.max(1, Math.round(retryMin)) };
    }
    await env.AI_RATE.put(key, String(count), { expirationTtl: 7200 });
    return { ok: true };
  }

  const cache = caches.default;
  const cacheKey = new Request(`https://rate-limit.internal/${key}`);
  const hit = await cache.match(cacheKey);
  count = Number(hit ? await hit.text() : '0') + 1;
  if (count > HOURLY_LIMIT) {
    const retryMin = Math.ceil((hour + 1) * 3600000 - Date.now()) / 60000;
    return { ok: false, retryMin: Math.max(1, Math.round(retryMin)) };
  }
  await cache.put(
    cacheKey,
    new Response(String(count), { headers: { 'Cache-Control': 'max-age=7200' } })
  );
  return { ok: true };
}
