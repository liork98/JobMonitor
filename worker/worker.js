// Telegram webhook for Job Monitor (Cloudflare Worker).
//
// Answers group commands instantly, edits companies.txt in the GitHub repo, and starts the
// GitHub Actions workflow so a newly added company is detected within about a minute.
//
// Secrets (wrangler secret put ...): TELEGRAM_TOKEN, CHAT_ID, GITHUB_TOKEN, WEBHOOK_SECRET
// Vars (wrangler.toml): GITHUB_REPO, GITHUB_BRANCH, WORKFLOW_FILE

const HELP = [
  "Job Monitor commands:",
  "/add <company> – track a company (careers page found automatically)",
  "/add <company> <careers link> – if detection picks the wrong page",
  "/remove <company> – stop tracking",
  "/list – show tracked companies",
].join("\n");

export default {
  async fetch(request, env, ctx) {
    if (request.method !== "POST") return new Response("Job Monitor webhook");
    if (request.headers.get("X-Telegram-Bot-Api-Secret-Token") !== env.WEBHOOK_SECRET) {
      return new Response("forbidden", { status: 403 });
    }
    const msg = (await request.json()).message;
    if (msg && String(msg.chat?.id) === String(env.CHAT_ID)) {
      const m = (msg.text || "").trim().match(/^\/(\w+)(?:@\w+)?\s*([\s\S]*)$/);
      if (m) ctx.waitUntil(handle(env, m[1].toLowerCase(), m[2].trim()).catch((e) => reply(env, `⚠️ ${e.message}`)));
    }
    return new Response("ok"); // answer Telegram right away; the work continues in waitUntil
  },
};

async function handle(env, command, arg) {
  if (command === "add" && arg) {
    const [name, url] = parseLine(arg);
    await editCompanies(env, `Add ${name}`, (lines) => [...withoutCompany(lines, name), url ? `${name} | ${url}` : name]);
    await reply(env, `⏳ Adding ${name}… looking for their careers page. I'll confirm here in about a minute.`);
    await dispatchWorkflow(env, name);
  } else if (command === "remove" && arg) {
    let removed = false;
    await editCompanies(env, `Remove ${arg}`, (lines) => {
      const kept = withoutCompany(lines, arg);
      removed = kept.length !== lines.length;
      return removed ? kept : null;
    });
    await reply(env, removed ? `🗑 Stopped tracking ${arg}` : `'${arg}' isn't in the list. Send /list to see names.`);
  } else if (command === "list") {
    await reply(env, await listCompanies(env));
  } else if (["help", "start", "add", "remove"].includes(command)) {
    await reply(env, HELP);
  }
}

// ------------------------------------------------------------ companies.txt (mirrors main.py)

function parseLine(line) {
  line = line.replace(/(^|\s)#.*$/, "").trim();
  if (!line) return null;
  if (line.includes("|")) {
    const i = line.indexOf("|");
    return [line.slice(0, i).trim(), line.slice(i + 1).trim() || null];
  }
  const m = line.match(/^(.+?)\s+(https?:\/\/\S+)$/);
  return m ? [m[1].trim(), m[2]] : [line, null];
}

const key = (name) => name.trim().toLowerCase();

function withoutCompany(lines, name) {
  return lines.filter((l) => {
    const parsed = parseLine(l);
    return !(parsed && key(parsed[0]) === key(name));
  });
}

async function editCompanies(env, message, change) {
  for (let attempt = 0; attempt < 3; attempt++) {
    const file = await github(env, `contents/companies.txt?ref=${env.GITHUB_BRANCH}`);
    const lines = decode(file.content).replace(/\n+$/, "").split("\n");
    const updated = change(lines);
    if (!updated) return;
    const resp = await github(env, "contents/companies.txt", "PUT", {
      message: `${message} (via Telegram)`,
      content: encode(updated.join("\n") + "\n"),
      sha: file.sha,
      branch: env.GITHUB_BRANCH,
    }, [409]);
    if (resp !== null) return; // 409 = the file changed under us (e.g. the workflow pushed): retry
  }
  throw new Error("couldn't update companies.txt, please try again");
}

async function listCompanies(env) {
  const companies = decode((await github(env, `contents/companies.txt?ref=${env.GITHUB_BRANCH}`)).content)
    .split("\n").map(parseLine).filter(Boolean);
  let state = { companies: {} };
  try {
    state = await github(env, `contents/state.json?ref=${env.GITHUB_BRANCH}`, "GET", null, [], "application/vnd.github.raw+json");
  } catch { /* no state yet */ }
  const lines = companies.map(([name]) => {
    const entry = state.companies?.[key(name)] || {};
    const status = entry.board?.ats || (entry.error ? "❌ not found" : "⏳ pending");
    return `• ${name} – ${status}`;
  });
  return "Tracked companies:\n" + (lines.join("\n") || "(none yet)");
}

// ------------------------------------------------------------ APIs

async function dispatchWorkflow(env, refresh) {
  await github(env, `actions/workflows/${env.WORKFLOW_FILE}/dispatches`, "POST", {
    ref: env.GITHUB_BRANCH,
    inputs: { refresh },
  });
}

async function github(env, path, method = "GET", body = null, allowedErrors = [], accept = "application/vnd.github+json") {
  const resp = await fetch(`https://api.github.com/repos/${env.GITHUB_REPO}/${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: accept,
      "User-Agent": "job-monitor-worker",
      "X-GitHub-Api-Version": "2022-11-28",
    },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (allowedErrors.includes(resp.status)) return null;
  if (!resp.ok) throw new Error(`GitHub API ${method} ${path.split("?")[0]} failed: ${resp.status}`);
  return resp.status === 204 ? {} : resp.json();
}

async function reply(env, text) {
  await fetch(`https://api.telegram.org/bot${env.TELEGRAM_TOKEN}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: env.CHAT_ID, text, disable_web_page_preview: true }),
  });
}

const decode = (b64) => new TextDecoder().decode(Uint8Array.from(atob(b64.replace(/\n/g, "")), (c) => c.charCodeAt(0)));
const encode = (text) => btoa(String.fromCharCode(...new TextEncoder().encode(text)));
