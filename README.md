# XONE Studio registry

Themes, skills, sample packs and plug-ins that [XONE Studio](https://github.com/xonevn-ai) installs
from **Settings ▸ Downloads**, and the sample projects of **File ▸ Sample projects**. One repository,
one GitHub Pages site, five indexes:

| Kind | Index XONE Studio reads | Source in this repo | Entries |
|---|---|---|---|
| Themes | `https://xonevn-ai.github.io/xone-studio-registry/themes/index.json` | `themes/themes/<id>.json` | one theme file each |
| Skills | `https://xonevn-ai.github.io/xone-studio-registry/skills/index.json` | `skills/<kind>/<id>/SKILL.md` | one folder each |
| Sample packs | `https://xonevn-ai.github.io/xone-studio-registry/samples/index.json` | `samples/packs/<id>.json` | one manifest each |
| Plug-ins | `https://xonevn-ai.github.io/xone-studio-registry/plugins/index.json` | `plugins/plugins/<id>.json` | one manifest each |
| Sample projects | `https://xonevn-ai.github.io/xone-studio-registry/projects/index.json` | `projects/packs/<id>.json` | one manifest each; the zip is a release asset here |

The app downloads only these files (cached for a day, used offline). Plug-ins and sample packs
then download straight from where their authors publish them (VSCO 2 Community Edition and
Salamander Grand Piano from [releases here](https://github.com/xonevn-ai/xone-studio-registry/releases)); skill archives are served from
this site (`skills/archives/<id>-<version>.zip`).

**Based on Nota's registries.** Everything here started as a copy of
[nota-themes-registry](https://github.com/nota-daw/nota-themes-registry),
[nota-skill-registry](https://github.com/nota-daw/nota-skill-registry) (CC-BY-4.0),
[nota-samples-registry](https://github.com/nota-daw/nota-samples-registry) and
[nota-plugins-registry](https://github.com/nota-daw/nota-plugins-registry), © Nota DAW Team and
contributors. [NOTICE](NOTICE) names the commit of each and what XONE changed.

## Build and check

Python 3.10+ with the standard library only:

```sh
python3 tools/build.py --out dist          # validates everything, writes dist/<kind>/index.json
python3 tools/xone_text.py check           # every text calls the app XONE Studio
python3 themes/scripts/registry.py validate
python3 skills/tools/check.py
python3 samples/scripts/registry.py validate
python3 plugins/scripts/registry.py validate
python3 plugins/scripts/registry.py verify <id>    # download, hash, unpack, find the bundles (.dmg/.pkg: macOS)
python3 samples/scripts/registry.py verify <id>
python3 projects/scripts/registry.py verify <id>    # download the newest zip, hash it, check it as the app unpacks it
```

`publish.yml` builds from `main` and deploys `dist/` to Pages (one-time setup: Settings ▸ Pages ▸
Source: GitHub Actions). `validate.yml` runs the checks on every pull request and verifies the
plug-ins and packs it touches; `weekly.yml` re-downloads every pinned asset and lists newer
upstream releases. Actions are pinned to commit SHAs.

### Reading the indexes with the app's own code

`tools/app-check` is a small console program that loads a built XONE Studio's DLLs and runs the
app's readers on `dist/`: `ThemeRegistry` plus the theme-file validator and the check the
Downloads card makes, `SkillStore` (and `SkillLibrary` for installed skills), `SampleStore`,
`PluginStore` / `RegistryIndex` for Windows, macOS and Linux keys.

```sh
python3 tools/build.py --out dist
export NOTA_DATA_DIR="$(mktemp -d)"           # never the real XONE Studio data folder
cd tools/app-check
dotnet build -c Release -p:XoneAppBin=<Xone-Studio-Desktop>/src/managed/Nota.App/bin/Release/net10.0 -o out
cp -rn <same folder>/. out/                   # the app's dependencies next to the checker
dotnet out/AppCheck.dll check ../../dist            # list every index
dotnet out/AppCheck.dll check ../../dist --install  # also install + remove: all skills, one theme, the smallest pack, one plug-in
dotnet out/AppCheck.dll catalogue                   # colour tokens -> themes/catalogue.json
```

To try the registry in the app before it points here, set `NOTA_THEME_REGISTRY`,
`NOTA_SKILL_REGISTRY`, `NOTA_SAMPLE_REGISTRY` and `NOTA_PLUGIN_REGISTRY` to the four index URLs
(or to local `dist/<kind>/index.json` paths).

## Formats (as XONE Studio reads them)

Every index is `{"schema": 1, "generated": "…", "<list>": [...]}`. A schema other than 1 makes
the app refuse the whole index; one malformed entry is skipped and the rest still show. Ids are
`[a-z0-9-]` only (the app refuses anything else, since an id becomes a folder name).

**Downloads** (skills, packs, plug-ins) carry `url`, `size` and `sha256`. The app streams the
download, stops as soon as it passes `size` bytes, and refuses it unless it is exactly `size`
bytes with that sha256 (lower-case hex) — before anything is unpacked. Paths inside an archive
(`root`, `inner`, `bundles`) must stay inside it. The registry tools also require `https` URLs on
hosts whose files don't change: a GitHub release asset, a GitHub tag/commit archive or an
archive.org file; never a "latest" or nightly release.

### themes/index.json

`{"themes": [{"id", "name", "kind", "theme": {<theme file>}}]}`. The theme file is the one the app
writes into its themes folder: `formatVersion` 1–3, `id` (= file name), `name` (≤ 40 characters),
`kind` dark|light, `colors` with **exactly** the tokens in [`themes/catalogue.json`](themes/catalogue.json)
(122 in XONE Studio 0.1.0) as `#RRGGBB` (translucent `#AARRGGBB` only for the eight tokens listed
there), and optionally `font` / `radius` (formats 2 and 3). The app validates each theme again
and hides one that fails, that is over 256 KB, whose id differs from the entry's, or that takes a
built-in id (`studio-dark`, `studio-light`, `ember-graphite`, `ember-paper`, `system`).
Readability pairings below their minimum are shown as warnings on the card. XONE's own themes
(`xone-*`) come first.

### skills/index.json

`{"skills": [{"id", "kind", "version", "title", "summary", "tags", "targets", "requires": {"plugins", "packs"},
"license", "author", "notice", "url", "size", "sha256"}]}`. `kind` is device|plugin|genre|workflow; an entry
without a version, with a size over 2 MB or a sha256 that isn't 64 characters is skipped. The
archive is a zip of the skill folder: only `.md`, `.json`, `.txt`, no hidden files, links or
escaping paths, ≤ 256 KB a file and 1 MB in all, and a `SKILL.md` at the root whose front matter
`name:` is the id. The format is the Agent Skills `SKILL.md` with XONE Studio's keys — see
`skills/CONTRIBUTING.md` and the contract in the app (`specs/143-mcp-skill-registry/contracts/skill-format.md`).
Archives are stored (no compression) with fixed timestamps, so the same files give the same bytes:
**a changed skill needs a new `version`** (the check enforces it on pull requests). `publish.py`
adds a `NOTICE.txt` to every archive (author, licence link, and for skills listed in
`skills/upstream.json` their Nota source commit and "Modified by XONE") and the same text as the
entry's `notice` (an extra key the app ignores). The skills from Nota are at 1.0.1, one above the
1.0.0 they had there: the app uses an installed skill in place of its built-in one when the
installed version is the same or higher (and, for a device skill, written for the device version
installed); a registry entry whose version the built-in skill already has is shown as built in.

Device skills (`skills/devices/`) mirror the app's built-in ones; genre, plug-in and workflow
skills name built-in devices by their skill id in backticks (`nota-keys`, `nota-eq-8.band[2].gainDb`)
— ids keep the `nota-` prefix the engine uses, while texts call the devices by their own word
(Volt, EQ-8) as the app shows them.

### samples/index.json

`{"packs": [manifest…]}` — a manifest is `id`, `name`, `author`, `description` (≤ 200), `source`
(the author's page), `license`, `attribution` (required for CC-BY*/MIT), `kind`
(one-shots|loops|multisample|mixed), optional `homepage`, `tags`, `notes`, `preview`, `bpm`, `key`,
and `versions` newest first; the app installs `versions[0].asset`: `url`, `sha256`, `size`,
`archive` (zip|tar, else taken from the URL), optional `root`, `files` (audio files installed:
wav, flac, mp3), `unpackedSize` (bytes installed: the audio plus docs and mappings) and `formats`.
The app checks free space from `size` and `unpackedSize` before downloading.

### plugins/index.json

`{"plugins": [manifest…]}` — `id`, `name`, `developer`, `description`, `kind`
(instrument|effect|midi|bundle), `license` (SPDX), `repo`, optional `homepage`, `tags`, `notes`,
`provides` (`{"format": "VST3", "name": …}` exactly as the plug-in scan reports it — the app offers
the install when a project misses that plug-in), and `versions` newest first. `versions[0].assets`
is keyed by platform: `windows-x64`, `windows-arm64`, `macos-arm64`, `macos-x64`,
`macos-universal`, `linux-x64`, `linux-arm64`. The app picks the asset of its own process
architecture (`macos-<cpu>` before `macos-universal`); each asset has `url`, `sha256`, `size`,
`archive` (zip|tar|dmg|pkg|deb, else taken from the URL; `.dmg`/`.pkg` only on macOS), optional
`inner` (a nested archive, e.g. a `.pkg` in a `.dmg`) and `bundles` (the `.vst3` paths to copy).
Installers (`.exe`, `.msi`) are never run, so a platform that only ships one has no asset.

### projects/index.json

`{"projects": [manifest…]}` — a sample project is a song from XONE's catalogue as a XONE Studio
project with its stems (~150 MB). A manifest is `id`, `title` and `description` and `terms` (each
`{"en": …, "vi": …}`; the app shows the interface language; `terms` say what the user may do with the
song), `artist`, `genre`, `bpm`, `key` (`G major`, `F# minor`), `preview` (an https `.mp3`), optional
`cover` (an https image), `minAppVersion` (older apps show the entry but don't download it) and
`versions` newest first. The app downloads `versions[0].asset`: `url` (a `.zip` attached to a release
of this repository: git can't hold files over 100 MB), `sha256`, `size`, `root` (the one folder at
the top of the zip, ASCII, ending in `.xone`, with `project.json` in it), `files` and `unpackedSize`
(every file in the zip and their total bytes; the app refuses a zip that holds more, links, or paths
outside `root`). `python3 projects/scripts/registry.py inspect <zip>` prints the asset block. CI runs `verify` on the projects a change touches (download, size, sha256, the checks of `inspect`, root/files/unpackedSize).
A song is listed only once XONE has cleared it for public release.

## Adding an entry

One pull request per entry or small group; CI must pass and a maintainer reviews it.

- **Theme:** add `themes/themes/<id>.json` (the file XONE Studio wrote into its themes folder) and run
  `python3 themes/scripts/registry.py validate`. Keep text readable on its surfaces. XONE's themes
  are made with `themes/scripts/xone_themes.py` from the app's built-in themes.
- **Skill:** see [skills/CONTRIBUTING.md](skills/CONTRIBUTING.md); run `python3 skills/tools/check.py`.
- **Sample pack:** `python3 samples/scripts/add.py owner/repo …` drafts a manifest from a GitHub release,
  or `python3 samples/scripts/registry.py inspect <url>` prints the asset block for any archive; then
  `validate` and `verify <id>`. Rejected candidates go in `samples/CANDIDATES.md` with the reason.
- **Plug-in:** `python3 plugins/scripts/add.py owner/repo` drafts it from the latest stable release, or
  `python3 plugins/scripts/registry.py inspect <url>`; then `validate` and `verify <id>` (macOS for
  `.dmg`/`.pkg`). See `plugins/CANDIDATES.md` for what was left out.

Texts are written as for XONE Studio. `python3 tools/xone_text.py apply` rewrites a text copied from
Nota (the app's name; devices by their own word) and leaves credit lines alone.

## What gets in (licences)

- **Plug-ins:** open source under an OSI-approved licence (the list is `LICENSES` in
  `plugins/scripts/registry.py`), public source code, VST3, an archive rather than an installer,
  a stable release tag, useful on its own.
- **Sample packs:** usable in any music, commercial included — CC0-1.0, CC-BY-3.0/4.0,
  CC-BY-SA-3.0/4.0, Unlicense or MIT; no NC/ND, no "personal use only". CC-BY and MIT packs carry an
  `attribution` line the app shows. Recorded or synthesised by the author; no rips of other
  libraries, ROMs or records. A download behind a form or login is not listed.
- **Skills:** CC-BY-4.0 or CC0-1.0, your own words (no text copied from manuals or other sites),
  text and data only.
- **Themes:** your own work. Themes from the Nota registry are CC0-1.0; XONE's themes are
  CC-BY-4.0 (c) XONE and contributors; themes contributed here are CC-BY-4.0 (c) their
  contributors unless the contribution says CC0-1.0 (LICENSE, point 1).
- Every plug-in and pack keeps its own licence and authors; the git tree holds only the
  manifests, never the files.

## Licence

See [LICENSE](LICENSE): XONE's own contributions (its themes, edits and selection) CC-BY-4.0,
XONE's scripts MIT, skills CC-BY-4.0 from Nota, and the data from the other Nota registries
credited in [NOTICE](NOTICE) and not relicensed by XONE.

---

**Tóm tắt (tiếng Việt).** Kho trực tuyến của XONE Studio: giao diện, kỹ năng, gói mẫu âm thanh,
plug-in. Dựa trên bốn kho của Nota (ghi công trong NOTICE), đổi tên sản phẩm thành XONE Studio,
bỏ các mục tải không còn đúng, thêm giao diện theo nhận diện XONE. Mỗi plug-in và gói mẫu giữ
giấy phép, tác giả riêng; kho chỉ chứa mô tả và đường dẫn tải, không chứa tệp.
