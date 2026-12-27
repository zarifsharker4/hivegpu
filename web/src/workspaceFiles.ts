import { GitHubWorkspaceCore, nowIso } from "./workspace";
import type { WorkspaceAdapter } from "./adapter";
import { parseFrontMatter, safeName, slug, SMALL_LIMIT } from "./helpers";
import type { ArtifactEntry, Conn, FileView, Heartbeat, JobDoc, JobSpec, SkillInfo } from "./types";

/** Full workspace adapter for a real private repo. */
export class GitHubWorkspace extends GitHubWorkspaceCore implements WorkspaceAdapter {
  constructor(conn: Conn) {
    super(conn);
  }

  async listFiles(): Promise<FileView[]> {
    const [small, links] = await Promise.all([this.gh.listDir("files"), this.gh.listDir("files/.links")]);
    const out: FileView[] = [];
    for (const i of small) {
      if (i.type !== "file" || i.name === ".gitkeep") continue;
      out.push({ name: i.name, size: i.size, backend: "repo", path: `files/${i.name}` });
    }
    for (const l of links) {
      if (l.type !== "file" || !l.name.endsWith(".json")) continue;
      try {
        const f = await this.gh.getFileRaw(l.path);
        if (!f) continue;
        const entry = JSON.parse(new TextDecoder().decode(f.bytes)) as ArtifactEntry;
        out.push({ name: entry.name, size: entry.size || 0, backend: entry.backend, entry });
      } catch {
        // skip unreadable link files
      }
    }
    out.sort((a, b) => a.name.localeCompare(b.name));
    return out;
  }

  async deleteFile(name: string): Promise<void> {
    const clean = safeName(name);
    await this.gh.deleteFile(`files/${clean}`, `files: delete ${clean} from dashboard`);
    await this.gh.deleteFile(`files/.links/${clean}.json`, `files: delete link ${clean} from dashboard`);
  }

  async saveTextFile(name: string, text: string): Promise<void> {
    const clean = safeName(name);
    await this.gh.putFile(`files/${clean}`, text, `files: upload ${clean} from dashboard`);
    await this.gh.deleteFile(`files/.links/${clean}.json`, `files: remove old link ${clean}`);
  }

  async uploadFile(name: string, blob: Blob): Promise<string> {
    const clean = safeName(name);
    if (blob.size <= SMALL_LIMIT) {
      const bytes = new Uint8Array(await blob.arrayBuffer());
      await this.gh.putFile(`files/${clean}`, bytes, `files: upload ${clean} from dashboard`);
      await this.gh.deleteFile(`files/.links/${clean}.json`, `files: remove old link ${clean}`);
      return `files/${clean}`;
    }
    // Big file: upload to the repo's Releases (tag artifacts) and keep a small pointer in files/.links/.
    const assetName = `files--${clean}`;
    const asset = await this.gh.uploadReleaseAsset("artifacts", assetName, blob);
    const entry: ArtifactEntry = {
      name: clean,
      backend: "release",
      release_tag: "artifacts",
      asset: assetName,
      asset_id: asset.id,
      url: asset.browser_download_url,
      size: blob.size,
      created_at: nowIso(),
      note: "Uploaded from the dashboard. Too big for the git repo, stored as a GitHub Release asset.",
    };
    await this.gh.putFile(
      `files/.links/${clean}.json`,
      JSON.stringify(entry, null, 2) + "\n",
      `files: link big file ${clean} to release asset`
    );
    await this.gh.deleteFile(`files/${clean}`, `files: remove small copy of ${clean}`);
    return `release:${assetName}`;
  }

