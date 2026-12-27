export const SMALL_LIMIT_MB = 16;
export const SMALL_LIMIT = SMALL_LIMIT_MB * 1024 * 1024;

export const PUBLIC_REPO = "https://github.com/zarifsharker4/hivegpu";
export const NOTEBOOK_COLAB =
  "https://colab.research.google.com/github/zarifsharker4/hivegpu/blob/main/worker/colab_worker.ipynb";
export const NOTEBOOK_KAGGLE_RAW =
  "https://raw.githubusercontent.com/zarifsharker4/hivegpu/main/worker/kaggle_worker.ipynb";
export const NOTEBOOK_KAGGLE = "https://www.kaggle.com/kernels/welcome?src=" + NOTEBOOK_KAGGLE_RAW;

export const JOB_KINDS = [
  {
    kind: "inference",
    label: "Host an AI model",
    description: "Load a model on the T4 and serve an HTTP inference API while the session is alive.",
    needsGpu: true,
  },
  {
    kind: "codegen",
    label: "Generate or fix code",
    description: "Write code from a prompt, or fix code from an error message.",
    needsGpu: false,
  },
  {
    kind: "video_render",
    label: "Render a video from a skill",
    description: "Render an .mp4 from a skill + prompt. Chunked by scene and resumable.",
    needsGpu: true,
  },
  {
    kind: "render_fix",
    label: "Fix a render and re-render",
    description: "Diagnose a failed or broken render, fix it and render again.",
    needsGpu: true,
  },
];

export function b64ToBytes(b64: string): Uint8Array {
  const clean = b64.replace(/\s/g, "");
  const bin = atob(clean);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function bytesToB64(bytes: Uint8Array): string {
  let bin = "";
  const step = 0x8000;
  for (let i = 0; i < bytes.length; i += step) {
    bin += String.fromCharCode(...Array.from(bytes.subarray(i, i + step)));
  }
  return btoa(bin);
}

export function humanSize(n?: number): string {
  if (n == null) return "?";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(1)} MB`;
  return `${(n / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function timeAgo(iso?: string): string {
  if (!iso) return "never";
  const then = Date.parse(iso);
  if (isNaN(then)) return "unknown";
  const s = Math.max(0, Math.floor((Date.now() - then) / 1000));
  if (s < 10) return "just now";
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export function slug(value: string): string {
  return String(value)
    .trim()
    .replace(/[^A-Za-z0-9._-]+/g, "-")
    .replace(/^-+|-+$/g, "") || "account";
}

export function safeName(name: string): string {
  const base = String(name).replace(/\\/g, "/").split("/").pop() || "file.bin";
  const clean = base.replace(/[^A-Za-z0-9._-]+/g, "-").replace(/^[.-]+|[.-]+$/g, "");
  return clean || "file.bin";
}

export function shortId(id: string): string {
  return id.length > 22 ? id.slice(0, 12) + "..." + id.slice(-6) : id;
}

export function newJobId(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  const stamp = `${d.getUTCFullYear()}${p(d.getUTCMonth() + 1)}${p(d.getUTCDate())}-${p(d.getUTCHours())}${p(d.getUTCMinutes())}${p(d.getUTCSeconds())}`;
  const rand = Math.random().toString(16).slice(2, 8).padEnd(6, "0");
  return `job-${stamp}-${rand}`;
}

export interface FrontMatter {
  meta: Record<string, any>;
  body: string;
}

export function parseFrontMatter(text: string): FrontMatter {
  const meta: Record<string, any> = {};
  let body = text || "";
  if (body.startsWith("---")) {
    const parts = body.split("---");
    if (parts.length >= 3) {
      const header = parts[1];
      body = parts.slice(2).join("---").replace(/^\n+/, "");
      for (const rawLine of header.split("\n")) {
        const line = rawLine.trim();
        if (!line || line.startsWith("#") || !line.includes(":")) continue;
        const idx = line.indexOf(":");
        const key = line.slice(0, idx).trim();
        let value: any = line.slice(idx + 1).trim().replace(/^["']|["']$/g, "");
        if (value.startsWith("[") && value.endsWith("]")) {
          value = value
            .slice(1, -1)
            .split(",")
            .map((v: string) => v.trim().replace(/^["']|["']$/g, ""))
            .filter(Boolean);
        } else if (value === "true" || value === "false") {
          value = value === "true";
        } else if (/^-?\d+$/.test(value)) {
          value = parseInt(value, 10);
        } else if (/^-?\d+\.\d+$/.test(value)) {
          value = parseFloat(value);
        }
        meta[key] = value;
      }
    }
  }
  return { meta, body: body.trim() };
}

export function downloadBlob(blob: Blob, filename: string): void {
  // In the Android WebView a native bridge saves the file.
  const bridge = (window as any).AndroidDownloader;
  if (bridge && typeof bridge.saveBase64 === "function") {
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = String(reader.result || "");
      const b64 = dataUrl.split(",")[1] || "";
      bridge.saveBase64(filename, blob.type || "application/octet-stream", b64);
    };
    reader.readAsDataURL(blob);
    return;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      ta.remove();
      return true;
    } catch {
      return false;
    }
  }
}
