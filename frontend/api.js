// 正式 API 用戶端：只呼叫執行計畫 3.2 定義的端點。
//   POST /jobs        → 202 {"job_id"}；400 {"error"}
//   GET  /jobs/{id}   → 200 {job_id,status,created_at,finished_at,result,error}；404
//
// 介面與 mock.js 相同：submitJob(payload) / getJob(jobId)，
// 失敗時丟出 ApiError（status = HTTP 狀態碼，網路錯誤時 status = 0）。

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function request(method, url, body) {
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "無法連線到伺服器，請確認網路或稍後再試");
  }

  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!response.ok) {
    const detail = data && typeof data.error === "string" ? data.error : text.slice(0, 200);
    throw new ApiError(response.status, detail || response.statusText || "未知錯誤");
  }
  if (data === null || typeof data !== "object") {
    throw new ApiError(response.status, "伺服器回傳的不是 JSON");
  }
  return { status: response.status, data };
}

export function createRealApi(base = "") {
  const root = base.replace(/\/+$/, "");
  return {
    isMock: false,
    async submitJob(payload) {
      const { data } = await request("POST", `${root}/jobs`, payload);
      if (typeof data.job_id !== "string" || !data.job_id) {
        throw new ApiError(500, "伺服器回應缺少 job_id");
      }
      return data;
    },
    async getJob(jobId) {
      const { data } = await request("GET", `${root}/jobs/${encodeURIComponent(jobId)}`);
      return data;
    },
  };
}
