// SPDX-License-Identifier: MIT
// Copyright (c) 2026 XONE and contributors.
//
// Reads the built registry (dist/) with XONE Studio's own readers — ThemeRegistry + the theme-file
// validator, SkillStore + SkillLibrary, SampleStore, PluginStore — the classes the app uses, loaded
// from a built app's DLLs. Nothing here re-implements a rule.
//
//   dotnet run -- catalogue                    print the colour-token catalogue + translucent tokens as JSON
//   dotnet run -- themes <file.json>...        validate theme files, print problems and warnings
//   dotnet run -- check <dist> [--install]     list every index; with --install, install and remove
//                                              one entry of each kind (downloads from the index URLs)
//
// NOTA_DATA_DIR must point at an empty temporary folder: the stores write there, never to the
// user's own XONE Studio data.

using System.Reflection;
using System.Runtime.InteropServices;
using System.Text.Json;
using Nota.Application;
using Nota.Application.Themes;
using Nota.Infrastructure;

static class Program
{
    static readonly Type Themes = typeof(Nota.App.App).Assembly.GetType("Nota.App.NotaThemes", throwOnError: true)!;
    static IReadOnlyList<string> Catalogue => (IReadOnlyList<string>)Themes.GetProperty("CatalogueList")!.GetValue(null)!;
    static IReadOnlySet<string> Alpha => (IReadOnlySet<string>)Themes.GetField("AlphaTokens")!.GetValue(null)!;
    static bool IsBuiltIn(string id) => (bool)Themes.GetMethod("IsBuiltIn")!.Invoke(null, [id])!;

    static int Main(string[] args)
    {
        if (args.Length == 0) { Console.WriteLine("usage: catalogue | themes <file>... | check <dist> [--install]"); return 2; }
        return args[0] switch
        {
            "catalogue" => PrintCatalogue(),
            "themes" => ValidateFiles(args[1..]),
            "check" => Check(args[1], args.Contains("--install")).GetAwaiter().GetResult(),
            _ => 2,
        };
    }

    static int PrintCatalogue()
    {
        Console.WriteLine(JsonSerializer.Serialize(new { tokens = Catalogue, translucent = Alpha.OrderBy(x => x, StringComparer.Ordinal) },
            new JsonSerializerOptions { WriteIndented = true }));
        return 0;
    }

    static int ValidateFiles(string[] files)
    {
        int bad = 0;
        foreach (var f in files)
        {
            var v = ThemeFile.Validate(File.ReadAllText(f), Catalogue, Alpha);
            Console.WriteLine($"{Path.GetFileName(f)}: {(v.IsValid ? "valid" : "INVALID")}, {v.Problems.Count} problem(s), {v.Warnings.Count} warning(s)");
            foreach (var p in v.Problems) Console.WriteLine($"  problem {p.Rule} {p.Field}: {p.Message}");
            foreach (var w in v.Warnings) Console.WriteLine($"  warning {w.Pairing} {string.Join("/", w.Tokens)} {w.Measured} < {w.Minimum}");
            if (!v.IsValid) bad++;
        }
        return bad == 0 ? 0 : 1;
    }

    static string DataDir()
    {
        var d = Environment.GetEnvironmentVariable("NOTA_DATA_DIR");
        if (string.IsNullOrEmpty(d)) throw new InvalidOperationException("Set NOTA_DATA_DIR to an empty temporary folder first.");
        Directory.CreateDirectory(d);
        return d;
    }

