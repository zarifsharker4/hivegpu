import type { ArtifactEntry, Conn } from "./types";
import { b64ToBytes, bytesToB64 } from "./helpers";

async function errMsg(res: Response): Promise<string> {
  try {
    const data = await res.json();
    return data?.message || res.statusText;
  } catch {
    return res.statusText;
  }
}

export interface DirItem {
  name: string;
  path: string;
  sha: string;
  size: number;
  type: string;
}

/** Browser-side GitHub REST client. The token stays in this browser and goes only to github.com. */
export class GitHubClient {
  constructor(public conn: Conn) {}

  private headers(raw = false): Record<string, string> {
    return {
      Authorization: `Bearer ${this.conn.token}`,
      Accept: raw ? "application/vnd.github.raw+json" : "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
    };
  }

  private api(path: string): string {
    return `https://api.github.com/repos/${this.conn.owner}/${this.conn.repo}${path}`;
  }

  private async request(method: string, path: string, body?: any): Promise<{ status: number; data: any }> {
    const res = await fetch(this.api(path), {
      method,
      headers: { ...this.headers(), ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    if (res.status === 404) return { status: 404, data: null };
    let data: any = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    if (!res.ok) throw new Error(`GitHub ${res.status}: ${data?.message || res.statusText}`);
    return { status: res.status, data };
  }

  async getFileRaw(path: string): Promise<{ bytes: Uint8Array; sha: string } | null> {
    const res = await fetch(this.api(`/contents/${path}`), { headers: this.headers(), cache: "no-store" });
    if (res.status === 404) return null;
    if (!res.ok) throw new Error(`GitHub ${res.status}: ${await errMsg(res)}`);
    const data = await res.json();
    if (Array.isArray(data)) throw new Error(`${path} is a directory`);
    let bytes: Uint8Array;
    if (data.encoding === "base64" && data.content) {
      bytes = b64ToBytes(data.content);
    } else if (data.size === 0) {
      bytes = new Uint8Array(0);
    } else {
      const rawRes = await fetch(this.api(`/contents/${path}`), { headers: this.headers(true), cache: "no-store" });
      if (!rawRes.ok) throw new Error(`GitHub ${rawRes.status}: could not read ${path}`);
      bytes = new Uint8Array(await rawRes.arrayBuffer());
    }
    return { bytes, sha: data.sha };
  }

  async getText(path: string): Promise<string | null> {
    const found = await this.getFileRaw(path);
    if (!found) return null;
    return new TextDecoder().decode(found.bytes);
  }

  async getJson<T>(path: string, fallback: T): Promise<{ value: T; sha: string | null }> {
    const found = await this.getFileRaw(path);
    if (!found) return { value: fallback, sha: null };
    const text = new TextDecoder().decode(found.bytes);
    if (!text.trim()) return { value: fallback, sha: found.sha };
    try {
      return { value: JSON.parse(text) as T, sha: found.sha };
    } catch {
      return { value: fallback, sha: found.sha };
    }
  }

  async putFile(path: string, content: string | Uint8Array, message: string, sha?: string): Promise<void> {
    const bytes = typeof content === "string" ? new TextEncoder().encode(content) : content;
    const body: any = { message, content: bytesToB64(bytes) };
    if (sha) body.sha = sha;
    await this.request("PUT", `/contents/${path}`, body);
  }

  async updateJson<T>(path: string, updater: (current: T | null) => T, message: string): Promise<T> {
    for (let attempt = 0; attempt < 3; attempt++) {
      const { value, sha } = await this.getJson<T | null>(path, null);
      const next = updater(value);
      try {
        await this.putFile(path, JSON.stringify(next, null, 2) + "\n", message, sha ?? undefined);
        return next;
      } catch (err) {
        if (attempt === 2) throw err;
        await new Promise((r) => setTimeout(r, 400 * (attempt + 1)));
      }
    }
    throw new Error("Could not update " + path);
  }

  async createOnly(path: string, value: any, message: string): Promise<boolean> {
    const existing = await this.getFileRaw(path);
    if (existing) return false;
    try {
      await this.putFile(path, JSON.stringify(value, null, 2) + "\n", message);
      return true;
    } catch {
      return false;
    }
  }

  async deleteFile(path: string, message: string): Promise<boolean> {
    const existing = await this.getFileRaw(path);
    if (!existing) return false;
    await this.request("DELETE", `/contents/${path}`, { message, sha: existing.sha });
    return true;
  }

  async listDir(path: string): Promise<DirItem[]> {
    const res = await this.request("GET", `/contents/${path}`);
    if (res.status === 404 || !res.data) return [];
    const data = res.data;
    const items = Array.isArray(data) ? data : [data];
    return items.map((d: any) => ({
      name: d.name,
      path: d.path,
      sha: d.sha,
      size: d.size || 0,
      type: d.type,
    }));
  }

  async ensureRelease(tag: string): Promise<any> {
    const res = await this.request("GET", `/releases/tags/${tag}`);
    if (res.status === 200 && res.data) return res.data;
    try {
      const created = await this.request("POST", `/releases`, {
        tag_name: tag,
        name: "HiveGPU artifacts",
        body: "Large files from the HiveGPU workspace. They are too big for the git repo.",
      });
      return created.data;
    } catch {
      const again = await this.request("GET", `/releases/tags/${tag}`);
      return again.data;
    }
  }

  async listReleaseAssets(tag: string): Promise<ArtifactEntry[]> {
    const res = await this.request("GET", `/releases/tags/${tag}`);
    if (res.status !== 200 || !res.data) return [];
    return (res.data.assets || []).map((a: any) => ({
      backend: "release" as const,
      release_tag: tag,
      asset: a.name,
      asset_id: a.id,
      url: a.browser_download_url,
      size: a.size,
      created_at: a.created_at,
    }));
  }

  async uploadReleaseAsset(tag: string, filename: string, blob: Blob): Promise<any> {
    const release = await this.ensureRelease(tag);
    const url = `https://uploads.github.com/repos/${this.conn.owner}/${this.conn.repo}/releases/${release.id}/assets?name=${encodeURIComponent(filename)}`;
    const send = () =>
      fetch(url, {
        method: "POST",
        headers: {
          Authorization: `Bearer ${this.conn.token}`,
          "Content-Type": "application/octet-stream",
          Accept: "application/vnd.github+json",
        },
        body: blob,
      });
    let res: Response;
    try {
      res = await send();
    } catch {
      throw new Error(
        "The browser could not upload to GitHub Releases (network or CORS). Download the file and run: hivegpu upload <file>"
      );
    }
    if (res.status === 422) {
      const rel = (await this.request("GET", `/releases/${release.id}`)).data;
      for (const asset of rel?.assets || []) {
        if (asset.name === filename) await this.request("DELETE", `/releases/assets/${asset.id}`);
      }
      res = await send();
    }
    if (!res.ok) throw new Error(`Release upload failed (${res.status}): ${await errMsg(res)}`);
    return res.json();
  }

  async downloadArtifact(entry: ArtifactEntry): Promise<Blob> {
    if (entry.backend === "repo") {
      const found = await this.getFileRaw(entry.path || "");
      if (!found) throw new Error("File not found in the repo");
      return new Blob([found.bytes as unknown as BlobPart]);
    }
    if (entry.backend === "release") {
      if (entry.asset_id != null) {
        const res = await fetch(this.api(`/releases/assets/${entry.asset_id}`), {
          headers: { Authorization: `Bearer ${this.conn.token}`, Accept: "application/octet-stream" },
        });
        if (!res.ok) throw new Error(`Download failed (${res.status})`);
        return res.blob();
      }
      if (entry.url) {
        const res = await fetch(entry.url, { headers: { Authorization: `Bearer ${this.conn.token}` } });
        if (!res.ok) throw new Error(`Download failed (${res.status})`);
        return res.blob();
      }
    }
    if (entry.backend === "huggingface" && entry.url) {
      const res = await fetch(entry.url, {
        headers: this.conn.hfToken ? { Authorization: `Bearer ${this.conn.hfToken}` } : {},
      });
      if (!res.ok) throw new Error(`Hugging Face download failed (${res.status})`);
      return res.blob();
    }
    throw new Error("Unknown artifact location");
  }
}