  async listSkills(): Promise<SkillInfo[]> {
    const dirs = (await this.gh.listDir("skills")).filter((i) => i.type === "dir");
    const skills: SkillInfo[] = [];
    for (const d of dirs) {
      try {
        const items = await this.gh.listDir(`skills/${d.name}`);
        const files = items.filter((i) => i.type === "file").map((i) => i.name);
        let readme = "";
        if (files.includes("SKILL.md")) readme = (await this.gh.getText(`skills/${d.name}/SKILL.md`)) || "";
        const { meta, body } = parseFrontMatter(readme);
        const firstLine = body.split("\n").find((l) => l.trim() && !l.startsWith("#")) || "";
        skills.push({
          name: String(meta.name || d.name),
          description: String(meta.description || firstLine),
          meta: { ...meta, folder: d.name },
          files,
          readme,
        });
      } catch {
        // skip unreadable skill folders
      }
    }
    skills.sort((a, b) => a.name.localeCompare(b.name));
    return skills;
  }

  async saveSkill(name: string, description: string, body: string): Promise<void> {
    const clean = safeName(name).toLowerCase();
    const text = body.trim();
    const content = text.startsWith("---")
      ? text + "\n"
      : `---\nname: ${clean}\ndescription: ${description.replace(/\n/g, " ").trim()}\n---\n\n${text}\n`;
    await this.gh.putFile(`skills/${clean}/SKILL.md`, content, `skills: save ${clean} from dashboard`);
  }

  async listOutputs(): Promise<ArtifactEntry[]> {
    const outputs: ArtifactEntry[] = [];
    const dirs = (await this.gh.listDir("outputs")).filter((i) => i.type === "dir");
    for (const d of dirs) {
      const manifest = await this.gh.getText(`outputs/${d.name}/manifest.json`);
      if (manifest) {
        try {
          const parsed = JSON.parse(manifest);
          const list: ArtifactEntry[] = Array.isArray(parsed) ? parsed : parsed?.files || [];
          for (const e of list) outputs.push({ ...e, job_id: e.job_id || d.name });
        } catch {
          // ignore a broken manifest
        }
      }
      const items = await this.gh.listDir(`outputs/${d.name}`);
      for (const i of items) {
        if (i.type !== "file" || i.name === "manifest.json") continue;
        outputs.push({ job_id: d.name, name: i.name, backend: "repo", path: i.path, size: i.size });
      }
    }
    const assets = await this.gh.listReleaseAssets("artifacts");
    for (const a of assets) {
      const asset = a.asset || "";
      if (asset.startsWith("files--")) {
        outputs.push({ ...a, job_id: undefined, name: asset.slice("files--".length), note: "Workspace file stored as a GitHub Release asset" });
      } else if (asset.startsWith("outputs--")) {
        const rest = asset.slice("outputs--".length);
        const cut = rest.indexOf("--");
        outputs.push({
          ...a,
          job_id: cut >= 0 ? rest.slice(0, cut) : "",
          name: cut >= 0 ? rest.slice(cut + 2) : rest,
          note: "GitHub Release asset (big output)",
        });
      }
    }
    const seen = new Set<string>();
    const result: ArtifactEntry[] = [];
    for (const o of outputs) {
      const key =
        o.backend === "release" ? `rel:${o.asset}` : `${o.backend}:${o.path || o.url || o.name}`;
      if (seen.has(key)) continue;
      seen.add(key);
      result.push(o);
    }
    return result;
  }

  async download(entry: ArtifactEntry): Promise<Blob> {
    return this.gh.downloadArtifact(entry);
  }

  async addAccount(provider: string, label: string, id: string): Promise<Heartbeat> {
    const accId = slug(id || `${provider}-${label}`);
    const rec = {
      id: accId,
      provider: provider || "colab",
      label: label || accId,
      created_at: nowIso(),
      note: "Added from the dashboard. The worker notebook registers the account when it runs.",
    };
    await this.gh.updateJson<any[]>(
      "state/accounts.json",
      (current) => {
        const list = Array.isArray(current) ? current : [];
        const rest = list.filter((a: any) => a && a.id !== accId);
        return [...rest, rec];
      },
      `accounts: add ${accId} (${rec.provider}) from dashboard`
    );
    return { account: accId, provider: rec.provider, label: rec.label, status: "offline", updated_at: "", created_at: rec.created_at };
  }
}