    static async Task<int> Check(string dist, bool install)
    {
        var data = DataDir();
        int failures = 0;
        void Fail(string what) { failures++; Console.WriteLine("FAIL " + what); }

        // ---- themes: ThemeRegistry.FetchAsync, then the card's own test (PreferencesWindow.ThemeRegistry.cs):
        // size, validator, id matches the entry, not a built-in id.
        var themeIndex = Path.Combine(dist, "themes", "index.json");
        var themes = await new ThemeRegistry(Path.Combine(data, "theme-store"), themeIndex).FetchAsync();
        int shown = 0, warned = 0;
        foreach (var t in themes)
        {
            var v = t.Json.Length <= ThemeFile.MaxFileBytes ? ThemeFile.Validate(t.Json, Catalogue, Alpha) : null;
            bool ok = v?.Theme is { } parsed && v.IsValid && parsed.Id == t.Id && !IsBuiltIn(parsed.Id);
            if (ok) { shown++; if (v!.Warnings.Count > 0) warned++; }
            else Fail($"theme {t.Id}: skipped by the app ({(v is null ? "too large" : string.Join("; ", v.Problems.Select(p => p.Message)))})");
        }
        Console.WriteLine($"themes: {themes.Count} in index, {shown} shown by the app, {warned} with readability warnings; first: {string.Join(", ", themes.Take(4).Select(t => t.Id))}");
        if (install && themes.Count > 0)
        {
            // Install as the card does: the validated theme in the app's own layout, into <data>/Themes.
            var t = themes[0];
            var v = ThemeFile.Validate(t.Json, Catalogue, Alpha);
            var folder = Path.Combine(data, "Themes");
            Directory.CreateDirectory(folder);
            var file = Path.Combine(folder, t.Id + ".json");
            File.WriteAllText(file, ThemeFile.Write(v.Theme!, Catalogue));
            var scan = ThemeFolder.Scan(folder, Catalogue, Alpha, IsBuiltIn, null);
            bool loaded = scan.Loaded.Any(e => e.Validation.Theme?.Id == t.Id);
            File.Delete(file);
            bool gone = !ThemeFolder.Scan(folder, Catalogue, Alpha, IsBuiltIn, null).Loaded.Any();
            Console.WriteLine($"themes: install {t.Id} -> loaded by the themes folder: {loaded}; removed: {gone}");
            if (!loaded || !gone) Fail("theme install/remove");
        }

        // ---- skills
        var skillIndex = Path.Combine(dist, "skills", "index.json");
        var skillRoot = Path.Combine(data, "skills");
        var skills = new SkillStore(skillRoot, install ? LocalSkillIndex(dist) : skillIndex);
        var listing = await skills.FetchAsync();
        int rawSkills = JsonDocument.Parse(File.ReadAllText(skillIndex)).RootElement.GetProperty("skills").GetArrayLength();
        Console.WriteLine($"skills: {rawSkills} in index, {listing.Skills.Count} accepted by SkillStore.Parse; kinds: "
            + string.Join(", ", listing.Skills.GroupBy(s => s.Kind).Select(g => $"{g.Key} {g.Count()}")));
        if (listing.Skills.Count != rawSkills) Fail("skills dropped by the app's parser");
        if (install)
        {
            int installed = 0;
            foreach (var s in listing.Skills)
            {
                try { await skills.InstallAsync(s); installed++; }
                catch (StoreException e) { Fail($"skill {s.Id}: {e.Message}"); }
            }
            using var lib = new Nota.Mcp.Skills.SkillLibrary(skillRoot);
            var problems = lib.Problems;
            foreach (var (id, list) in problems) Fail($"skill {id} installed but the skill library refuses it: {string.Join("; ", list)}");
            int removed = 0;
            foreach (var s in listing.Skills) { skills.Remove(s.Id); removed++; }
            Console.WriteLine($"skills: installed {installed}/{listing.Skills.Count} with SkillStore.InstallAsync, skill library problems: {problems.Count}, "
                + $"removed {removed}, left installed: {skills.Installed.Count}");
        }

        // ---- samples
        var sampleIndex = Path.Combine(dist, "samples", "index.json");
        var samplesFolder = Path.Combine(data, "Samples");
        var samples = new SampleStore(Path.Combine(data, "sample-store"), () => samplesFolder, sampleIndex);
        var packs = await samples.FetchAsync();
        int rawPacks = JsonDocument.Parse(File.ReadAllText(sampleIndex)).RootElement.GetProperty("packs").GetArrayLength();
        Console.WriteLine($"samples: {rawPacks} in index, {packs.Count} accepted by SampleIndex.Parse");
        if (packs.Count != rawPacks) Fail("packs dropped by the app's parser");
        if (install && packs.Count > 0)
        {
            var p = packs.OrderBy(x => x.Asset.Size).First();
            try
            {
                await samples.InstallAsync(p);
                var inst = samples.Installed.Single(i => i.Id == p.Id);
                bool filesMatch = inst.Files == p.Asset.Files;
                samples.Uninstall(p.Id);
                Console.WriteLine($"samples: install {p.Id} ({p.Asset.Size} bytes) -> {inst.Files} audio files (index says {p.Asset.Files}); "
                    + $"removed: {!Directory.Exists(inst.Path)}");
                if (!filesMatch) Fail($"pack {p.Id}: file count differs from the index");
            }
            catch (StoreException e) { Fail($"pack {p.Id}: {e.Message}"); }
        }

        // ---- plugins
        var pluginIndex = Path.Combine(dist, "plugins", "index.json");
        int rawPlugins = JsonDocument.Parse(File.ReadAllText(pluginIndex)).RootElement.GetProperty("plugins").GetArrayLength();
        var json = File.ReadAllText(pluginIndex);
        foreach (var (os, arch) in new[] { (OSPlatform.Windows, Architecture.X64), (OSPlatform.OSX, Architecture.Arm64),
                                           (OSPlatform.OSX, Architecture.X64), (OSPlatform.Linux, Architecture.X64) })
        {
            var keys = RegistryIndex.PlatformKeys(os, arch);
            var parsed = RegistryIndex.Parse(json, keys);
            Console.WriteLine($"plugins [{string.Join("|", keys)}]: {parsed.Count}/{rawPlugins} accepted, {parsed.Count(x => x.Asset is not null)} installable");
            if (parsed.Count != rawPlugins) Fail("plugins dropped by the app's parser");
        }
        if (install)
        {
            var plugins = new PluginStore(Path.Combine(data, "plugins"), pluginIndex);
            var list = await plugins.FetchAsync();
            var pick = list.Where(x => x.Asset is { Archive: "zip" }).OrderBy(x => x.Asset!.Size).FirstOrDefault();
            if (pick is null) Fail("no installable plug-in for this computer");
            else
            {
                try
                {
                    await plugins.InstallAsync(pick);
                    var inst = plugins.Installed.Single(i => i.Id == pick.Id);
                    var dir = Path.Combine(plugins.PluginsDir, pick.Id);
                    bool present = inst.Bundles.All(b => Directory.Exists(Path.Combine(dir, b)) || File.Exists(Path.Combine(dir, b)));
                    plugins.Uninstall(pick.Id);
                    Console.WriteLine($"plugins: install {pick.Id} {pick.Version} ({pick.Asset!.Platform}, {pick.Asset.Size} bytes) -> bundles {string.Join(", ", inst.Bundles)} present: {present}; "
                        + $"removed: {!Directory.Exists(dir)}");
                    if (!present) Fail($"plugin {pick.Id}: bundles missing after install");
                }
                catch (StoreException e) { Fail($"plugin {pick.Id}: {e.Message}"); }
            }
        }

        Console.WriteLine(failures == 0 ? "OK: every index reads with XONE Studio's readers" : $"{failures} failure(s)");
        return failures == 0 ? 0 : 1;
    }

    // The published index points at Pages. Before it is published, install from the archives in dist/
    // by rewriting each url to the local file (RegistryClient takes local paths, as for tests).
    static string LocalSkillIndex(string dist)
    {
        var src = Path.Combine(dist, "skills", "index.json");
        using var doc = JsonDocument.Parse(File.ReadAllText(src));
        var skills = doc.RootElement.GetProperty("skills").EnumerateArray().Select(e =>
        {
            var d = JsonSerializer.Deserialize<Dictionary<string, JsonElement>>(e.GetRawText())!;
            var url = d["url"].GetString()!;
            var local = Path.GetFullPath(Path.Combine(dist, "skills", "archives", url[(url.LastIndexOf('/') + 1)..]));
            d["url"] = JsonSerializer.SerializeToElement(local);
            return d;
        }).ToList();
        var dst = Path.Combine(DataDir(), "skills-index-local.json");
        File.WriteAllText(dst, JsonSerializer.Serialize(new { schema = 1, skills }));
        return dst;
    }
}
