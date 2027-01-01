// Optional Pi extension. Serve one trusted standalone page for this session only.
import { randomBytes } from "node:crypto";
import { once } from "node:events";
import { readFile, stat } from "node:fs/promises";
import { createServer } from "node:http";
import { resolve } from "node:path";

const marker = "<!-- visualize:fragment -->";
const maxBytes = 32 * 1024;
const policy = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; " +
  "img-src data: blob:; media-src data: blob:; font-src data:; connect-src 'self'; " +
  "frame-ancestors 'none'; base-uri 'none'; form-action 'none'";
const bridge = `<script>
visualizeState.writeDraft = async (body,signal) => (await fetch(location.pathname + "/draft", {
  method:"POST", credentials:"omit", redirect:"error", headers:{"Content-Type":"text/plain;charset=UTF-8"}, body, signal
})).status;
</script>`;

async function preview(file) {
  const info = await stat(file);
  if (!info.isFile() || !/\.html?$/i.test(file) || info.size > 48 * 1024 * 1024)
    throw Error("請指定 48 MiB 以內的獨立 HTML。");
  const page = await readFile(file, "utf8");
  const head = page.slice(0, page.indexOf(marker));
  const meta = /<meta http-equiv="Content-Security-Policy" content="[^"]+">/;
  if (!page.includes(marker) || !meta.test(head) || !head.includes('<script data-viz-design-api="1">'))
    throw Error("請用新版 visualize 產生含 Tweak 的獨立 HTML。");
  // Replace the renderer's CDN policy with a local-only HTTP policy in this response.
  return page.replace(meta, "").replace(marker, bridge + marker);
}

export default function design(pi) {
  let active;
  function stop() {
    if (!active) return;
    const { server, timer, pending } = active;
    active = null;
    clearTimeout(timer);
    pending?.abort();
    server.close();
    server.closeAllConnections();
  }
  pi.on("session_shutdown", stop);
  pi.registerCommand("viz-design", {
    description: "預覽可信的 visualize HTML，確認後把設計草稿放入 Pi。用 stop 關閉。",
    async handler(args, ctx) {
      const name = args.trim().replace(/^"(.*)"$/, "$1");
      if (!name) return ctx.ui.notify("/viz-design <page.html> 或 /viz-design stop", "info");
      if (name === "stop") {
        stop();
        return ctx.ui.notify("已關閉設計預覽。", "info");
      }
      if (!ctx.hasUI) throw Error("需要 Pi 互動模式。");
      const key = "/" + randomBytes(24).toString("hex");
      const server = createServer({ requestTimeout: 10000, headersTimeout: 5000 });
      const session = { server };
      stop();
      active = session;
      try {
        const html = await preview(resolve(ctx.cwd, name));
        if (active !== session) return;
        server.listen(0, "127.0.0.1");
        await once(server, "listening");
        if (active !== session) return;
        const host = "127.0.0.1:" + server.address().port;
        const origin = "http://" + host;
        server.on("request", async (req, res) => {
          res.setHeader("Cache-Control", "no-store");
          res.setHeader("Referrer-Policy", "no-referrer");
          res.setHeader("X-Content-Type-Options", "nosniff");
          res.setHeader("Cross-Origin-Resource-Policy", "same-origin");
          const reply = code => res.writeHead(code).end();
          if (active !== session || req.headers.host !== host) return reply(403);
          if (req.method === "GET" && req.url === key) {
            return res.writeHead(200, { "Content-Type":"text/html; charset=utf-8", "Content-Security-Policy":policy }).end(html);
          }
          if (req.method !== "POST" || req.url !== key + "/draft") return reply(404);
          if (req.headers.origin !== origin || !/^text\/plain\b/i.test(req.headers["content-type"] || "")) return reply(403);
          if (!(Number(req.headers["content-length"]) <= maxBytes)) return reply(413);
          if (session.pending) return reply(409);
          const task = session.pending = new AbortController();
          res.on("close", () => task.abort());
          try {
            const parts = [];
            for await (const part of req) parts.push(part);
            const text = Buffer.concat(parts).toString("utf8").replace(/\r\n/g, "\n").trim();
            if (!text || /^[!/]/.test(text) || /[\x00-\x08\x0b-\x1f\x7f-\x9f]/.test(text)) return reply(422);
            if (active !== session || task.signal.aborted) return;
            if (ctx.ui.getEditorText()) return reply(409);
            const ok = await ctx.ui.confirm("將設計草稿放入 Pi 輸入框？不會自動傳送。", text,
              { signal: task.signal, timeout: 60000 });
            if (active !== session || task.signal.aborted) return;
            if (!ok) return reply(403);
            if (ctx.ui.getEditorText()) return reply(409);
            ctx.ui.setEditorText(text);
            reply(200);
          } catch {
            if (!res.destroyed && !res.headersSent) reply(500);
          } finally {
            session.pending = null;
          }
        });
        server.unref();
        session.timer = setTimeout(stop, 30 * 60 * 1000).unref();
        ctx.ui.notify("設計預覽（本機 30 分鐘）\n" + origin + key, "info");
      } catch (error) {
        if (active === session) stop();
        ctx.ui.notify(error.message, "error");
      }
    },
  });
}
