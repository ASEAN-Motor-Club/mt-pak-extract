using System;
using System.IO;
using System.Text.Json;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using UAssetAPI;
using UAssetAPI.UnrealTypes;
using UAssetAPI.Unversioned;
using UAssetAPI.ExportTypes;
using UAssetAPI.PropertyTypes.Objects;
using UAssetAPI.PropertyTypes.Structs;

class Program
{
    static string? RootDir;
    static Usmap? Mappings;

    /// <summary>
    /// Build a UE5.5+ FPropertyTypeName for a programmatically created property.
    /// Parser-populated properties get this from the binary; anything we create
    /// in code must set it or UE5.5 nametagged serialization NPEs.
    /// </summary>
    static FPropertyTypeName MakeTypeName(INameMap asset, FString typeName)
    {
        var name = FName.FromString(asset, typeName?.Value) ?? new FName(asset, 0, 0);
        return new FPropertyTypeName(new List<FPropertyTypeNameNode>
        {
            new FPropertyTypeNameNode { Name = name, InnerCount = 0 }
        });
    }

    
    static void Main(string[] args)
    {
        bool serveMode = args.Contains("--serve");
        // NDJSON protocol: realOut is reserved for one JSON response per input line.
        // All tool logging (banner, mappings load, command stdout) goes elsewhere.
        var realOut = Console.Out;
        var logOut = serveMode ? Console.Error : realOut;
        if (serveMode) Console.SetOut(logOut);

        Console.WriteLine("=== MotorTown UAsset Tool ===");

        RootDir = Path.GetFullPath(Path.Combine("..", ".."));
        var usmapPath = Path.Combine(RootDir, "Mappings.usmap");

        Console.WriteLine($"Usage: dotnet run -- [--batch] [--batch-maps] [--add-rows ...] [--clone-asset ...] [--patch-cdo-arrays ...] [--patch-rows ...] [--patch-export-props ...] [--patch-named-exports ...] [--dump ...] [--set-static-meshes ...] [--serve] [path/to/asset.uasset]");
        Console.WriteLine();

        if (!File.Exists(usmapPath))
        {
            Console.WriteLine($"Error: Mappings file not found at {usmapPath}");
            if (serveMode)
            {
                realOut.WriteLine(JsonSerializer.Serialize(new { ok = false, stdout = "", error = $"FileNotFoundException: Mappings file not found at {usmapPath}" }));
                realOut.Flush();
            }
            return;
        }

        Console.WriteLine("Loading mappings...");
        Mappings = new Usmap(usmapPath);
        Console.WriteLine($"Loaded {Mappings.Schemas.Count} schemas");

        PatchMappingsForVersion();

        if (serveMode)
        {
            realOut.WriteLine("READY");
            realOut.Flush();
            string? line;
            while ((line = Console.In.ReadLine()) != null)
            {
                if (string.IsNullOrWhiteSpace(line)) continue;
                string[] argv;
                string stdoutText = "";
                string? error = null;
                try
                {
                    argv = JsonSerializer.Deserialize<string[]>(line)
                           ?? throw new JsonException("Expected a JSON array of strings");
                    var capture = new StringWriter();
                    Console.SetOut(capture);
                    try
                    {
                        DispatchCommand(argv);
                    }
                    finally
                    {
                        stdoutText = capture.ToString();
                        Console.SetOut(logOut);
                    }
                }
                catch (Exception ex)
                {
                    error = $"{ex.GetType().Name}: {ex.Message}";
                    Console.SetOut(logOut);
                }
                realOut.WriteLine(JsonSerializer.Serialize(new
                {
                    ok = error == null,
                    stdout = stdoutText,
                    error
                }));
                realOut.Flush();
            }
            return;
        }

        DispatchCommand(args);
    }

    /// <summary>
    /// Command dispatch shared verbatim by single-shot CLI and --serve mode.
    /// Assumes RootDir and Mappings have already been initialised once.
    /// </summary>
    static void DispatchCommand(string[] args)
    {
        // Check modes
        bool batchMode = args.Contains("--batch");
        bool batchMapsMode = args.Contains("--batch-maps");
        bool addRowsMode = args.Contains("--add-rows");
        bool cloneAssetMode = args.Contains("--clone-asset");
        bool patchCdoMode = args.Contains("--patch-cdo-arrays");
        bool patchRowsMode = args.Contains("--patch-rows");
        bool patchExportMode = args.Contains("--patch-export-props");
        bool patchNamedExportsMode = args.Contains("--patch-named-exports");
        bool patchImportsMode = args.Contains("--patch-imports");
        bool alignImportsMode = args.Contains("--align-imports");
        bool dumpMode = args.Contains("--dump");
        bool setStaticMeshesMode = args.Contains("--set-static-meshes");
        bool ptProbe = args.Contains("--ptprobe");
        int ptIdx = Array.IndexOf(args, "--ptprobe");

        if (args.Contains("--set-array-class-ref"))
        {
            int li = Array.IndexOf(args, "--set-array-class-ref");
            if (li + 7 > args.Length) { Console.WriteLine("usage: --set-array-class-ref <in.uasset> <out.uasset> <exportName> <arrayProp> <keyField> <field> <mapJson>"); return; }
            SetArrayClassRef(args[li + 1], args[li + 2], args[li + 3], args[li + 4], args[li + 5], args[li + 6], args[li + 7]);
            return;
        }

        if (args.Contains("--set-array-bool"))
        {
            int bi = Array.IndexOf(args, "--set-array-bool");
            if (bi + 7 >= args.Length) { Console.WriteLine("usage: --set-array-bool <in.uasset> <out.uasset> <exportName> <arrayProp> <keyField> <field> <true|false> [key=value]"); return; }
            var onlyFilter = bi + 8 < args.Length ? args[bi + 8] : "";
            SetArrayBool(args[bi + 1], args[bi + 2], args[bi + 3], args[bi + 4], args[bi + 5], args[bi + 6],
                string.Equals(args[bi + 7], "true", StringComparison.OrdinalIgnoreCase), onlyFilter);
            return;
        }

        if (ptProbe)
        {
            var asset = new UAsset(args[ptIdx + 1], EngineVersion.VER_UE5_5, Mappings);
            void Walk(PropertyData d, string path)
            {
                if (d == null) return;
                string dname = d.Name == null ? "" : (d.Name.Value?.Value ?? "");
                if (path.EndsWith("ParentTables", StringComparison.Ordinal) || dname == "ParentTables")
                {
                    Console.WriteLine($"PT {path}: type={d.GetType().Name}");
                    if (d is ArrayPropertyData ap)
                    {
                        Console.WriteLine($"  count={ap.Value.Length} elemType={(ap.Value.Length>0?ap.Value[0].GetType().Name:"n/a")}");
                        foreach (var e in ap.Value)
                        {
                            string en = e.Name == null ? "?" : (e.Name.Value?.Value ?? "?");
                            string ev;
                            if (e is ObjectPropertyData o) ev = o.Value?.Index.ToString() ?? "null";
                            else ev = e.GetType().Name;
                            Console.WriteLine($"  elem {e.GetType().Name} name={en} val={ev}");
                        }
                    }
                }
                if (d is StructPropertyData sd) foreach (var c in sd.Value) Walk(c, path + "." + (c.Name == null ? "?" : c.Name.Value?.Value ?? "?"));
                if (d is ArrayPropertyData ap2 && ap2.Value.Length > 0 && ap2.Value[0] is StructPropertyData) foreach (var c in ap2.Value) Walk((PropertyData)c, path + "[]");
            }
            foreach (var ex in asset.Exports)
            {
                Console.WriteLine($"EXPORT {ex.ObjectName.Value} type={ex.GetType().Name}");
                System.Collections.Generic.IEnumerable<PropertyData> props = null;
                if (ex is UAssetAPI.ExportTypes.NormalExport ne) props = ne.Data;
                else if (ex is UAssetAPI.ExportTypes.DataTableExport dte) props = null;
                if (props != null) foreach (var p in props)
                {
                    string pn = p.Name == null ? "?" : (p.Name.Value?.Value ?? "?");
                    Console.WriteLine($"  PROP {pn}: {p.GetType().Name}");
                    Walk(p, pn);
                }
                else Console.WriteLine($"  (no generic Data accessor)");
            }
            Console.WriteLine("=== parenttables probe done ===");
            return;
        }

        if (batchMapsMode)
        {
            ProcessBatchMaps();
        }
        else if (batchMode)
        {
            ProcessBatch();
        }
        else if (addRowsMode)
        {
            var idx = Array.IndexOf(args, "--add-rows");
            var configPath = args.ElementAtOrDefault(idx + 1) ?? "config.json";
            var templatePath = args.ElementAtOrDefault(idx + 2) ?? Path.Combine(RootDir, "template.uasset");
            var outputDir = args.ElementAtOrDefault(idx + 3) ?? RootDir;
            AddRows(configPath, templatePath, outputDir);
        }
        else if (cloneAssetMode)
        {
            var idx = Array.IndexOf(args, "--clone-asset");
            var configPath = args.ElementAtOrDefault(idx + 1) ?? "config.json";
            var templatePath = args.ElementAtOrDefault(idx + 2) ?? Path.Combine(RootDir, "template.uasset");
            var outputDir = args.ElementAtOrDefault(idx + 3) ?? RootDir;
            CloneAsset(configPath, templatePath, outputDir);
        }
        else if (patchCdoMode)
        {
            var idx = Array.IndexOf(args, "--patch-cdo-arrays");
            var configPath = args.ElementAtOrDefault(idx + 1) ?? "config.json";
            var templatePath = args.ElementAtOrDefault(idx + 2) ?? Path.Combine(RootDir, "template.uasset");
            var outputDir = args.ElementAtOrDefault(idx + 3) ?? RootDir;
            PatchCdoArrays(configPath, templatePath, outputDir);
        }
        else if (patchRowsMode)
        {
            var idx = Array.IndexOf(args, "--patch-rows");
            var configPath = args.ElementAtOrDefault(idx + 1) ?? "config.json";
            var templatePath = args.ElementAtOrDefault(idx + 2) ?? Path.Combine(RootDir, "template.uasset");
            var outputDir = args.ElementAtOrDefault(idx + 3) ?? RootDir;
            PatchRows(configPath, templatePath, outputDir);
        }
        else if (patchExportMode)
        {
            var idx = Array.IndexOf(args, "--patch-export-props");
            var configPath = args.ElementAtOrDefault(idx + 1) ?? "config.json";
            var templatePath = args.ElementAtOrDefault(idx + 2) ?? Path.Combine(RootDir, "template.uasset");
            var outputDir = args.ElementAtOrDefault(idx + 3) ?? RootDir;
            PatchExportProps(configPath, templatePath, outputDir);
        }
        else if (patchNamedExportsMode)
        {
            var idx = Array.IndexOf(args, "--patch-named-exports");
            var configPath = args.ElementAtOrDefault(idx + 1) ?? "config.json";
            var templatePath = args.ElementAtOrDefault(idx + 2) ?? Path.Combine(RootDir, "template.uasset");
            var outputDir = args.ElementAtOrDefault(idx + 3) ?? RootDir;
            PatchNamedExports(configPath, templatePath, outputDir);
        }
        else if (patchImportsMode)
        {
            var idx = Array.IndexOf(args, "--patch-imports");
            var configPath = args.ElementAtOrDefault(idx + 1) ?? "config.json";
            var templatePath = args.ElementAtOrDefault(idx + 2) ?? Path.Combine(RootDir, "template.uasset");
            var outputDir = args.ElementAtOrDefault(idx + 3) ?? RootDir;
            PatchImports(configPath, templatePath, outputDir);
        }
        else if (alignImportsMode)
        {
            var idx = Array.IndexOf(args, "--align-imports");
            AlignImports(args.ElementAtOrDefault(idx + 1) ?? Path.Combine(RootDir, "Cargos.uasset"),
                         args.ElementAtOrDefault(idx + 2) ?? Path.Combine(RootDir, "child.uasset"),
                         args.ElementAtOrDefault(idx + 3) ?? RootDir);
        }
        else if (setStaticMeshesMode)
        {
            var idx = Array.IndexOf(args, "--set-static-meshes");
            var targetPath = args.ElementAtOrDefault(idx + 1) ?? throw new ArgumentException("Missing target path");
            var opsJsonPath = args.ElementAtOrDefault(idx + 2) ?? throw new ArgumentException("Missing ops JSON path");
            SetStaticMeshes(targetPath, opsJsonPath);
        }
        else if (args.Contains("--set-static-mesh"))
        {
            var idx = Array.IndexOf(args, "--set-static-mesh");
            var targetPath = args.ElementAtOrDefault(idx + 1) ?? throw new ArgumentException("Missing target path");
            var exportName = args.ElementAtOrDefault(idx + 2) ?? throw new ArgumentException("Missing export name");
            var pkgPath = args.ElementAtOrDefault(idx + 3) ?? throw new ArgumentException("Missing package path");
            var assetName = args.ElementAtOrDefault(idx + 4) ?? throw new ArgumentException("Missing asset name");
            SetStaticMesh(targetPath, exportName, pkgPath, assetName);
        }
        else if (args.Contains("--set-child-actor-class"))
        {
            var idx = Array.IndexOf(args, "--set-child-actor-class");
            var targetPath = args.ElementAtOrDefault(idx + 1) ?? throw new ArgumentException("Missing target path");
            var pkgPath = args.ElementAtOrDefault(idx + 2) ?? throw new ArgumentException("Missing package path");
            var clsName = args.ElementAtOrDefault(idx + 3) ?? throw new ArgumentException("Missing class name");
            var compName = args.ElementAtOrDefault(idx + 4) ?? "ChildActor_GEN_VARIABLE";
            SetChildActorClass(targetPath, pkgPath, clsName, compName);
        }
        else if (args.Contains("--add-child-actor-comp"))
        {
            var idx = Array.IndexOf(args, "--add-child-actor-comp");
            var targetPath = args.ElementAtOrDefault(idx + 1) ?? throw new ArgumentException("Missing target path");
            double x = double.Parse(args.ElementAtOrDefault(idx + 2) ?? "0", System.Globalization.CultureInfo.InvariantCulture);
            double y = double.Parse(args.ElementAtOrDefault(idx + 3) ?? "0", System.Globalization.CultureInfo.InvariantCulture);
            double z = double.Parse(args.ElementAtOrDefault(idx + 4) ?? "0", System.Globalization.CultureInfo.InvariantCulture);
            AddChildActorComponent(targetPath, x, y, z);
        }
        else if (args.Contains("--roundtrip"))
        {
            var idx = Array.IndexOf(args, "--roundtrip");
            var rtPath = args.ElementAtOrDefault(idx + 1) ?? Path.Combine(RootDir, "Cargos.uasset");
            if (!Path.IsPathRooted(rtPath)) rtPath = Path.Combine(RootDir, rtPath);
            var outRt = args.ElementAtOrDefault(idx + 2) ?? rtPath + ".rt.uasset";
            var a = new UAsset(rtPath, EngineVersion.VER_UE5_5, Mappings);
            a.Write(outRt);
            var orig = File.ReadAllBytes(rtPath);
            var redo = File.ReadAllBytes(outRt);
            Console.WriteLine($"orig={orig.Length} rewritten={redo.Length} identical={orig.SequenceEqual(redo)}");
            if (!orig.SequenceEqual(redo))
            {
                int n = Math.Min(orig.Length, redo.Length);
                for (int i = 0; i < n; i++)
                    if (orig[i] != redo[i])
                    {
                        Console.WriteLine($"first-diff at byte {i} (0x{i:X}): orig=0x{orig[i]:X2} rewritten=0x{redo[i]:X2}");
                        break;
                    }
                if (orig.Length != redo.Length)
                    Console.WriteLine($"length differs: {orig.Length} vs {redo.Length}");
            }
            return;
        }
        else if (args.Contains("--textprobe"))
        {
            var idx = Array.IndexOf(args, "--textprobe");
            var path = args.ElementAtOrDefault(idx + 1) ?? Path.Combine(RootDir, "Cargos_ScheduleI.uasset");
            if (!Path.IsPathRooted(path)) path = Path.Combine(RootDir, path);
            var a = new UAsset(path, EngineVersion.VER_UE5_5, Mappings);
            var dt = FindDataTable(a);
            if (dt == null) { Console.WriteLine("no datatable"); return; }
            foreach (var row in dt.Table.Data)
            {
                var spd = row as StructPropertyData;
                if (spd == null) continue;
                var rowName = spd.Name?.Value?.Value ?? "?";
                foreach (var prop in spd.Value)
                {
                    if (prop is TextPropertyData tp && (prop.Name.Value.Value == "Name"))
                    {
                        Console.WriteLine($"row={rowName} Name: Flags={tp.Flags} Hist={tp.HistoryType} NS={(tp.Namespace?.Value == null ? "<null>" : tp.Namespace.Value)} Key/Value={(tp.Value == null || tp.Value.Value == null ? "<null>" : tp.Value.Value)} Invariant={(tp.CultureInvariantString == null || tp.CultureInvariantString.Value == null ? "<null>" : tp.CultureInvariantString.Value)}");
                    }
                    if (prop.Name.Value.Value == "Name2" && prop is StructPropertyData n2)
                    {
                        foreach (var sp in n2.Value)
                        {
                            if (sp.Name.Value.Value == "Texts" && sp is ArrayPropertyData arr)
                            {
                                foreach (var el in arr.Value)
                                {
                                    if (el is TextPropertyData t2)
                                        Console.WriteLine($"row={rowName} Name2.Texts: Flags={t2.Flags} Hist={t2.HistoryType} NS={(t2.Namespace?.Value == null ? "<null>" : t2.Namespace.Value)} Key={(t2.Value == null || t2.Value.Value == null ? "<null>" : t2.Value.Value)} Invariant={(t2.CultureInvariantString == null || t2.CultureInvariantString.Value == null ? "<null>" : t2.CultureInvariantString.Value)}");
                                }
                            }
                            if (sp.Name.Value.Value == "Pattern" && sp is TextPropertyData pat)
                                Console.WriteLine($"row={rowName} Pattern: Flags={pat.Flags} Hist={pat.HistoryType} NS={(pat.Namespace?.Value == null ? "<null>" : pat.Namespace.Value)} Key={(pat.Value == null || pat.Value.Value == null ? "<null>" : pat.Value.Value)} Invariant={(pat.CultureInvariantString == null || pat.CultureInvariantString.Value == null ? "<null>" : pat.CultureInvariantString.Value)}");
                        }
                    }
                }
                break; // template row only
            }
            return;
        }
        else if (dumpMode)
        {
            var idx = Array.IndexOf(args, "--dump");
            DumpAsset(args.ElementAtOrDefault(idx + 1) ?? Path.Combine(RootDir, "Cargos.uasset"));
        }
        else
        {
            string uassetPath;
            if (args.Length > 0 && !args[0].StartsWith("--"))
            {
                uassetPath = args[0];
                if (!Path.IsPathRooted(uassetPath))
                    uassetPath = Path.Combine(RootDir, uassetPath);
            }
            else
            {
                uassetPath = Path.Combine(RootDir, "Cargos.uasset");
            }
            ProcessSingleFile(uassetPath, RootDir);
        }
    }
    
    // Dump a cooked asset's name map, imports, exports and properties.
    static void DumpAsset(string dumpPath)
    {
        if (!Path.IsPathRooted(dumpPath)) dumpPath = Path.Combine(RootDir, dumpPath);
        
        var dumpAsset = new UAsset(dumpPath, EngineVersion.VER_UE5_5, Mappings);
        Console.WriteLine($"\n=== Dump: {Path.GetFileName(dumpPath)} ===");
        Console.WriteLine($"  HasUnversioned={dumpAsset.HasUnversionedProperties}, FolderName: {dumpAsset.FolderName}");
        Console.WriteLine($"  PackageFlags: {dumpAsset.PackageFlags} (0x{(uint)dumpAsset.PackageFlags:X8})");
        Console.WriteLine($"  PackageGuid: {dumpAsset.PackageGuid}");

        Console.WriteLine($"\n  --- NameMap ({dumpAsset.GetNameMapIndexList().Count} entries) ---");
        for (int i = 0; i < dumpAsset.GetNameMapIndexList().Count; i++)
        {
            Console.WriteLine($"  Name[{i}]: '{dumpAsset.GetNameReference(i)}'");
        }

        Console.WriteLine($"\n  --- Imports ({dumpAsset.Imports.Count}) ---");
        for (int i = 0; i < dumpAsset.Imports.Count; i++)
        {
            var imp = dumpAsset.Imports[i];
            Console.WriteLine($"  Import[{i}]: ClassPkg={imp.ClassPackage}, Class={imp.ClassName}, Outer={imp.OuterIndex}, Name={imp.ObjectName}");
        }

        Console.WriteLine($"\n  --- Exports ({dumpAsset.Exports.Count}) ---");
        for (int i = 0; i < dumpAsset.Exports.Count; i++)
        {
            var exp = dumpAsset.Exports[i];
            Console.WriteLine($"  Export[{i}]: Name={exp.ObjectName}, Class={exp.GetExportClassType()}, Outer={exp.OuterIndex}, C#Type={exp.GetType().Name}, SerialOffset=0x{exp.SerialOffset:X}, SerialSize={exp.SerialSize}");

            if (exp is StructExport sexp)
            {
                var superName = sexp.SuperStruct.IsImport() ? sexp.SuperStruct.ToImport(dumpAsset).ObjectName.ToString() : (sexp.SuperStruct.IsExport() ? sexp.SuperStruct.ToExport(dumpAsset).ObjectName.ToString() : $"idx={sexp.SuperStruct.Index}");
                Console.WriteLine($"    StructExport: SuperStruct={superName}, LoadedProperties={sexp.LoadedProperties?.Length ?? 0}, Children={sexp.Children?.Length ?? 0}");
                if (sexp.LoadedProperties != null)
                {
                    for (int pi = 0; pi < sexp.LoadedProperties.Length; pi++)
                    {
                        var fp = sexp.LoadedProperties[pi];
                        Console.WriteLine($"      FProperty[{pi}]: Name={fp.Name}, SerializedType={fp.SerializedType}, ArrayDim={fp.ArrayDim}, ElementSize={fp.ElementSize}, Flags={fp.PropertyFlags}");
                    }
                }
                if (exp is ClassExport cexp)
                {
                    Console.WriteLine($"    ClassExport: ClassFlags={cexp.ClassFlags}, ClassGeneratedBy={cexp.ClassGeneratedBy.Index}, ClassDefaultObject={cexp.ClassDefaultObject.Index}, FuncMap.Count={cexp.FuncMap?.Count ?? 0}");
                }
            }

            // Dump raw export data for CDO
            if (exp.ObjectName?.Value?.Value?.StartsWith("Default__") == true)
            {
                if (exp is UAssetAPI.ExportTypes.RawExport rawExp)
                {
                    Console.WriteLine($"    RawExport CDO data ({rawExp.Data?.Length ?? 0} bytes):");
                    if (rawExp.Data != null && rawExp.Data.Length > 0)
                    {
                        for (int di = 0; di < Math.Min(rawExp.Data.Length, 256); di += 16)
                        {
                            var hexLine = string.Join(" ", rawExp.Data.Skip(di).Take(16).Select(b => $"{b:X2}"));
                            Console.WriteLine($"      0x{di:X4}: {hexLine}");
                        }
                    }
                }
                else if (exp is UAssetAPI.ExportTypes.NormalExport neCdo)
                {
                    Console.WriteLine($"    NormalExport CDO: {neCdo.Data?.Count ?? 0} properties");
                    foreach (var p in neCdo.Data ?? new List<PropertyData>())
                    {
                        Console.WriteLine($"      {p.Name?.Value?.Value} ({p.PropertyType}) IsZero={p.IsZero}");
                        DumpProperty(p, "        ");
                    }
                }
            }

            // Dump export data (properties) - skip CDO since we already printed it
            if (exp is UAssetAPI.ExportTypes.DataTableExport dte)
            {
                Console.WriteLine($"    Rows ({dte.Table?.Data?.Count ?? 0}):");
                foreach (var row in dte.Table?.Data ?? new List<StructPropertyData>())
                {
                    Console.WriteLine($"      Row '{row.Name?.Value?.Value}':");
                    foreach (var p in row.Value ?? new List<PropertyData>())
                    {
                        DumpProperty(p, "        ");
                    }
                }
            }
            else if (exp is UAssetAPI.ExportTypes.NormalExport normalExp && !exp.ObjectName?.Value?.Value?.StartsWith("Default__") == true)
            {
                Console.WriteLine($"    Properties ({normalExp.Data.Count}):");
                foreach (var prop in normalExp.Data)
                {
                    DumpProperty(prop, "      ");
                }
            }
        }
    }

    static void DumpProperty(UAssetAPI.PropertyTypes.Objects.PropertyData prop, string indent)
    {
        var name = prop.Name?.ToString() ?? "?";
        var type = prop.PropertyType?.ToString() ?? "?";
        
        switch (prop)
        {
            // Numeric payloads: --dump used to print the property tree without values, which made
            // mesh bounds (ExtendedBounds / BoundingBox) unreadable and left every prop placement
            // an eyeballed guess.
            case UAssetAPI.PropertyTypes.Structs.VectorPropertyData vpd:
                Console.WriteLine($"{indent}{name} (Vector) = ({vpd.Value.X}, {vpd.Value.Y}, {vpd.Value.Z})");
                break;
            case UAssetAPI.PropertyTypes.Structs.RotatorPropertyData rpd:
                Console.WriteLine($"{indent}{name} (Rotator) = (P={rpd.Value.Pitch}, Y={rpd.Value.Yaw}, R={rpd.Value.Roll})");
                break;
            case UAssetAPI.PropertyTypes.Structs.GuidPropertyData gpd:
                Console.WriteLine($"{indent}{name} (Guid): {gpd.Value:N}");
                break;
            case UAssetAPI.PropertyTypes.Structs.FontDataPropertyData fd:
                Console.WriteLine($"{indent}{name} (FontData):");
                if (fd.Value != null)
                {
                    Console.WriteLine($"{indent}  LocalFontFaceAsset: Index={fd.Value.LocalFontFaceAsset?.Index ?? 0}");
                    if (fd.Value.LocalFontFaceAsset?.Index == 0 && fd.Value.FontFilename != null)
                        Console.WriteLine($"{indent}  FontFilename: {fd.Value.FontFilename}");
                    Console.WriteLine($"{indent}  Hinting: {fd.Value.Hinting}");
                    Console.WriteLine($"{indent}  LoadingPolicy: {fd.Value.LoadingPolicy}");
                    Console.WriteLine($"{indent}  SubFaceIndex: {fd.Value.SubFaceIndex}");
                    Console.WriteLine($"{indent}  bIsCooked: {fd.Value.bIsCooked}");
                }
                break;
            case UAssetAPI.PropertyTypes.Structs.StructPropertyData spd:
                Console.WriteLine($"{indent}{name} (StructProperty):");
                if (spd.Value != null)
                {
                    foreach (var sp in spd.Value)
                        DumpProperty(sp, indent + "  ");
                }
                break;
            case UAssetAPI.PropertyTypes.Objects.ArrayPropertyData apd:
                Console.WriteLine($"{indent}{name} (Array[{apd.Value?.Length ?? 0}]):");
                if (apd.Value != null)
                {
                    for (int j = 0; j < apd.Value.Length; j++)
                        DumpProperty(apd.Value[j], indent + $"  [{j}] ");
                }
                break;
            case UAssetAPI.PropertyTypes.Objects.TextPropertyData tpd:
                Console.WriteLine($"{indent}{name} (TextProperty): Flags={(uint)tpd.Flags} ({tpd.Flags}) Hist={tpd.HistoryType} Invariant={tpd.CultureInvariantString?.Value ?? "(null)"}");
                break;
            case UAssetAPI.PropertyTypes.Objects.StrPropertyData str:
                Console.WriteLine($"{indent}{name} (Str): {str.Value?.Value ?? "(null)"}");
                break;
            case UAssetAPI.PropertyTypes.Objects.NamePropertyData np:
                Console.WriteLine($"{indent}{name} (Name): {np.Value?.Value?.Value ?? "(null)"}");
                break;
            case UAssetAPI.PropertyTypes.Objects.DoublePropertyData dpd2:
                Console.WriteLine($"{indent}{name} (Double): {dpd2.Value}");
                break;
            case UAssetAPI.PropertyTypes.Objects.IntPropertyData ip:
                Console.WriteLine($"{indent}{name} (Int): {ip.Value}");
                break;
            case UAssetAPI.PropertyTypes.Objects.BytePropertyData bp:
                Console.WriteLine($"{indent}{name} (Byte): {bp.Value} [{bp.EnumType?.Value?.Value ?? ""}]");
                break;
            case UAssetAPI.PropertyTypes.Objects.BoolPropertyData bpd:
                Console.WriteLine($"{indent}{name} (Bool): {bpd.Value}");
                break;
            case UAssetAPI.PropertyTypes.Objects.FloatPropertyData fp:
                Console.WriteLine($"{indent}{name} (Float): {fp.Value}");
                break;
            case UAssetAPI.PropertyTypes.Objects.SoftObjectPropertyData sop:
                Console.WriteLine($"{indent}{name} (SoftObject):");
                Console.WriteLine($"{indent}  PackageName: '{sop.Value.AssetPath.PackageName?.Value?.Value ?? "(null)"}'");
                Console.WriteLine($"{indent}  AssetName: '{sop.Value.AssetPath.AssetName?.Value?.Value ?? "(null)"}'");
                Console.WriteLine($"{indent}  SubPathString: '{sop.Value.SubPathString?.Value ?? "(null)"}'");
                break;
            case UAssetAPI.PropertyTypes.Objects.ObjectPropertyData op:
                Console.WriteLine($"{indent}{name} (Object): Index={op.Value}");
                break;
            case UAssetAPI.PropertyTypes.Objects.EnumPropertyData ep:
                Console.WriteLine($"{indent}{name} (Enum): {ep.Value?.Value?.Value ?? "(null)"}");
                break;
            case UAssetAPI.PropertyTypes.Objects.MapPropertyData mp:
                Console.WriteLine($"{indent}{name} (Map):");
                if (mp.Value != null)
                {
                    foreach (var kv in mp.Value)
                    {
                        var kDesc = kv.Key switch
                        {
                            UAssetAPI.PropertyTypes.Objects.NamePropertyData kn => kn.Value?.Value?.Value ?? "(null)",
                            UAssetAPI.PropertyTypes.Objects.StrPropertyData ks => ks.Value?.Value ?? "(null)",
                            _ => kv.Key?.PropertyType?.ToString() ?? "?"
                        };
                        var vDesc = kv.Value switch
                        {
                            UAssetAPI.PropertyTypes.Objects.IntPropertyData iv => iv.Value.ToString(),
                            UAssetAPI.PropertyTypes.Objects.Int64PropertyData ilv => ilv.Value.ToString(),
                            UAssetAPI.PropertyTypes.Objects.FloatPropertyData fv => fv.Value.ToString(),
                            _ => kv.Value?.PropertyType?.ToString() ?? "?"
                        };
                        Console.WriteLine($"{indent}  {kDesc} = {vDesc}");
                    }
                }
                break;
            default:
                Console.WriteLine($"{indent}{name} ({type})");
                break;
        }
    }
    
    // ========================================================================
    // --add-rows: Generic DataTable row addition (clone + construct modes)
    // ========================================================================
    static void AddRows(string configPath, string templatePath, string outputDir)
    {
        if (!File.Exists(configPath)) { Console.WriteLine($"Error: Config not found: {configPath}"); return; }
        if (!File.Exists(templatePath)) { Console.WriteLine($"Error: Template not found: {templatePath}"); return; }
        
        var configJson = File.ReadAllText(configPath);
        using var doc = JsonDocument.Parse(configJson);
        var root = doc.RootElement;
        
        // Validate
        if (!root.TryGetProperty("rows", out _) && !root.TryGetProperty("construct_rows", out _))
        {
            Console.WriteLine("Error: Config must have 'rows' and/or 'construct_rows'");
            return;
        }
        
        Console.WriteLine($"Loading template: {Path.GetFileName(templatePath)}");
        var asset = new UAsset(templatePath, EngineVersion.VER_UE5_5, Mappings);
        
        var dtExport = FindDataTable(asset);
        if (dtExport == null) return;
        
        Console.WriteLine($"Existing rows: {dtExport.Table.Data.Count}");
        
        var outputFileName = root.TryGetProperty("output_filename", out var ofProp)
            ? ofProp.GetString()!
            : Path.GetFileNameWithoutExtension(templatePath);
        
        // === Clone mode ===
        if (root.TryGetProperty("rows", out var rows))
        {
            // Find template row
            StructPropertyData templateRow;
            if (root.TryGetProperty("template_row_match", out var matchProp))
            {
                StructPropertyData? matched = null;
                foreach (var row in dtExport.Table.Data)
                {
                    if (row is StructPropertyData spd)
                    {
                        foreach (var prop in spd.Value)
                        {
                            foreach (var matchEntry in matchProp.EnumerateObject())
                            {
                                // Special case: match by DataTable row name
                                if (matchEntry.Name == "RowName")
                                {
                                    var matchValue = matchEntry.Value.GetString()!;
                                    bool matches = matchValue.Contains("*")
                                        ? spd.Name.Value.Value.Contains(matchValue.Trim('*'))
                                        : spd.Name.Value.Value == matchValue;
                                    if (matches) matched = spd;
                                    continue;
                                }

                                if (prop.Name.Value.Value == matchEntry.Name)
                                {
                                    var matchValue = matchEntry.Value.GetString()!;
                                    string? propValue = null;
                                    if (prop is EnumPropertyData ep) propValue = ep.Value?.Value?.Value;
                                    else if (prop is StrPropertyData sp) propValue = sp.Value?.Value;
                                    else if (prop is NamePropertyData np) propValue = np.Value?.Value?.Value;
                                    else if (prop is TextPropertyData tp) propValue = tp.Value?.Value;
                                    
                                    if (propValue != null)
                                    {
                                        bool matches = matchValue.Contains("*")
                                            ? propValue.Contains(matchValue.Trim('*'))
                                            : propValue == matchValue;
                                        if (matches) matched = spd;
                                    }
                                }
                            }
                        }
                    }
                }
                templateRow = matched ?? (StructPropertyData)dtExport.Table.Data[^1];
                Console.WriteLine($"  Template row (matched): {templateRow.Name.Value.Value}");
            }
            else
            {
                var rowIdx = root.TryGetProperty("template_row", out var trProp)
                    ? (trProp.ValueKind == JsonValueKind.String
                        ? (trProp.GetString() == "first" ? 0 : dtExport.Table.Data.Count - 1)
                        : trProp.GetInt32())
                    : dtExport.Table.Data.Count - 1;
                templateRow = (StructPropertyData)dtExport.Table.Data[rowIdx];
            }
            
            int added = 0;
            foreach (var rowEntry in rows.EnumerateArray())
            {
                var rowName = rowEntry.GetProperty("row_name").GetString()!;
                var fnameNumber = rowEntry.TryGetProperty("row_name_number", out var rnnProp) ? rnnProp.GetInt32() : -1;
                
                var newRow = (StructPropertyData)DeepCloneProperty(templateRow);
                newRow.Name = fnameNumber >= 0
                    ? new FName(asset, rowName, fnameNumber)
                    : FName.FromString(asset, rowName);
                
                if (rowEntry.TryGetProperty("patches", out var patches))
                    ApplyPatches(newRow.Value, patches, asset);
                
                dtExport.Table.Data.Add(newRow);
                Console.WriteLine($"  Added row: {rowName}");
                added++;
            }
            Console.WriteLine($"Added {added} cloned rows.");
        }
        
        // === Construct mode ===
        if (root.TryGetProperty("construct_rows", out var constructRows))
        {
            int added = 0;
            foreach (var rowEntry in constructRows.EnumerateArray())
            {
                var rowName = rowEntry.GetProperty("row_name").GetString()!;
                var structType = rowEntry.GetProperty("struct_type").GetString()!;
                var copyAncestry = rowEntry.TryGetProperty("copy_ancestry", out var caProp) && caProp.GetBoolean();
                
                var rowStruct = new StructPropertyData(FName.FromString(asset, rowName))
                {
                    StructType = FName.FromString(asset, structType),
                    Value = new List<PropertyData>()
                };
                
                foreach (var propEntry in rowEntry.GetProperty("properties").EnumerateArray())
                {
                    var propName = propEntry.GetProperty("name").GetString()!;
                    var propType = propEntry.GetProperty("type").GetString()!;
                    
                    PropertyData newProp;
                    switch (propType)
                    {
                        case "SoftObject":
                            newProp = new SoftObjectPropertyData(FName.FromString(asset, propName))
                            {
                                Value = new FSoftObjectPath(
                                    new FTopLevelAssetPath(
                                        FName.FromString(asset, propEntry.GetProperty("package").GetString()!),
                                        FName.FromString(asset, propEntry.GetProperty("asset").GetString()!)
                                    ), null)
                            };
                            break;
                        case "ObjectRef":
                            var matchImport = propEntry.GetProperty("match_import").GetString()!;
                            int importIdx = -1;
                            for (int i = 0; i < asset.Imports.Count; i++)
                            {
                                if (asset.Imports[i].ObjectName?.Value?.Value == matchImport)
                                { importIdx = -(i + 1); break; }
                            }
                            newProp = new ObjectPropertyData(FName.FromString(asset, propName))
                            { Value = new FPackageIndex(importIdx) };
                            break;
                        case "Int":
                            var intVal = propEntry.GetProperty("value").GetInt32();
                            newProp = new IntPropertyData(FName.FromString(asset, propName))
                            { Value = intVal, IsZero = (intVal == 0) };
                            break;
                        case "Float":
                            newProp = new FloatPropertyData(FName.FromString(asset, propName))
                            { Value = propEntry.GetProperty("value").GetSingle() };
                            break;
                        case "Bool":
                            newProp = new BoolPropertyData(FName.FromString(asset, propName))
                            { Value = propEntry.GetProperty("value").GetBoolean() };
                            break;
                        case "String":
                            newProp = new StrPropertyData(FName.FromString(asset, propName))
                            { Value = FString.FromString(propEntry.GetProperty("value").GetString()) };
                            break;
                        default:
                            Console.WriteLine($"  Warning: Unknown property type '{propType}' for '{propName}'");
                            continue;
                    }
                    rowStruct.Value.Add(newProp);
                }
                
                if (copyAncestry && dtExport.Table.Data.Count > 0)
                {
                    var lastRow = dtExport.Table.Data[^1];
                    rowStruct.Ancestry = (AncestryInfo)lastRow.Ancestry.Clone();
                }
                
                dtExport.Table.Data.Add(rowStruct);
                Console.WriteLine($"  Constructed row: {rowName}");
                added++;
            }
            Console.WriteLine($"Added {added} constructed rows.");
        }

        if (root.TryGetProperty("keep_only_rows", out var keepRows))
        {
            var keep = new HashSet<string>();
            foreach (var nameEl in keepRows.EnumerateArray())
                keep.Add(nameEl.GetString()!);
            int beforePrune = dtExport.Table.Data.Count;
            dtExport.Table.Data.RemoveAll(r => !keep.Contains(r.Name.Value.Value));
            Console.WriteLine($"Kept only {dtExport.Table.Data.Count} rows (removed {beforePrune - dtExport.Table.Data.Count})");
        }
        
        // Optional: keep only the listed row names. Lets a clone of a vanilla
        // child DataTable serve as a new standalone table with the SAME
        // RowStruct/property schema but only our rows. Applied after row
        // construction so template rows stay available while cloning.
        if (root.TryGetProperty("keep_only_rows", out var keepRows2))
        {
            var keep2 = new HashSet<string>();
            foreach (var nameEl in keepRows2.EnumerateArray())
                keep2.Add(nameEl.GetString()!);
            int beforePrune2 = dtExport.Table.Data.Count;
            dtExport.Table.Data.RemoveAll(r => !keep2.Contains(r.Name.Value.Value));
            Console.WriteLine($"Kept only {dtExport.Table.Data.Count} rows (removed {beforePrune2 - dtExport.Table.Data.Count})");
        }

        Console.WriteLine($"Total rows: {dtExport.Table.Data.Count}");
        asset.ResolveAncestries();
        
        Directory.CreateDirectory(outputDir);
        var outputPath = Path.Combine(outputDir, $"{outputFileName}.uasset");
        asset.Write(outputPath);
        Console.WriteLine($"Written: {outputFileName}.uasset + {outputFileName}.uexp to {outputDir}");
    }
    
    // ========================================================================
    // --clone-asset: Generic asset cloning, renaming, and patching
    // ========================================================================
    static void CloneAsset(string configPath, string templatePath, string outputDir)
    {
        if (!File.Exists(configPath)) { Console.WriteLine($"Error: Config not found: {configPath}"); return; }
        if (!File.Exists(templatePath)) { Console.WriteLine($"Error: Template not found: {templatePath}"); return; }
        
        var configJson = File.ReadAllText(configPath);
        using var doc = JsonDocument.Parse(configJson);
        var root = doc.RootElement;
        
        // Support single or multi-asset configs
        JsonElement[] assetSpecs;
        if (root.TryGetProperty("assets", out var assetsArray))
            assetSpecs = assetsArray.EnumerateArray().ToArray();
        else
            assetSpecs = new[] { root };
        
        foreach (var spec in assetSpecs)
        {
            if (!spec.TryGetProperty("new_name", out _) || !spec.TryGetProperty("new_path", out _))
            {
                Console.WriteLine("Error: Each asset spec requires 'new_name' and 'new_path'");
                continue;
            }
            
            var newName = spec.GetProperty("new_name").GetString()!;
            var newPath = spec.GetProperty("new_path").GetString()!;
            var renameExports = spec.TryGetProperty("rename_exports", out var reProp) && reProp.GetBoolean();
            var renameImports = spec.TryGetProperty("rename_imports", out var riProp) && riProp.GetBoolean();
            var fnameNumber = spec.TryGetProperty("fname_number", out var fnProp) ? fnProp.GetInt32() : -1;
            
            Console.WriteLine($"\nCloning asset: {newName}");
            Console.WriteLine($"  Template: {Path.GetFileName(templatePath)}");
            Console.WriteLine($"  New path: {newPath}");
            
            var asset = new UAsset(templatePath, EngineVersion.VER_UE5_5, Mappings);
            var oldName = Path.GetFileNameWithoutExtension(templatePath);
            
            // Detect old export name (may differ from filename, e.g. BasicTire_45 → "BasicTire")
            string oldExportName;
            if (spec.TryGetProperty("old_name", out var onProp))
            {
                oldExportName = onProp.GetString()!;
            }
            else
            {
                oldExportName = oldName;
                foreach (var export in asset.Exports)
                {
                    if (export is NormalExport && !export.ObjectName.Value.Value.StartsWith("Default__"))
                    {
                        var eName = export.ObjectName.Value.Value;
                        if (eName != oldName) { oldExportName = eName; break; }
                    }
                }
            }
            
            // 1. Patch FolderName and PackageGuid
            asset.FolderName = FString.FromString(newPath);
            asset.PackageGuid = Guid.NewGuid();
            
            // 2. Rename exports
            if (renameExports)
            {
                foreach (var export in asset.Exports)
                {
                    var exportName = export.ObjectName.Value.Value;
                    if (exportName.Contains(oldExportName) || exportName.Contains(oldName))
                    {
                        var newExportName = exportName.Replace(oldExportName, newName).Replace(oldName, newName);
                        export.ObjectName = fnameNumber >= 0
                            ? new FName(asset, newExportName, fnameNumber)
                            : FName.FromString(asset, newExportName);
                        Console.WriteLine($"  Renamed export: {exportName} -> {newExportName}");
                    }
                }
            }
            
            // 2.5 Collect protected strings: import_replacements targets must NOT
            // be mangled by rename/namemap steps (a template mesh named like the
            // clone source, e.g. SM_Sofa_01 inside Sofa_01, would get renamed to
            // SM_<NewName>, a mesh that does not exist in the game paks).
            var protectedNames = new HashSet<string>();
            if (spec.TryGetProperty("import_replacements", out var irPropEarly))
            {
                foreach (var replacement in irPropEarly.EnumerateArray())
                {
                    var pkg = replacement.GetProperty("new_package_path").GetString()!;
                    var nm = replacement.GetProperty("new_name").GetString()!;
                    protectedNames.Add(pkg);
                    protectedNames.Add(nm);
                    // Also protect the CURRENT paths/names of the imports that
                    // match this replacement (step 5 re-targets them).
                    var mc = replacement.GetProperty("match_class").GetString()!;
                    var mn = replacement.TryGetProperty("match_name", out var mnE) ? mnE.GetString() : null;
                    for (int i = 0; i < asset.Imports.Count; i++)
                    {
                        if (asset.Imports[i].ClassName.Value.Value != mc) continue;
                        if (mn != null && asset.Imports[i].ObjectName.Value.Value != mn) continue;
                        protectedNames.Add(asset.Imports[i].ObjectName.Value.Value);
                        int pkgIdx = asset.Imports[i].OuterIndex.Index < 0
                            ? -asset.Imports[i].OuterIndex.Index - 1 : -1;
                        if (pkgIdx >= 0 && pkgIdx < asset.Imports.Count)
                            protectedNames.Add(asset.Imports[pkgIdx].ObjectName.Value.Value);
                    }
                }
            }

            // 3. Rename imports
            if (renameImports)
            {
                for (int i = 0; i < asset.Imports.Count; i++)
                {
                    var imp = asset.Imports[i];
                    var impName = imp.ObjectName.Value.Value;
                    if (!protectedNames.Contains(impName) && (impName.Contains(oldExportName) || impName.Contains(oldName)))
                    {
                        var newImpName = impName.Replace(oldExportName, newName).Replace(oldName, newName);
                        imp.ObjectName = fnameNumber >= 0
                            ? new FName(asset, newImpName, fnameNumber)
                            : FName.FromString(asset, newImpName);
                        Console.WriteLine($"  Renamed import: {impName} -> {newImpName}");
                    }
                }
            }
            
            // 4. Patch all NameMap entries referencing old path/name
            var nameList = asset.GetNameMapIndexList();
            for (int ni = 0; ni < nameList.Count; ni++)
            {
                var entry = nameList[ni]?.Value;
                if (entry == null) continue;
                string replaced = entry;
                if (entry.Contains(oldExportName))
                    replaced = replaced.Replace(oldExportName, newName);
                if (entry != oldName && entry.Contains(oldName))
                    replaced = replaced.Replace(oldName, newName);
                if (protectedNames.Contains(entry) || protectedNames.Contains(replaced))
                    continue;
                if (replaced != entry)
                {
                    asset.SetNameReference(ni, FString.FromString(replaced));
                    Console.WriteLine($"  Renamed NameMap[{ni}]: {entry} -> {replaced}");
                }
            }
            
            // 5. Import replacements
            if (spec.TryGetProperty("import_replacements", out var irProp))
            {
                foreach (var replacement in irProp.EnumerateArray())
                {
                    var matchClass = replacement.GetProperty("match_class").GetString()!;
                    var newPkgPath = replacement.GetProperty("new_package_path").GetString()!;
                    var newImpName = replacement.GetProperty("new_name").GetString()!;
                    var matchName = replacement.TryGetProperty("match_name", out var mnProp) ? mnProp.GetString() : null;
                    int? importIndex = replacement.TryGetProperty("import_index", out var iiProp) ? iiProp.GetInt32() : null;
                    bool replaceAll = replacement.TryGetProperty("replace_all", out var raProp) && raProp.GetBoolean();
                    
                    // Collect all matching import indices
                    var matches = new List<(int meshIdx, int pkgIdx)>();
                    for (int i = 0; i < asset.Imports.Count; i++)
                    {
                        if (asset.Imports[i].ClassName.Value.Value != matchClass) continue;
                        if (matchName != null && asset.Imports[i].ObjectName.Value.Value != matchName) continue;
                        
                        int pkgIdx = -1;
                        if (asset.Imports[i].OuterIndex.Index < 0)
                            pkgIdx = -asset.Imports[i].OuterIndex.Index - 1;
                        matches.Add((i, pkgIdx));
                    }
                    
                    if (importIndex.HasValue)
                    {
                        // Target specific import slot by import_index
                        if (importIndex.Value >= 0 && importIndex.Value < matches.Count)
                        {
                            var (meshIdx, pkgIdx) = matches[importIndex.Value];
                            if (pkgIdx >= 0 && pkgIdx < asset.Imports.Count)
                            {
                                asset.Imports[pkgIdx].ObjectName = FName.FromString(asset, newPkgPath);
                                Console.WriteLine($"  Replaced {matchClass}[{importIndex.Value}] package: {newPkgPath}");
                            }
                            asset.Imports[meshIdx].ObjectName = FName.FromString(asset, newImpName);
                            Console.WriteLine($"  Replaced {matchClass}[{importIndex.Value}] import: {newImpName}");
                        }
                        else
                        {
                            Console.WriteLine($"  WARNING: import_index {importIndex.Value} out of range (found {matches.Count} matches)");
                        }
                    }
                    else if (replaceAll)
                    {
                        // Replace ALL matching imports
                        foreach (var (meshIdx, pkgIdx) in matches)
                        {
                            if (pkgIdx >= 0 && pkgIdx < asset.Imports.Count)
                            {
                                asset.Imports[pkgIdx].ObjectName = FName.FromString(asset, newPkgPath);
                                Console.WriteLine($"  Replaced {matchClass} package: {newPkgPath}");
                            }
                            asset.Imports[meshIdx].ObjectName = FName.FromString(asset, newImpName);
                            Console.WriteLine($"  Replaced {matchClass} import: {newImpName}");
                        }
                    }
                    else
                    {
                        // Default: replace the LAST matching import
                        if (matches.Count > 0)
                        {
                            var (meshIdx, pkgIdx) = matches[^1];
                            if (pkgIdx >= 0 && pkgIdx < asset.Imports.Count)
                            {
                                asset.Imports[pkgIdx].ObjectName = FName.FromString(asset, newPkgPath);
                                Console.WriteLine($"  Replaced {matchClass} package: {newPkgPath}");
                            }
                            asset.Imports[meshIdx].ObjectName = FName.FromString(asset, newImpName);
                            Console.WriteLine($"  Replaced {matchClass} import: {newImpName}");
                        }
                    }
                }
            }
            
            // 6. Export patches
            if (spec.TryGetProperty("export_patches", out var epProp))
            {
                foreach (var exportPatch in epProp.EnumerateArray())
                {
                    var matchClass = exportPatch.TryGetProperty("match_class", out var mcProp) ? mcProp.GetString() : null;
                    // NOTE: match_class cannot match a Blueprint CDO whose
                    // ClassIndex is an EXPORT link (GetExportClassType returns a
                    // dummy index string) — use match_export (export ObjectName,
                    // applied AFTER rename) for CDO targets, e.g. "Default__X_C".
                    var meStr = exportPatch.TryGetProperty("match_export", out var meProp) ? meProp.GetString() : null;
                    var matchExport = meStr;
                    
                    foreach (var export in asset.Exports)
                    {
                        if (export is NormalExport ne)
                        {
                            bool classMatch = matchClass == null || export.GetExportClassType()?.Value?.Value == matchClass;
                            // match_export supports a trailing '*' as an export-name prefix
                            bool nameMatch = matchExport == null
                                || (matchExport.EndsWith("*")
                                    ? (export.ObjectName.Value?.Value ?? "").StartsWith(matchExport.TrimEnd('*'))
                                    : export.ObjectName.Value?.Value == matchExport);
                            if (classMatch && nameMatch && exportPatch.TryGetProperty("patches", out var patches))
                            {
                                ApplyPatches(ne.Data, patches, asset);
                            }
                        }
                    }
                }
            }
            
// Write output
            var assetOutputDir = Path.Combine(outputDir, newName);
            Directory.CreateDirectory(assetOutputDir);
            var outputPath = Path.Combine(assetOutputDir, $"{newName}.uasset");
            asset.Write(outputPath);
            Console.WriteLine($"  Written: {newName}.uasset + .uexp to {assetOutputDir}");
        }
    }
    
    // ========================================================================
    // --patch-imports: Retarget import class/package/name in place
    // ========================================================================
    static void PatchImports(string configPath, string templatePath, string outputDir)
    {
        if (!File.Exists(configPath)) { Console.WriteLine($"Error: Config not found: {configPath}"); return; }
        if (!File.Exists(templatePath)) { Console.WriteLine($"Error: Template not found: {templatePath}"); return; }

        var configJson = File.ReadAllText(configPath);
        using var doc = JsonDocument.Parse(configJson);
        var root = doc.RootElement;

        Console.WriteLine($"Loading: {Path.GetFileName(templatePath)}");
        var asset = new UAsset(templatePath, EngineVersion.VER_UE5_5, Mappings);

        int changes = 0;
        if (root.TryGetProperty("import_replacements", out var irProp))
        {
            foreach (var replacement in irProp.EnumerateArray())
            {
                var matchClass = replacement.TryGetProperty("match_class", out var mcProp) ? mcProp.GetString() : null;
                var matchName = replacement.TryGetProperty("match_name", out var mnProp) ? mnProp.GetString() : null;
                var newPkgPath = replacement.TryGetProperty("new_package_path", out var npProp) ? npProp.GetString() : null;
                var newImpName = replacement.TryGetProperty("new_name", out var nnProp) ? nnProp.GetString() : null;
                var newClass = replacement.TryGetProperty("new_class", out var ncProp) ? ncProp.GetString() : null;

                if (newPkgPath == null && newImpName == null && newClass == null)
                {
                    Console.WriteLine("  WARNING: replacement has no new_package_path/new_name/new_class");
                    continue;
                }

                for (int i = 0; i < asset.Imports.Count; i++)
                {
                    var imp = asset.Imports[i];
                    if (matchClass != null && imp.ClassName.Value.Value != matchClass) continue;
                    if (matchName != null && imp.ObjectName.Value.Value != matchName) continue;

                    Console.WriteLine($"  Import[{i}]: {imp.ClassName.Value.Value} {imp.ObjectName.Value.Value}");
                    if (newClass != null)
                    {
                        imp.ClassName = FName.FromString(asset, newClass);
                        Console.WriteLine($"    class -> {newClass}");
                    }
                    if (newImpName != null)
                    {
                        imp.ObjectName = FName.FromString(asset, newImpName);
                        Console.WriteLine($"    name  -> {newImpName}");
                    }
                    if (newPkgPath != null && imp.OuterIndex.Index < 0)
                    {
                        int pkgIdx = -imp.OuterIndex.Index - 1;
                        if (pkgIdx >= 0 && pkgIdx < asset.Imports.Count)
                        {
                            asset.Imports[pkgIdx].ObjectName = FName.FromString(asset, newPkgPath);
                            Console.WriteLine($"    pkg   -> {newPkgPath}");
                        }
                    }
                    changes++;
                }
            }
        }

        var outputFileName = root.TryGetProperty("output_filename", out var ofProp)
            ? ofProp.GetString()!
            : Path.GetFileNameWithoutExtension(templatePath);
        Directory.CreateDirectory(outputDir);
        var outputPath = Path.Combine(outputDir, $"{outputFileName}.uasset");
        asset.Write(outputPath);
        Console.WriteLine($"Changed {changes} import(s). Written: {outputFileName}.uasset + .uexp to {outputDir}");
    }

    // ========================================================================
    // --patch-export-props: Patch properties on the main export directly
    // ========================================================================
    static void PatchExportProps(string configPath, string templatePath, string outputDir)
    {
        if (!File.Exists(configPath)) { Console.WriteLine($"Error: Config not found: {configPath}"); return; }
        if (!File.Exists(templatePath)) { Console.WriteLine($"Error: Template not found: {templatePath}"); return; }
        
        var configJson = File.ReadAllText(configPath);
        using var doc = JsonDocument.Parse(configJson);
        var root = doc.RootElement;
        
        Console.WriteLine($"Loading: {Path.GetFileName(templatePath)}");
        var asset = new UAsset(templatePath, EngineVersion.VER_UE5_5, Mappings);
        
        var outputFileName = root.TryGetProperty("output_filename", out var ofProp)
            ? ofProp.GetString()!
            : Path.GetFileNameWithoutExtension(templatePath);
        
        // Find the first NormalExport (typically Export[0])
        NormalExport? mainExport = null;
        foreach (var export in asset.Exports)
        {
            if (export is NormalExport ne)
            {
                mainExport = ne;
                break;
            }
        }
        if (mainExport == null)
        {
            // Try DataTableExport
            foreach (var export in asset.Exports)
            {
                if (export is DataTableExport dte)
                {
                    mainExport = dte;
                    break;
                }
            }
        }
        if (mainExport == null) { Console.WriteLine("Error: No NormalExport found"); return; }
        
        Console.WriteLine($"  Export: {mainExport.ObjectName.Value.Value}");
        
        // Apply patches on the export's properties
        if (root.TryGetProperty("patches", out var patches))
        {
            ApplyPatches(mainExport.Data, patches, asset);
            Console.WriteLine("  Applied export property patches");
        }
        
        asset.ResolveAncestries();
        // WRITE_VERSIONED=1: clear PKG_UnversionedProperties before writing so the
        // patched asset is serialized WITH property tags (versioned). The client
        // engine reads both formats (server-cooked tables load fine in b1), so a
        // versioned write sidesteps the unversioned schema-contract entirely.
        if (Environment.GetEnvironmentVariable("WRITE_VERSIONED") == "1")
        {
            asset.PackageFlags &= ~EPackageFlags.PKG_UnversionedProperties;
            Console.WriteLine("  WRITE_VERSIONED: cleared PKG_UnversionedProperties (tagged write)");
            // Unversioned parses produce dummy FNames (names resolved via mappings,
            // absent from the file's name map). A tagged write serializes each
            // property NAME, so every dummy FName must be materialized into the
            // name map first, else DummyFNameSerializationException.
            int n = 0;
            foreach (var prop in mainExport.Data) n += MaterializeNames(prop, asset);
            // DataTableExport rows live in Table.Data (row structs), NOT Data.
            if (mainExport is DataTableExport dte && dte.Table?.Data != null)
            {
                foreach (var row in dte.Table.Data)
                {
                    n += MaterializeNames(row, asset);
                    n += MaterializeTypeNames(row, asset);
                }
            }
            // Tagged writes also serialize each property's TYPE name tree
            // ("ArrayProperty", inner types, struct types). Unversioned files
            // never store these, so materialize them too.
            foreach (var tn in EnginePropertyTypeNames) n += MaterializeNameString(asset, tn);
            foreach (var prop in mainExport.Data) n += MaterializeTypeNames(prop, asset);
            Console.WriteLine($"  WRITE_VERSIONED: materialized {n} names into name map");
        }
        Directory.CreateDirectory(outputDir);
        var outputPath = Path.Combine(outputDir, $"{outputFileName}.uasset");
        asset.Write(outputPath);
        Console.WriteLine($"Written: {outputFileName}.uasset + {outputFileName}.uexp to {outputDir}");
    }

    // --align-imports: Rebuild a child DataTable's import table so it is a
    // superset of the composite's, with shared imports at IDENTICAL indices.
    // The engine's CompositeDataTable merge resolves copied child-row import
    // indices against the composite's import table; child tables whose imports
    // are ordered differently produce garbage refs (client TArray crash,
    // 2026-09-25 bisect). Every import reference in the child (export headers,
    // row properties, recursively through struct/array/map/set containers) is
    // remapped; child-only imports are appended after the composite set.
    static string ImportKey(UAsset a, Import imp)
    {
        string outer = "0";
        int oi = imp.OuterIndex != null ? imp.OuterIndex.Index : 0;
        if (oi < 0)
        {
            int i = -oi - 1;
            var list = a.Imports;
            if (i >= 0 && i < list.Count)
            {
                var cur = list[i];
                int guard = 0;
                while (cur.OuterIndex != null && cur.OuterIndex.Index < 0 && guard++ < 16)
                {
                    int j = -cur.OuterIndex.Index - 1;
                    if (j < 0 || j >= list.Count) break;
                    cur = list[j];
                }
                outer = cur.ObjectName.Value != null ? (cur.ObjectName.Value.Value ?? "") : "";
            }
        }
        string s(FName f) => f.Value != null ? (f.Value.Value ?? "") : "";
        return s(imp.ClassPackage) + "|" + s(imp.ClassName) + "|" + s(imp.ObjectName) + "|" + outer;
    }

    static Import CloneImportFor(UAsset child, Import imp, int outerIndex)
    {
        string s(FName f) => f.Value != null ? (f.Value.Value ?? "") : "";
        return new Import(
            new FName(child, s(imp.ClassPackage)),
            new FName(child, s(imp.ClassName)),
            new FPackageIndex(outerIndex),
            new FName(child, s(imp.ObjectName)),
            false);
    }

    static void WalkRemapProps(IEnumerable<PropertyData> props, Func<int, int> map)
    {
        foreach (var p in props)
        {
            switch (p)
            {
                case ObjectPropertyData opd:
                    if (opd.Value != null && opd.Value.Index < 0)
                        opd.Value = new FPackageIndex(map(opd.Value.Index));
                    break;
                case StructPropertyData spd:
                    WalkRemapProps(spd.Value, map);
                    break;
                case ArrayPropertyData apd:
                    if (apd.Value != null) WalkRemapProps(apd.Value, map);
                    break;
                case MapPropertyData mpd:
                    if (mpd.Value != null)
                    {
                        foreach (var kv in mpd.Value)
                        {
                            if (kv.Key != null) WalkRemapProps(new[] { kv.Key }, map);
                            if (kv.Value != null) WalkRemapProps(new[] { kv.Value }, map);
                        }
                    }
                    break;
            }
        }
    }

    static void AlignImports(string compPath, string childPath, string outputDir)
    {
        if (!Path.IsPathRooted(compPath)) compPath = Path.Combine(RootDir, compPath);
        if (!Path.IsPathRooted(childPath)) childPath = Path.Combine(RootDir, childPath);
        var comp = new UAsset(compPath, EngineVersion.VER_UE5_5, Mappings);
        var child = new UAsset(childPath, EngineVersion.VER_UE5_5, Mappings);
        Console.WriteLine($"Aligning imports: child={Path.GetFileName(childPath)} ({child.Imports.Count}) -> composite={Path.GetFileName(compPath)} ({comp.Imports.Count})");

        var compKeyToIdx = new Dictionary<string, int>();
        for (int i = 0; i < comp.Imports.Count; i++)
        {
            var k = ImportKey(comp, comp.Imports[i]);
            if (!compKeyToIdx.ContainsKey(k)) compKeyToIdx[k] = i;
        }

        // New table = composite imports verbatim (same order => outer chains stay valid)
        var newImports = new List<Import>();
        foreach (var ci in comp.Imports)
            newImports.Add(CloneImportFor(child, ci, ci.OuterIndex != null ? ci.OuterIndex.Index : 0));

        // Map child imports: shared keys -> composite index; child-only -> appended
        var remap = new int[child.Imports.Count];
        int next = newImports.Count;
        for (int i = 0; i < child.Imports.Count; i++)
        {
            var k = ImportKey(child, child.Imports[i]);
            if (compKeyToIdx.TryGetValue(k, out var ci))
            {
                remap[i] = ci;
            }
            else
            {
                var oldImp = child.Imports[i];
                int newOuter = 0;
                if (oldImp.OuterIndex != null && oldImp.OuterIndex.Index < 0)
                {
                    int j = -oldImp.OuterIndex.Index - 1;
                    newOuter = (j >= 0 && j < remap.Length && j < i) ? -(remap[j] + 1) : oldImp.OuterIndex.Index;
                }
                newImports.Add(CloneImportFor(child, oldImp, newOuter));
                remap[i] = next++;
            }
        }

        int MapRef(int idx)
        {
            if (idx >= 0) return idx;
            int old = -idx - 1;
            if (old >= 0 && old < remap.Length) return -(remap[old] + 1);
            return idx;
        }

        foreach (var exp in child.Exports)
        {
            if (exp.ClassIndex != null) exp.ClassIndex = new FPackageIndex(MapRef(exp.ClassIndex.Index));
            if (exp.SuperIndex != null) exp.SuperIndex = new FPackageIndex(MapRef(exp.SuperIndex.Index));
            if (exp.TemplateIndex != null) exp.TemplateIndex = new FPackageIndex(MapRef(exp.TemplateIndex.Index));
            if (exp.OuterIndex != null && exp.OuterIndex.Index < 0)
                exp.OuterIndex = new FPackageIndex(MapRef(exp.OuterIndex.Index));
            if (exp is NormalExport ne && ne.Data != null) WalkRemapProps(ne.Data, MapRef);
            if (exp is DataTableExport dte && dte.Table != null && dte.Table.Data != null)
                foreach (var row in dte.Table.Data) WalkRemapProps(row.Value, MapRef);
        }

        child.Imports = newImports;
        Directory.CreateDirectory(outputDir);
        var baseName = Path.GetFileNameWithoutExtension(childPath);
        var outPath = Path.Combine(outputDir, baseName + ".uasset");
        child.Write(outPath);
        Console.WriteLine($"Written: {baseName}.uasset (+ .uexp) to {outputDir} — imports now {newImports.Count} (composite-aligned)");
    }

    static readonly string[] EnginePropertyTypeNames =
    {
        "ObjectProperty", "IntProperty", "FloatProperty", "BoolProperty", "ByteProperty",
        "EnumProperty", "StructProperty", "ArrayProperty", "MapProperty", "NameProperty",
        "StrProperty", "TextProperty", "DoubleProperty", "Int64Property", "Int32Property",
        "Int16Property", "Int8Property", "UInt64Property", "UInt32Property", "UInt16Property",
        "UInt8Property", "ClassProperty", "SoftObjectProperty", "SoftClassProperty",
        "AssetObjectProperty", "AssetClassProperty", "DelegateProperty", "InterfaceProperty",
        "MulticastDelegateProperty", "SetProperty", "None", "Generic"
    };

    static int MaterializeNameString(UAsset asset, string s)
    {
        if (string.IsNullOrEmpty(s)) return 0;
        try { asset.SearchNameReference(new FString(s)); return 0; } // present
        catch (NameMapOutOfRangeException) { }
        FName.FromString(asset, s);
        return 1;
    }

    // Materialize type-name FNames (dummy or unmapped) for tagged writes.
    static int MaterializeTypeNames(PropertyData prop, UAsset asset)
    {
        int count = 0;
        switch (prop)
        {
            case StructPropertyData spd:
            {
                int c;
                if (spd.StructType != null) { spd.StructType = MaterializeFName(spd.StructType, asset, out c); count += c; }
                foreach (var inner in spd.Value) count += MaterializeTypeNames(inner, asset);
                break;
            }
            case ArrayPropertyData apd:
            {
                int c;
                if (apd.ArrayType != null) { apd.ArrayType = MaterializeFName(apd.ArrayType, asset, out c); count += c; }
                // Empty struct-typed arrays need an inner StructType for tagged
                // writes; resolve it from the usmap schema and register it via
                // ArrayStructTypeOverride (same mechanism ArrayPropertyData.Write
                // falls back to).
                if (apd.Value.Length == 0 && apd.ArrayType?.Value?.Value == "StructProperty"
                    && asset.Mappings != null && !asset.ArrayStructTypeOverride.ContainsKey(apd.Name.Value.Value)
                    && asset.Mappings.TryGetPropertyData<UsmapArrayData>(apd.Name, apd.Ancestry, asset, out var mArr)
                    && mArr != null && mArr.InnerType is UsmapStructData uStr)
                {
                    asset.ArrayStructTypeOverride[apd.Name.Value.Value] = new FString(uStr.StructType);
                    count++;
                }
                foreach (var inner in apd.Value.OfType<PropertyData>()) count += MaterializeTypeNames(inner, asset);
                break;
            }
            case MapPropertyData mpd:
            {
                int c;
                if (mpd.KeyType != null) { mpd.KeyType = MaterializeFName(mpd.KeyType, asset, out c); count += c; }
                if (mpd.ValueType != null) { mpd.ValueType = MaterializeFName(mpd.ValueType, asset, out c); count += c; }
                foreach (var kv in mpd.Value)
                {
                    if (kv.Key is PropertyData kp) count += MaterializeTypeNames(kp, asset);
                    if (kv.Value is PropertyData vp) count += MaterializeTypeNames(vp, asset);
                }
                break;
            }
            case EnumPropertyData epd:
            {
                int c;
                if (epd.EnumType != null) { epd.EnumType = MaterializeFName(epd.EnumType, asset, out c); count += c; }
                break;
            }
            case BytePropertyData bpd:
            {
                int c;
                if (bpd.EnumType != null) { bpd.EnumType = MaterializeFName(bpd.EnumType, asset, out c); count += c; }
                break;
            }
            case RawStructPropertyData rsp:
            {
                int c;
                if (rsp.StructType != null) { rsp.StructType = MaterializeFName(rsp.StructType, asset, out c); count += c; }
                break;
            }
        }
        return count;
    }

    // Re-register any dummy FName (unversioned parse) into the asset's name map.
    // Returns the materialized FName; assign it back at the call site.
    static FName MaterializeFName(FName fname, UAsset asset, out int count)
    {
        count = 0;
        if (fname != null && fname.IsDummy && !string.IsNullOrEmpty(fname.Value?.Value))
        {
            var made = FName.FromString(asset, fname.Value.Value);
            count = 1;
            return made;
        }
        return fname;
    }

    static int MaterializeNames(PropertyData prop, UAsset asset)
    {
        int count = 0;
        if (string.IsNullOrEmpty(prop.Name.Value?.Value) is false && prop.Name.IsDummy)
        {
            prop.Name = FName.FromString(asset, prop.Name.Value.Value);
            count++;
        }
        if (prop is NamePropertyData npd && npd.Value?.IsDummy == true)
        {
            npd.Value = FName.FromString(asset, npd.Value.Value.Value);
            count++;
        }
        // Enum values serialize as FNames in tagged writes.
        if (prop is EnumPropertyData epd && epd.Value != null && epd.Value.IsDummy)
        {
            epd.Value = FName.FromString(asset, epd.Value.Value.Value);
            count++;
        }
        if (prop is StructPropertyData spd)
            foreach (var inner in spd.Value) count += MaterializeNames(inner, asset);
        else if (prop is ArrayPropertyData apd)
            foreach (var inner in apd.Value.OfType<PropertyData>()) count += MaterializeNames(inner, asset);
        else if (prop is MapPropertyData mpd)
            foreach (var kv in mpd.Value)
            {
                if (kv.Key is PropertyData kp) count += MaterializeNames(kp, asset);
                if (kv.Value is PropertyData vp) count += MaterializeNames(vp, asset);
            }
        return count;
    }

    // ========================================================================
    // --patch-named-exports: Patch properties on specific named exports
    // ========================================================================
    static void PatchNamedExports(string configPath, string templatePath, string outputDir)
    {
        if (!File.Exists(configPath)) { Console.WriteLine($"Error: Config not found: {configPath}"); return; }
        if (!File.Exists(templatePath)) { Console.WriteLine($"Error: Template not found: {templatePath}"); return; }
        
        var configJson = File.ReadAllText(configPath);
        using var doc = JsonDocument.Parse(configJson);
        var root = doc.RootElement;
        
        if (!root.TryGetProperty("exports", out var exportPatches))
        {
            Console.WriteLine("Error: Config must have 'exports' array with {export_name, patches} entries");
            return;
        }
        
        Console.WriteLine($"Loading: {Path.GetFileName(templatePath)}");
        var asset = new UAsset(templatePath, EngineVersion.VER_UE5_5, Mappings);
        
        var outputFileName = root.TryGetProperty("output_filename", out var ofProp)
            ? ofProp.GetString()!
            : Path.GetFileNameWithoutExtension(templatePath);
        
        int patched = 0;
        foreach (var exportSpec in exportPatches.EnumerateArray())
        {
            var exportName = exportSpec.GetProperty("export_name").GetString()!;
            
            Export? targetExport = null;
            foreach (var export in asset.Exports)
            {
                if (export.ObjectName.Value.Value == exportName)
                {
                    targetExport = export;
                    break;
                }
            }
            
            if (targetExport == null)
            {
                Console.WriteLine($"  Warning: Export '{exportName}' not found, skipping");
                continue;
            }
            
            NormalExport? normalExport = null;
            if (targetExport is NormalExport ne)
            {
                normalExport = ne;
            }
            else if (targetExport is RawExport rawExp)
            {
                try
                {
                    var converted = rawExp.ConvertToChildExport<NormalExport>();
                    var reader = new AssetBinaryReader(new MemoryStream(rawExp.Data ?? []))
                    {
                        Asset = asset
                    };
                    converted.Data = new List<PropertyData>();
                    var nextStarting = rawExp.Data?.Length ?? 0;
                    converted.Read(reader, nextStarting);
                    var idx = asset.Exports.IndexOf(rawExp);
                    asset.Exports[idx] = converted;
                    normalExport = converted;
                    Console.WriteLine($"  Reparsed RawExport '{exportName}' as NormalExport ({converted.Data?.Count ?? 0} properties)");
                }
                catch (Exception convEx)
                {
                    Console.WriteLine($"  Warning: RawExport reparse failed for '{exportName}': {convEx.Message}");
                    continue;
                }
            }
            
            if (normalExport == null)
            {
                Console.WriteLine($"  Warning: Export '{exportName}' is not a NormalExport, skipping");
                continue;
            }
            
            if (exportSpec.TryGetProperty("patches", out var patches))
            {
                ApplyPatches(normalExport.Data, patches, asset);
                Console.WriteLine($"  Patched export: {exportName}");
                patched++;
            }
        }
        
        Console.WriteLine($"Patched {patched} exports.");
        
        asset.ResolveAncestries();
        Directory.CreateDirectory(outputDir);
        var outputPath = Path.Combine(outputDir, $"{outputFileName}.uasset");
        asset.Write(outputPath);
        Console.WriteLine($"Written: {outputFileName}.uasset + {outputFileName}.uexp to {outputDir}");
    }
    
    // ========================================================================
    // --patch-rows: Patch existing DataTable rows by RowName
    // ========================================================================
    static void PatchRows(string configPath, string templatePath, string outputDir)
    {
        if (!File.Exists(configPath)) { Console.WriteLine($"Error: Config not found: {configPath}"); return; }
        if (!File.Exists(templatePath)) { Console.WriteLine($"Error: Template not found: {templatePath}"); return; }
        
        var configJson = File.ReadAllText(configPath);
        using var doc = JsonDocument.Parse(configJson);
        var root = doc.RootElement;
        
        if (!root.TryGetProperty("patches", out var rowPatches))
        {
            Console.WriteLine("Error: Config must have 'patches' array with {row_name, patches} entries");
            return;
        }
        
        Console.WriteLine($"Loading template: {Path.GetFileName(templatePath)}");
        var asset = new UAsset(templatePath, EngineVersion.VER_UE5_5, Mappings);
        
        var dtExport = FindDataTable(asset);
        if (dtExport == null) return;
        
        Console.WriteLine($"Existing rows: {dtExport.Table.Data.Count}");
        
        var outputFileName = root.TryGetProperty("output_filename", out var ofProp)
            ? ofProp.GetString()!
            : Path.GetFileNameWithoutExtension(templatePath);
        
        int patched = 0;
        foreach (var rowPatch in rowPatches.EnumerateArray())
        {
            var rowName = rowPatch.GetProperty("row_name").GetString()!;
            
            StructPropertyData? targetRow = null;
            foreach (var row in dtExport.Table.Data)
            {
                if (row is StructPropertyData spd && spd.Name.Value.Value == rowName)
                {
                    targetRow = spd;
                    break;
                }
            }
            
            if (targetRow == null)
            {
                Console.WriteLine($"  Warning: Row '{rowName}' not found, skipping");
                continue;
            }
            
            if (rowPatch.TryGetProperty("patches", out var patches))
            {
                ApplyPatches(targetRow.Value, patches, asset);
                Console.WriteLine($"  Patched row: {rowName}");
                patched++;
            }
        }
        
        Console.WriteLine($"Patched {patched} rows.");
        Console.WriteLine($"Total rows: {dtExport.Table.Data.Count}");
        asset.ResolveAncestries();
        
        Directory.CreateDirectory(outputDir);
        var outputPath = Path.Combine(outputDir, $"{outputFileName}.uasset");
        asset.Write(outputPath);
        Console.WriteLine($"Written: {outputFileName}.uasset + {outputFileName}.uexp to {outputDir}");
    }
    
    // ========================================================================
    // --patch-cdo-arrays: Generic CDO array patching
    // ========================================================================
    static void PatchCdoArrays(string configPath, string templatePath, string outputDir)
    {
        if (!File.Exists(configPath)) { Console.WriteLine($"Error: Config not found: {configPath}"); return; }
        if (!File.Exists(templatePath)) { Console.WriteLine($"Error: Template not found: {templatePath}"); return; }
        
        var configJson = File.ReadAllText(configPath);
        using var doc = JsonDocument.Parse(configJson);
        var root = doc.RootElement;
        
        if (!root.TryGetProperty("arrays", out _))
        {
            Console.WriteLine("Error: Config must have 'arrays'");
            return;
        }
        
        var outputFileName = root.TryGetProperty("output_filename", out var ofProp)
            ? ofProp.GetString()!
            : Path.GetFileNameWithoutExtension(templatePath);
        
        Console.WriteLine($"Loading: {Path.GetFileName(templatePath)}");
        DebugPrintSchema("MTVehicleColorSlot");
        DebugPrintSchema("MTVehicleColor");
        var asset = new UAsset(templatePath, EngineVersion.VER_UE5_5, Mappings);
        
        NormalExport? cdoExport = null;
        foreach (var export in asset.Exports)
        {
            if (export.ObjectName.Value.Value.StartsWith("Default__"))
            {
                if (export is NormalExport ne)
                {
                    cdoExport = ne;
                    break;
                }
                else if (export is RawExport rawExp)
                {
                    try
                    {
                        var converted = rawExp.ConvertToChildExport<NormalExport>();
                        var reader = new AssetBinaryReader(new MemoryStream(rawExp.Data ?? []))
                        {
                            Asset = asset
                        };
                        converted.Data = new List<PropertyData>();
                        var nextStarting = rawExp.Data?.Length ?? 0;
                        converted.Read(reader, nextStarting);
                        // Replace in asset's exports list
                        var idx = asset.Exports.IndexOf(rawExp);
                        asset.Exports[idx] = converted;
                        cdoExport = converted;
                        Console.WriteLine($"  Reparsed RawExport CDO as NormalExport ({converted.Data?.Count ?? 0} properties)");
                        break;
                    }
                    catch (Exception convEx)
                    {
                        Console.WriteLine($"  Warning: CDO RawExport reparse failed: {convEx.Message}");
                        Console.WriteLine(convEx.ToString());
                    }
                }
            }
        }
        
        if (cdoExport == null)
        {
            Console.WriteLine("Error: No Default__ CDO export found");
            return;
        }
        
        // Apply CDO-level property patches (not array entries)
        if (root.TryGetProperty("cdo_patches", out var cdoPatches))
        {
            ApplyPatches(cdoExport.Data, cdoPatches, asset);
            Console.WriteLine("  Applied CDO patches");
        }
        
        foreach (var arraySpec in root.GetProperty("arrays").EnumerateArray())
        {
            var propertyName = arraySpec.GetProperty("property_name").GetString()!;
            
            ArrayPropertyData? arrProp = null;
            StructPropertyData? fallbackTemplate = null;
            foreach (var prop in cdoExport.Data)
            {
                if (prop.Name.Value.Value == propertyName && prop is ArrayPropertyData ap)
                { arrProp = ap; break; }
            }
            
            bool hasEntriesToAdd = arraySpec.TryGetProperty("entries", out var entriesCheck) && entriesCheck.GetArrayLength() > 0;
            if (arrProp == null || (arrProp.Value.Length == 0 && hasEntriesToAdd))
            {
                // Load struct template (and array metadata if creating) from template_source
                if (arraySpec.TryGetProperty("template_source", out var tsProp))
                {
                    var templatePath2 = tsProp.GetString()!;
                    if (!File.Exists(templatePath2))
                    {
                        Console.WriteLine($"  Error: Template not found: {templatePath2}");
                        continue;
                    }
                    var templateAsset = new UAsset(templatePath2, EngineVersion.VER_UE5_5, Mappings);
                    NormalExport? templateCdo = null;
                    foreach (var exp in templateAsset.Exports)
                    {
                        if (exp is NormalExport ne && exp.ObjectName.Value.Value.StartsWith("Default__"))
                        { templateCdo = ne; break; }
                    }
                    if (templateCdo == null)
                    {
                        Console.WriteLine($"  Error: No CDO in template for {propertyName}");
                        continue;
                    }
                    ArrayPropertyData? templateArr = null;
                    foreach (var p in templateCdo.Data)
                    {
                        if (p.Name.Value.Value == propertyName && p is ArrayPropertyData ap)
                        { templateArr = ap; break; }
                    }
                    if (templateArr == null || templateArr.Value.Length == 0)
                    {
                        Console.WriteLine($"  Error: No {propertyName} in template");
                        continue;
                    }
                    fallbackTemplate = (StructPropertyData)templateArr.Value[0];
                    if (arrProp == null)
                    {
                        // Clone array metadata (ArrayType, DummyStruct, PropertyTypeName) for versioned/server writes
                        arrProp = (ArrayPropertyData)templateArr.Clone();
                        arrProp.Value = [];
                        TransferPropertyNames(arrProp, asset);
                        cdoExport.Data.Add(arrProp);
                        Console.WriteLine($"  Created {propertyName} array from template");
                    }
                    else
                    {
                        Console.WriteLine($"  Loaded {propertyName} struct template from template_source");
                    }
                }
                else if (arrProp == null)
                {
                    Console.WriteLine($"  Error: No {propertyName} array found in CDO");
                    continue;
                }
            }
            
            Console.WriteLine($"  Existing {propertyName}: {arrProp.Value.Length}");
            bool replaceArray = arraySpec.TryGetProperty("replace", out var replaceProp) && replaceProp.GetBoolean();
            var configList = replaceArray
                ? new List<PropertyData>()
                : new List<PropertyData>(arrProp.Value);
            if (replaceArray)
                Console.WriteLine($"  Replace mode: clearing existing {propertyName} entries");
            var templateEntry = arrProp.Value.Length > 0
                ? (StructPropertyData)arrProp.Value[0]
                : fallbackTemplate!;
            
            foreach (var entry in arraySpec.GetProperty("entries").EnumerateArray())
            {
                var newEntry = (StructPropertyData)templateEntry.Clone();
                TransferPropertyNames(newEntry, asset);
                if (entry.TryGetProperty("patches", out var patches))
                    ApplyPatches(newEntry.Value, patches, asset);
                configList.Add(newEntry);
                Console.WriteLine($"  Added {propertyName} entry");
            }
            
            arrProp.Value = configList.ToArray();
            Console.WriteLine($"  Total {propertyName}: {arrProp.Value.Length}");
        }
        
        asset.ResolveAncestries();
        
        Directory.CreateDirectory(outputDir);
        var outputPath = Path.Combine(outputDir, $"{outputFileName}.uasset");
        asset.Write(outputPath);
        Console.WriteLine($"Written: {outputFileName}.uasset + .uexp to {outputDir}");
    }
    
    // ========================================================================
    // Cross-asset FName transfer (for --patch-cdo-arrays template_source clones)
    // ========================================================================
    // An FName cloned from a template asset keeps the TEMPLATE's name-map
    // index; serializing it into the target asset would write the WRONG name.
    // Rebind every FName in a cloned property tree by string value —
    // AddNameReference dedups, so existing names keep their index.
    // Not remapped: FPackageIndex object refs (import tables differ per
    // asset — cross-asset templates must not carry object references).
    static FName TransferOrKeep(FName fname, UAsset asset)
    {
        if (fname == null || fname.IsDummy) return fname;
        if (fname.Asset == null || ReferenceEquals(fname.Asset, asset)) return fname;
        var val = fname.Value;
        if (val == null) return fname;
        return new FName(asset, val, fname.Number);
    }

    static void TransferPropertyNames(PropertyData prop, UAsset asset)
    {
        if (prop == null) return;
        prop.Name = TransferOrKeep(prop.Name, asset);
        if (prop.PropertyTypeName?.Nodes != null)
        {
            for (int i = 0; i < prop.PropertyTypeName.Nodes.Count; i++)
            {
                var node = prop.PropertyTypeName.Nodes[i];
                node.Name = TransferOrKeep(node.Name, asset);
                prop.PropertyTypeName.Nodes[i] = node;
            }
        }

        switch (prop)
        {
            case StructPropertyData sp:
                sp.StructType = TransferOrKeep(sp.StructType, asset);
                if (sp.Value != null)
                    foreach (var child in sp.Value) TransferPropertyNames(child, asset);
                break;
            case ArrayPropertyData ap:
                ap.ArrayType = TransferOrKeep(ap.ArrayType, asset);
                if (ap.DummyStruct != null)
                    TransferPropertyNames(ap.DummyStruct, asset);
                if (ap.Value != null)
                    foreach (var child in ap.Value) TransferPropertyNames(child, asset);
                break;
            case MapPropertyData mp:
                mp.KeyType = TransferOrKeep(mp.KeyType, asset);
                mp.ValueType = TransferOrKeep(mp.ValueType, asset);
                if (mp.Value != null)
                {
                    var newMap = new TMap<PropertyData, PropertyData>();
                    foreach (var kvp in mp.Value)
                    {
                        TransferPropertyNames(kvp.Key, asset);
                        TransferPropertyNames(kvp.Value, asset);
                        newMap.Add(kvp.Key, kvp.Value);
                    }
                    mp.Value = newMap;
                }
                break;
            case NamePropertyData np:
                np.Value = TransferOrKeep(np.Value, asset);
                break;
            case EnumPropertyData ep:
                ep.EnumType = TransferOrKeep(ep.EnumType, asset);
                ep.Value = TransferOrKeep(ep.Value, asset);
                break;
            case SoftObjectPropertyData so:
                // FSoftObjectPath/FTopLevelAssetPath are structs; AssetPath
                // carries two FNames, SubPathString is a plain FString.
                so.Value = new FSoftObjectPath(
                    new FTopLevelAssetPath(
                        TransferOrKeep(so.Value.AssetPath.PackageName, asset),
                        TransferOrKeep(so.Value.AssetPath.AssetName, asset)),
                    so.Value.SubPathString);
                break;
        }
    }

    // ========================================================================
    // Deep row cloning for --add-rows
    // ========================================================================
    // PropertyData.Clone() copies container PROPERTY objects but shares their
    // children (StructPropertyData.Value / ArrayPropertyData.Value /
    // MapPropertyData.Value entries). Applying a patch to a cloned row then
    // writes straight through into the vanilla template row in the same
    // asset. Clone every container level so a new row owns its full tree.
    static PropertyData DeepCloneProperty(PropertyData prop)
    {
        if (prop == null) return null;
        var clone = (PropertyData)prop.Clone();
        switch (prop)
        {
            case StructPropertyData sp when sp.Value != null:
                ((StructPropertyData)clone).Value = sp.Value.Select(DeepCloneProperty).ToList();
                break;
            case ArrayPropertyData ap when ap.Value != null:
                ((ArrayPropertyData)clone).Value = ap.Value.Select(DeepCloneProperty).ToArray();
                break;
            case MapPropertyData mp when mp.Value != null:
                var freshMap = new TMap<PropertyData, PropertyData>();
                foreach (var kvp in mp.Value)
                    freshMap.Add(DeepCloneProperty(kvp.Key), DeepCloneProperty(kvp.Value));
                ((MapPropertyData)clone).Value = freshMap;
                break;
        }
        return clone;
    }

    // ========================================================================
    // Property Patch Engine
    // ========================================================================
    static void ApplyPatches(IList<PropertyData> properties, JsonElement patches, UAsset asset)
    {
        foreach (var patch in patches.EnumerateArray())
        {
            var path = patch.GetProperty("path").GetString()!;
            var op = patch.GetProperty("op").GetString()!;
            ApplyPatch(properties, path, op, patch, asset);
        }
    }
    
    static void ApplyPatch(IList<PropertyData> properties, string path, string op, JsonElement patch, UAsset asset)
    {
        switch (op)
        {
            case "set":
            {
                var prop = ResolveProperty(properties, path);
                if (prop == null && !path.Contains('.'))
                {
                    // Cloned entries from zero-masked vanilla structs (e.g.
                    // Export_Harbor's existing DemandConfigs) omit
                    // default-valued fields entirely, so a scalar 'set' has
                    // nothing to hit. Create the field instead of warning —
                    // the unversioned header generator matches properties by
                    // name, so append order is irrelevant.
                    var newVal = patch.GetProperty("value");
                    if (newVal.ValueKind == JsonValueKind.Number)
                    {
                        // "2.0" stays Float even when the value is whole;
                        // "10" is Int. Distinguish via the raw JSON text.
                        bool isFloat = newVal.GetRawText().Contains('.');
                        prop = isFloat
                            ? new FloatPropertyData(new FName(asset, path))
                            : new IntPropertyData(new FName(asset, path));
                    }
                    else if (newVal.ValueKind is JsonValueKind.True or JsonValueKind.False)
                    {
                        prop = new BoolPropertyData(new FName(asset, path));
                    }
                    if (prop != null)
                    {
                        asset.AddNameReference(FString.FromString(prop.PropertyType.Value));
                        properties.Add(prop);
                        Console.WriteLine($"    Added missing property '{path}' ({prop.PropertyType})");
                    }
                }
                if (prop == null) { Console.WriteLine($"    Warning: Property '{path}' not found for 'set'"); break; }
                var val = patch.GetProperty("value");
                switch (val.ValueKind)
                {
                    case JsonValueKind.Number:
                        SetNumericProperty(prop, val.GetSingle());
                        break;
                    case JsonValueKind.True:
                    case JsonValueKind.False:
                        if (prop is BoolPropertyData bp) { bp.Value = val.GetBoolean(); bp.IsZero = !val.GetBoolean(); }
                        break;
                    case JsonValueKind.String:
                        if (prop is StrPropertyData sp) sp.Value = FString.FromString(val.GetString());
                        else if (prop is NamePropertyData np) np.Value = FName.FromString(asset, val.GetString()!);
                        else if (prop is TextPropertyData tp)
                        {
                            tp.Namespace = FString.FromString("");
                            tp.Value = FString.FromString(val.GetString()!);
                            tp.CultureInvariantString = FString.FromString(val.GetString()!);
                            tp.HistoryType = TextHistoryType.Base;
                        }
                        else if (prop is SoftObjectPropertyData softStr)
                        {
                            // 0.7.19 CargoRow format: soft class ref stored with the
                            // class name in AssetName and an empty PackageName
                            softStr.Value = new FSoftObjectPath(
                                new FTopLevelAssetPath(new FName(asset, 0), FName.FromString(asset, val.GetString()!)), null);
                            Console.WriteLine($"    set (soft path): {path} -> {val.GetString()}");
                        }
                        else
                        {
                            Console.WriteLine($"    [type-probe] cannot set string on '{path}': {prop.GetType().Name}");
                        }
                        break;
                }
                break;
            }
            
            case "remove":
            {
                // Vanilla convention for "not hand-carryable": omit bCanPickup
                // entirely (pallets/heavy cargo never serialize the bool; absence
                // = class default False). A serialized False bool is a tag the
                // vanilla loader never normally sees on these CDOs.
                var prop = ResolveProperty(properties, path);
                if (prop != null)
                {
                    properties.Remove(prop);
                    Console.WriteLine($"    Removed property '{path}' ({prop.GetType().Name})");
                }
                else
                {
                    Console.WriteLine($"    remove: property '{path}' not present (no-op)");
                }
                break;
            }
            
            case "set_enum":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is EnumPropertyData ep)
                {
                    // Qualify with the property's enum type and add to the
                    // NameMap (FName.FromString) — DefineDummy leaves a dummy
                    // FName that newer UAssetAPI refuses to serialize.
                    var enumTypeName = ep.EnumType?.Value?.Value;
                    var val = patch.GetProperty("value").GetString()!;
                    ep.Value = !string.IsNullOrEmpty(enumTypeName) && !val.Contains("::")
                        ? FName.FromString(asset, $"{enumTypeName}::{val}")
                        : FName.FromString(asset, val);
                }
                break;
            }
            
            case "set_enum_array":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is ArrayPropertyData arr)
                    SetEnumArray(arr, patch.GetProperty("values"), asset,
                        patch.GetProperty("enum_type").GetString()!);
                break;
            }
            
            case "set_localization_guid":
            {
                var prop = ResolveProperty(properties, path);
                if (prop != null)
                {
                    string? displayText = patch.TryGetProperty("value", out var vProp) ? vProp.GetString() : null;
                    SetLocalizationGuid(prop, displayText);
                }
                else
                {
                    // A property equal to its parent default is not serialised into a cooked
                    // CDO, so this patch would silently do nothing. Say so loudly: the Python
                    // build gates fail on this line.
                    Console.WriteLine($"    WARNING: property absent, patch skipped: {path}");
                }
                break;
            }
            
            case "set_or_create_localization_guid":
            {
                // Text properties that equal the parent default are NOT serialised into a
                // cooked CDO, so set_localization_guid silently no-ops on them (e.g.
                // MissionPointName on DPs cloned from Factory_Bottle -> nameless delivery
                // point on the board). Create the property when it is absent.
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                string? displayText = patch.TryGetProperty("value", out var vProp) ? vProp.GetString() : null;
                if (prop is TextPropertyData)
                {
                    SetLocalizationGuid(prop, displayText);
                }
                else if (prop != null)
                {
                    SetLocalizationGuid(prop, displayText);
                }
                else if (container != null)
                {
                    asset.AddNameReference(FString.FromString("TextProperty"));
                    var leafName = FName.FromString(asset, path.Split('.').Last());
                    var newProp = new TextPropertyData(leafName);
                    newProp.Flags = ETextFlag.CultureInvariant;
                    newProp.HistoryType = TextHistoryType.None;
                    newProp.Namespace = FString.FromString("");
                    newProp.Value = FString.FromString("");
                    newProp.CultureInvariantString = FString.FromString(displayText ?? "");
                    container.Add(newProp);
                    Console.WriteLine($"    Created text: {path} = {displayText}");
                }
                else
                {
                    Console.WriteLine($"    Warning: Cannot create '{path}' — no container found");
                }
                break;
            }

            case "set_display_name":
            {
                var prop = ResolveProperty(properties, path);
                if (prop != null) SetDisplayName(prop, patch.GetProperty("value"), asset);
                break;
            }
            
            case "set_description":
            {
                var prop = ResolveProperty(properties, path);
                if (prop != null) SetDescriptionFallback(prop, patch.GetProperty("value").GetString()!);
                break;
            }
            
            case "set_vector2d":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is StructPropertyData vecStruct)
                    SetVector2D(vecStruct, patch.GetProperty("x").GetSingle(),
                        patch.GetProperty("y").GetSingle(), asset, path.Split('.').Last());
                break;
            }
            
            case "set_vector":
            {
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                var x = patch.GetProperty("x").GetSingle();
                var y = patch.GetProperty("y").GetSingle();
                var z = patch.GetProperty("z").GetSingle();
                var leafName = path.Split('.').Last();
                if (prop is StructPropertyData vecStruct)
                {
                    vecStruct.IsZero = false;
                    SetVector(vecStruct, x, y, z, asset, leafName);
                }
                else if (prop == null && container != null)
                {
                    // A property that is absent from a cooked export must be created as a faithful
                    // clone of one the asset already serialises: hand-built StructPropertyData gets
                    // its tag written but no payload, so the value silently disappears.
                    StructPropertyData? donor = null;
                    StructPropertyData? anyVectorDonor = null;
                    foreach (var ex in asset.Exports)
                    {
                        if (ex is not NormalExport ne2) continue;
                        foreach (var p2 in ne2.Data)
                        {
                            if (p2 is StructPropertyData sp2
                                && sp2.StructType?.Value?.Value == "Vector")
                            {
                                if (anyVectorDonor == null) anyVectorDonor = sp2;
                                if (sp2.Name.Value.Value == leafName)
                                {
                                    donor = sp2;
                                    break;
                                }
                            }
                        }
                        if (donor != null) break;
                    }
                    if (donor == null) donor = anyVectorDonor;

                    if (donor != null)
                    {
                        var clone = (StructPropertyData)donor.Clone();
                        clone.Name = FName.FromString(asset, leafName);
                        clone.IsZero = false;
                        SetVector(clone, x, y, z, asset, leafName);
                        container.Add(clone);
                        Console.WriteLine($"    set_vector (cloned from donor): {path} = ({x}, {y}, {z})");
                    }
                    else
                    {
                        Console.WriteLine($"    set_vector FAILED: {path} has no donor Vector property in this asset");
                    }
                }
                break;
            }

            case "set_rotator":
            {
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                var pitch = patch.GetProperty("pitch").GetDouble();
                var yaw = patch.GetProperty("yaw").GetDouble();
                var roll = patch.GetProperty("roll").GetDouble();
                var leafName = path.Split('.').Last();
                if (prop is StructPropertyData rotStruct)
                {
                    rotStruct.IsZero = false;
                    var rp = rotStruct.Value.OfType<RotatorPropertyData>().FirstOrDefault();
                    if (rp != null)
                        rp.Value = new FRotator(pitch, yaw, roll);
                    else
                    {
                        rotStruct.Value.Clear();
                        rotStruct.Value.Add(new RotatorPropertyData(FName.FromString(asset, leafName))
                        {
                            Value = new FRotator(pitch, yaw, roll)
                        });
                    }
                }
                else if (prop == null && container != null)
                {
                    var newStruct = new StructPropertyData(
                        FName.FromString(asset, leafName),
                        FName.FromString(asset, "Rotator"))
                    {
                        PropertyTypeName = new FPropertyTypeName(new List<FPropertyTypeNameNode>
                        {
                            new FPropertyTypeNameNode { Name = FName.FromString(asset, "StructProperty"), InnerCount = 1 },
                            new FPropertyTypeNameNode { Name = FName.FromString(asset, "Rotator"), InnerCount = 1 },
                            new FPropertyTypeNameNode { Name = FName.FromString(asset, "/Script/CoreUObject"), InnerCount = 0 },
                        }),
                        Value = new List<PropertyData>
                        {
                            new RotatorPropertyData(FName.FromString(asset, leafName))
                            {
                                Value = new FRotator(pitch, yaw, roll)
                            }
                        }
                    };
                    container.Add(newStruct);
                }
                break;
            }

            case "set_or_create_guid":
            {
                var parsedGuid = Guid.Parse(patch.GetProperty("value").GetString()!);
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                var leafName = path.Split('.').Last();
                if (prop is StructPropertyData guidStruct)
                {
                    guidStruct.IsZero = false;
                    var gp = guidStruct.Value.OfType<GuidPropertyData>().FirstOrDefault();
                    if (gp != null)
                        gp.Value = parsedGuid;
                    else
                    {
                        guidStruct.Value.Clear();
                        guidStruct.Value.Add(new GuidPropertyData(FName.FromString(asset, leafName))
                        {
                            Value = parsedGuid
                        });
                    }
                    Console.WriteLine($"    Updated guid: {path} = {parsedGuid:N}");
                }
                else if (prop is GuidPropertyData rawGp)
                {
                    rawGp.IsZero = false;
                    rawGp.Value = parsedGuid;
                    Console.WriteLine($"    Updated guid: {path} = {parsedGuid:N}");
                }
                else if (prop == null && container != null)
                {
                    asset.AddNameReference(FString.FromString("StructProperty"));
                    asset.AddNameReference(FString.FromString("Guid"));
                    asset.AddNameReference(FString.FromString("/Script/CoreUObject"));
                    var newStruct = new StructPropertyData(
                        FName.FromString(asset, leafName),
                        FName.FromString(asset, "Guid"))
                    {
                        IsZero = false,
                        PropertyTypeName = new FPropertyTypeName(new List<FPropertyTypeNameNode>
                        {
                            new FPropertyTypeNameNode { Name = FName.FromString(asset, "StructProperty"), InnerCount = 1 },
                            new FPropertyTypeNameNode { Name = FName.FromString(asset, "Guid"), InnerCount = 1 },
                            new FPropertyTypeNameNode { Name = FName.FromString(asset, "/Script/CoreUObject"), InnerCount = 0 },
                        }),
                        Value = new List<PropertyData>
                        {
                            new GuidPropertyData(FName.FromString(asset, leafName))
                            {
                                Value = parsedGuid
                            }
                        }
                    };
                    container.Add(newStruct);
                    Console.WriteLine($"    Created guid: {path} = {parsedGuid:N}");
                }
                else
                {
                    Console.WriteLine($"    Warning: Cannot set guid '{path}' — container missing or unexpected type {prop?.GetType().Name}");
                }
                break;
            }
            
            case "set_soft_ref":
            {
                // Vanilla-conformant soft object path (e.g. tire physics assets:
                // /Game/Cars/Parts/Tire/<Name> + <Name>). No import-table entry
                // is needed; the game resolves the package at use time. Writing
                // a hard ObjectPropertyData here desyncs the UE5.5 unversioned
                // header (schema type is FSoftObjectPath) and corrupts the row.
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                var packageName = patch.GetProperty("package_path").GetString()!;
                var assetName = patch.GetProperty("asset_name").GetString()!;
                var softPath = new FSoftObjectPath(
                    FName.FromString(asset, packageName),
                    FName.FromString(asset, assetName),
                    new FString(""));
                var leafName = path.Split('.').Last();

                SoftObjectPropertyData newSoft;
                if (prop is SoftObjectPropertyData existing)
                {
                    existing.Value = softPath;
                    newSoft = existing;
                }
                else
                {
                    newSoft = new SoftObjectPropertyData(FName.FromString(asset, leafName)) { Value = softPath };
                    newSoft.PropertyTypeName = MakeTypeName(asset, newSoft.PropertyType);
                    if (container != null)
                    {
                        int ridx = -1;
                        for (int i = 0; i < container.Count; i++)
                            if (ReferenceEquals(container[i], prop)) { ridx = i; break; }
                        if (ridx >= 0) container[ridx] = newSoft;
                        else container.Add(newSoft);
                    }
                    else
                    {
                        properties.Add(newSoft);
                    }
                }
                Console.WriteLine($"    set_soft_ref: {path} -> {packageName}|{assetName}");
                break;
            }
            
            case "set_import_ref":
            case "set_or_create_import_ref":
            {
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                var addCdoImport = patch.TryGetProperty("add_cdo_import", out var cdoFlag) && cdoFlag.GetBoolean();
                int importIdx2;
                if (patch.TryGetProperty("use_existing_import", out var ueFlag) && ueFlag.GetBoolean())
                {
                    // Reference an existing import by (class_name, asset_name) —
                    // never append anything (zero import-table delta).
                    string dAsset = patch.GetProperty("asset_name").GetString()!;
                    string dClass = patch.GetProperty("class_name").GetString()!;
                    int found = -1;
                    for (int i = 0; i < asset.Imports.Count; i++)
                    {
                        var ast = asset.Imports[i];
                        if (ast.ClassName.Value?.Value == dClass
                            && ast.ObjectName.Value?.Value == dAsset)
                        { found = i + 1; break; }
                    }
                    if (found < 0)
                        throw new InvalidDataException($"use_existing_import: no import {dClass} '{dAsset}'");
                    importIdx2 = found;
                    Console.WriteLine($"  use_existing_import: import [{found}] = {dClass} '{dAsset}'");
                }
                else
                {
                    var (_, importIdx) = AddImportChain(asset,
                        patch.GetProperty("class_package").GetString()!,
                        patch.GetProperty("class_name").GetString()!,
                        patch.GetProperty("package_path").GetString()!,
                        patch.GetProperty("asset_name").GetString()!,
                        addCdoImport);
                    // dedupe_imports: reuse existing imports for the same object
                    // instead of appending duplicates.
                    importIdx2 = importIdx;
                    if (patch.TryGetProperty("dedupe_imports", out var ddFlag) && ddFlag.GetBoolean())
                {
                    string dPkg = patch.GetProperty("package_path").GetString()!;
                    string dAsset = patch.GetProperty("asset_name").GetString()!;
                    string dClass = patch.GetProperty("class_name").GetString()!;
                    for (int i = 0; i + 1 < asset.Imports.Count; i++)
                    {
                        var pkg = asset.Imports[i];
                        var ast = asset.Imports[i + 1];
                        if (pkg.ClassName.Value?.Value == "Package"
                            && pkg.ObjectName.Value?.Value == dPkg
                            && ast.ClassName.Value?.Value == dClass
                            && ast.ObjectName.Value?.Value == dAsset
                            && ast.OuterIndex != null && ast.OuterIndex.Index == -(i + 1))
                        {
                            importIdx2 = i + 2;
                            Console.WriteLine($"  dedupe_imports: reusing import [{importIdx2}] for {dPkg}/{dAsset}");
                            break;
                        }
                    }
                    }
                }
                var pkgIdx = FPackageIndex.FromImport(importIdx2 - 1);

                if (prop is ObjectPropertyData objProp)
                {
                    objProp.Value = pkgIdx;
                }
                else if (op == "set_import_ref" && prop != null)
                {
                    // 0.7.19+ schema drift: refs like the DataTable ActorClass
                    // may deserialize as a non-Object property type, so the
                    // branch above silently no-oped and every cloned row kept
                    // the template row's ActorClass (Transformer bug). Replace
                    // the property with an ObjectPropertyData pointing at the
                    // new import — UE tag-serialization binds it to the row's
                    // FObjectProperty at load time.
                    var leafName = path.Split('.').Last();
                    var repl = new ObjectPropertyData(FName.FromString(asset, leafName)) { Value = pkgIdx };
                    repl.PropertyTypeName = MakeTypeName(asset, repl.PropertyType);
                    if (container != null)
                    {
                        int ridx = -1;
                        for (int i = 0; i < container.Count; i++)
                            if (ReferenceEquals(container[i], prop)) { ridx = i; break; }
                        if (ridx >= 0) container[ridx] = repl;
                        else container.Add(repl);
                    }
                    else
                    {
                        properties.Add(repl);
                    }
                    Console.WriteLine($"    set_import_ref: replaced {prop.GetType().Name} at '{path}' with ObjectPropertyData -> {patch.GetProperty("asset_name").GetString()}");
                }
                else if (op == "set_import_ref" && prop == null)
                {
                    var leafName = path.Split('.').Last();
                    var appended = new ObjectPropertyData(FName.FromString(asset, leafName)) { Value = pkgIdx };
                    appended.PropertyTypeName = MakeTypeName(asset, appended.PropertyType);
                    properties.Add(appended);
                    Console.WriteLine($"    set_import_ref: WARNING '{path}' not found on row — appended ObjectPropertyData -> {patch.GetProperty("asset_name").GetString()}");
                }
                else if (op == "set_or_create_import_ref" && container != null)
                {
                    var leafName = path.Split('.').Last();
                    var newProp = new ObjectPropertyData(FName.FromString(asset, leafName))
                    {
                        Value = pkgIdx
                    };
                    newProp.PropertyTypeName = MakeTypeName(asset, newProp.PropertyType);
                    container.Add(newProp);
                    Console.WriteLine($"    Created import ref: {path} -> {patch.GetProperty("asset_name").GetString()}");
                }
                else if (op == "set_or_create_import_ref")
                {
                    // Top-level property on CDO — add directly to properties list
                    var leafName = path.Split('.').Last();
                    var newProp = new ObjectPropertyData(FName.FromString(asset, leafName))
                    {
                        Value = pkgIdx
                    };
                    newProp.PropertyTypeName = MakeTypeName(asset, newProp.PropertyType);
                    properties.Add(newProp);
                    Console.WriteLine($"    Created top-level import ref: {path} -> {patch.GetProperty("asset_name").GetString()}");
                }
                break;
            }
            
            case "null_ref":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is ObjectPropertyData objProp)
                    objProp.Value = FPackageIndex.FromRawIndex(0);
                else if (prop is SoftObjectPropertyData softProp)
                {
                    // Soft paths serialize through the asset's soft-path list;
                    // constructing the null path with raw name indices produced
                    // a stale list index on write (read back as the old ref).
                    // Use the same name-resolution as set_soft_ref.
                    softProp.Value = new FSoftObjectPath(
                        FName.FromString(asset, "None"),
                        FName.FromString(asset, "None"),
                        new FString(""));
                }
                break;
            }
            
            case "set_soft_object":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is SoftObjectPropertyData softProp)
                {
                    softProp.IsZero = false;
                    softProp.Value = new FSoftObjectPath(
                        new FTopLevelAssetPath(
                            FName.FromString(asset, patch.GetProperty("package").GetString()!),
                            FName.FromString(asset, patch.GetProperty("asset").GetString()!)),
                        null);
                }
                break;
            }
            
            case "set_map_entry_soft_object":
            {
                // Replace the value of an EXISTING named map entry with a
                // SoftObject path, or INSERT one when the key is absent.
                // Always write a NEW PropertyData instance into the TMap:
                // --add-rows clones rows shallowly, so mutating the value
                // inherited from the template would rewrite the vanilla row
                // too (Buildings_Furnitures / Buildings_Houses step meshes).
                var prop = ResolveProperty(properties, path);
                if (prop is MapPropertyData mapProp)
                {
                    var key = patch.GetProperty("key").GetString()!;
                    var softPath = new FSoftObjectPath(
                        FName.FromString(asset, patch.GetProperty("package").GetString()!),
                        FName.FromString(asset, patch.GetProperty("asset").GetString()!),
                        new FString(""));
                    var leafName = path.Split('.').Last();
                    var templateKey = mapProp.Value.Keys.FirstOrDefault();
                    var templateVal = mapProp.Value.Values.FirstOrDefault();

                    int found = -1;
                    int idx = 0;
                    foreach (var kvp in mapProp.Value)
                    {
                        var keyName = (kvp.Key as NamePropertyData)?.Value?.Value?.Value
                            ?? (kvp.Key as StrPropertyData)?.Value?.Value
                            ?? kvp.Key?.Name?.Value?.Value;
                        if (keyName == key) { found = idx; break; }
                        idx++;
                    }

                    if (found >= 0)
                    {
                        var oldVal = mapProp.Value.Values.ElementAt(found);
                        var newSoft = (SoftObjectPropertyData)oldVal.Clone();
                        newSoft.Value = softPath;
                        mapProp.Value.SetItem(found, newSoft);
                        Console.WriteLine($"    Map entry '{path}[{key}]' -> {patch.GetProperty("package")}/{patch.GetProperty("asset")}");
                    }
                    else
                    {
                        PropertyData newKey;
                        if (templateKey is NamePropertyData nk)
                        {
                            newKey = (NamePropertyData)nk.Clone();
                            ((NamePropertyData)newKey).Value = FName.FromString(asset, key);
                        }
                        else
                        {
                            newKey = new NamePropertyData(FName.FromString(asset, leafName))
                            { Value = FName.FromString(asset, key) };
                            newKey.PropertyTypeName = MakeTypeName(asset, newKey.PropertyType);
                        }

                        PropertyData newVal;
                        if (templateVal is SoftObjectPropertyData sk)
                        {
                            newVal = (SoftObjectPropertyData)sk.Clone();
                            ((SoftObjectPropertyData)newVal).Value = softPath;
                        }
                        else
                        {
                            newVal = new SoftObjectPropertyData(FName.FromString(asset, leafName))
                            { Value = softPath };
                            newVal.PropertyTypeName = MakeTypeName(asset, newVal.PropertyType);
                        }
                        mapProp.Value.Add(newKey, newVal);
                        Console.WriteLine($"    Inserted map entry '{path}[{key}]' -> {patch.GetProperty("package")}/{patch.GetProperty("asset")}");
                    }
                }
                break;
            }
            
            case "clear_array":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is ArrayPropertyData arr)
                    arr.Value = Array.Empty<PropertyData>();
                break;
            }
            
            case "append_import_to_array":
            {
                // Append a new import reference to an array of ObjectPropertyData
                // Used for adding child tables to CompositeDataTable's ParentTables
                var prop = ResolveProperty(properties, path);
                if (prop is ArrayPropertyData arr)
                {
                    var addCdoImport = patch.TryGetProperty("add_cdo_import", out var cdoFlag) && cdoFlag.GetBoolean();
                    var (_, importIdx) = AddImportChain(asset,
                        patch.GetProperty("class_package").GetString()!,
                        patch.GetProperty("class_name").GetString()!,
                        patch.GetProperty("package_path").GetString()!,
                        patch.GetProperty("asset_name").GetString()!,
                        addCdoImport);
                    
                    // Clone the last existing element and swap its Value — constructing
                    // a property from scratch fabricates an FName that corrupts
                    // unversioned (schema-driven) serialization on the client build.
                    var last = arr.Value.Length > 0 ? arr.Value[arr.Value.Length - 1] : null;
                    PropertyData newEntry;
                    if (last != null)
                    {
                        newEntry = (PropertyData)last.Clone();
                        if (newEntry is ObjectPropertyData opd)
                            opd.Value = FPackageIndex.FromImport(importIdx - 1);
                    }
                    else
                    {
                        var opd = new ObjectPropertyData(FName.FromString(asset, arr.Value.Length.ToString()))
                        {
                            Value = FPackageIndex.FromImport(importIdx - 1)
                        };
                        opd.PropertyTypeName = MakeTypeName(asset, opd.PropertyType);
                        newEntry = opd;
                    }

                    var list = new List<PropertyData>(arr.Value);
                    list.Add(newEntry);
                    arr.Value = list.ToArray();
                    Console.WriteLine($"    Appended to {path}: {patch.GetProperty("asset_name").GetString()} (array now has {arr.Value.Length} entries)");
                }
                break;
            }
            
            case "clear_map":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is MapPropertyData mapProp)
                    mapProp.Value = new TMap<PropertyData, PropertyData>();
                break;
            }
            
            case "clear_tags":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is StructPropertyData tagsStruct)
                {
                    foreach (var sp in tagsStruct.Value)
                    {
                        if (sp is GameplayTagContainerPropertyData tc)
                            tc.Value = Array.Empty<FName>();
                    }
                }
                break;
            }
            
            case "add_gameplay_tags":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is StructPropertyData tagsStruct)
                {
                    foreach (var sp in tagsStruct.Value)
                    {
                        if (sp is GameplayTagContainerPropertyData tc)
                        {
                            var existing = tc.Value?.ToList() ?? new List<FName>();
                            foreach (var tag in patch.GetProperty("tags").EnumerateArray())
                            {
                                var tagName = tag.GetString()!;
                                var fname = FName.FromString(asset, tagName);
                                if (!existing.Any(e => e.Value?.Value == tagName))
                                {
                                    existing.Add(fname);
                                    Console.WriteLine($"    Added tag: {tagName}");
                                }
                            }
                            tc.Value = existing.ToArray();
                        }
                    }
                }
                break;
            }
            
            case "clear_tag_query":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is StructPropertyData tagQuery)
                {
                    foreach (var sp in tagQuery.Value)
                    {
                        switch (sp.Name.Value.Value)
                        {
                            case "TokenStreamVersion": SetNumericProperty(sp, 0); break;
                            case "TagDictionary":
                                if (sp is ArrayPropertyData ta) ta.Value = Array.Empty<PropertyData>(); break;
                            case "QueryTokenStream":
                                if (sp is ArrayPropertyData qa) qa.Value = Array.Empty<PropertyData>(); break;
                            case "UserDescription":
                            case "AutoDescription":
                                if (sp is StrPropertyData strP) strP.Value = null; break;
                        }
                    }
                }
                break;
            }
            
            case "set_name":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is NamePropertyData nameProp)
                    nameProp.Value = FName.FromString(asset, patch.GetProperty("value").GetString()!);
                break;
            }
            
            case "set_name_array":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is ArrayPropertyData arr)
                {
                    var leafName = path.Split('.').Last();
                    var list = new List<PropertyData>();
                    foreach (var v in patch.GetProperty("values").EnumerateArray())
                    {
                        var np = new NamePropertyData(FName.FromString(asset, leafName));
                        np.PropertyTypeName = MakeTypeName(asset, np.PropertyType);
                        np.Value = FName.FromString(asset, v.GetString()!);
                        list.Add(np);
                    }
                    arr.Value = list.ToArray();
                }
                break;
            }
            
            case "set_name_int_map":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is MapPropertyData mapProp)
                {
                    var leafName = path.Split('.').Last();
                    mapProp.Value = new TMap<PropertyData, PropertyData>();
                    if (patch.TryGetProperty("value", out var mapValue))
                    {
                        foreach (var entry in mapValue.EnumerateObject())
                        {
                            // Vanilla serializes LevelRequirementToBuy keys as
                            // EnumPropertyData with the license name as the
                            // enum VALUE (e.g. CL_Police). Property name must
                            // stay the map's leaf name; writing the license
                            // into the ctor arg corrupts the header.
                            var keyProp = new EnumPropertyData(new FName(asset, leafName, 0))
                            {
                                Value = FName.FromString(asset, entry.Name),
                                PropertyTypeName = MakeTypeName(asset, new FString("EnumProperty"))
                            };
                            var valProp = new IntPropertyData(new FName(asset, leafName, 0))
                            { Value = entry.Value.GetInt32() };
                            valProp.PropertyTypeName = MakeTypeName(asset, valProp.PropertyType);
                            mapProp.Value.Add(keyProp, valProp);
                        }
                    }
                }
                break;
            }
            
            case "set_fname_int_map":
            {
                // Replace a TMap<FName,int32> wholesale with fresh key/value
                // instances. Used for MTBuildingStep.Materials, whose keys are
                // cargo row FNames (unlike set_name_int_map, whose EnumProperty
                // keys serve LevelRequirementToBuy). Building a new TMap also
                // guarantees no patch writes through to a shallow-cloned
                // template row's map.
                var prop = ResolveProperty(properties, path);
                if (prop is MapPropertyData mapProp)
                {
                    var leafName = path.Split('.').Last();
                    var templateKey = mapProp.Value.Keys.FirstOrDefault(k => k is NamePropertyData);
                    var templateVal = mapProp.Value.Values.FirstOrDefault(v => v is IntPropertyData);
                    var newMap = new TMap<PropertyData, PropertyData>();
                    if (patch.TryGetProperty("value", out var mapValue))
                    {
                        foreach (var entry in mapValue.EnumerateObject())
                        {
                            PropertyData keyProp;
                            if (templateKey is NamePropertyData nk)
                            {
                                keyProp = (NamePropertyData)nk.Clone();
                                ((NamePropertyData)keyProp).Value = FName.FromString(asset, entry.Name);
                            }
                            else
                            {
                                keyProp = new NamePropertyData(FName.FromString(asset, leafName))
                                { Value = FName.FromString(asset, entry.Name) };
                                keyProp.PropertyTypeName = MakeTypeName(asset, keyProp.PropertyType);
                            }

                            PropertyData valProp;
                            if (templateVal is IntPropertyData iv)
                            {
                                valProp = (IntPropertyData)iv.Clone();
                                ((IntPropertyData)valProp).Value = entry.Value.GetInt32();
                            }
                            else
                            {
                                valProp = new IntPropertyData(FName.FromString(asset, leafName))
                                { Value = entry.Value.GetInt32() };
                                valProp.PropertyTypeName = MakeTypeName(asset, valProp.PropertyType);
                            }
                            newMap.Add(keyProp, valProp);
                        }
                    }
                    mapProp.Value = newMap;
                    Console.WriteLine($"    set_fname_int_map: {path} = {newMap.Count} entries");
                }
                break;
            }
            
            case "set_map_entries":
            {
                // Replace the contents of a MapPropertyData with explicit
                // entries. Needed for Name->Enum maps (e.g.
                // FMTVehicleDiffLockingState's Differentials map: diff
                // component name -> EMTDiffLockStateType), which add_map_entry
                // cannot write — it infers value types from existing Name/Str
                // values only. Key/value property types are cloned from the
                // map's first existing entry when present; fresh Name/Enum
                // construction as fallback ('enum_type' names the enum).
                var prop = ResolveProperty(properties, path);
                if (prop is MapPropertyData mapProp)
                {
                    var leafName = path.Split('.').Last();
                    var templateKey = mapProp.Value.Keys.FirstOrDefault();
                    var templateVal = mapProp.Value.Values.FirstOrDefault();
                    var enumTypeName = patch.TryGetProperty("enum_type", out var etProp) ? etProp.GetString() : null;
                    if (enumTypeName == null && templateVal is EnumPropertyData ev0)
                        enumTypeName = ev0.EnumType?.Value?.Value;

                    var newMap = new TMap<PropertyData, PropertyData>();
                    foreach (var entry in patch.GetProperty("entries").EnumerateObject())
                    {
                        var entryVal = entry.Value.GetString()!;
                        PropertyData keyProp;
                        if (templateKey is NamePropertyData nk)
                        {
                            keyProp = (NamePropertyData)nk.Clone();
                            ((NamePropertyData)keyProp).Value = FName.FromString(asset, entry.Name);
                        }
                        else
                        {
                            keyProp = new NamePropertyData(new FName(asset, leafName, 0))
                            {
                                Value = FName.FromString(asset, entry.Name)
                            };
                            ((NamePropertyData)keyProp).PropertyTypeName = MakeTypeName(asset, keyProp.PropertyType);
                        }

                        PropertyData valProp;
                        if (templateVal is EnumPropertyData ev)
                        {
                            valProp = (EnumPropertyData)ev.Clone();
                            ((EnumPropertyData)valProp).Value = FName.FromString(asset, entryVal);
                            if (enumTypeName != null)
                                ((EnumPropertyData)valProp).EnumType = FName.FromString(asset, enumTypeName);
                        }
                        else if (templateVal is NamePropertyData nv)
                        {
                            valProp = (NamePropertyData)nv.Clone();
                            ((NamePropertyData)valProp).Value = FName.FromString(asset, entryVal);
                        }
                        else
                        {
                            if (enumTypeName == null)
                            {
                                Console.WriteLine("    Error: set_map_entries needs 'enum_type' when the map has no existing enum value to infer from");
                                break;
                            }
                            valProp = new EnumPropertyData(new FName(asset, leafName, 0))
                            {
                                EnumType = FName.FromString(asset, enumTypeName),
                                Value = FName.FromString(asset, entryVal)
                            };
                            ((EnumPropertyData)valProp).PropertyTypeName = MakeTypeName(asset, valProp.PropertyType);
                        }

                        newMap.Add(keyProp, valProp);
                    }
                    mapProp.Value = newMap;
                    var summary = string.Join(", ", newMap.Select(kvp => $"{kvp.Key}={kvp.Value}"));
                    Console.WriteLine($"    set_map_entries: {path} -> [{summary}]");
                }
                break;
            }
            
            case "add_map_entry":
            {
                var prop = ResolveProperty(properties, path);
                if (prop is MapPropertyData mapProp)
                {
                    var newKey = patch.GetProperty("key").GetString()!;
                    var newValue = patch.GetProperty("value").GetString()!;
                    
                    var newMap = new TMap<PropertyData, PropertyData>();
                    
                    foreach (var kvp in mapProp.Value)
                    {
                        var clonedKey = (PropertyData)kvp.Key.Clone();
                        var clonedVal = (PropertyData)kvp.Value.Clone();
                        newMap.Add(clonedKey, clonedVal);
                    }
                    
                    var firstEnumKey = mapProp.Value.Keys.OfType<EnumPropertyData>().FirstOrDefault();
                    PropertyData keyPropToAdd;
                    if (firstEnumKey != null)
                    {
                        keyPropToAdd = (EnumPropertyData)firstEnumKey.Clone();
                        ((EnumPropertyData)keyPropToAdd).Value = FName.FromString(asset, newKey);
                    }
                    else
                    {
                        var firstNameKey = mapProp.Value.Keys.OfType<NamePropertyData>().FirstOrDefault();
                        if (firstNameKey != null)
                        {
                            keyPropToAdd = (NamePropertyData)firstNameKey.Clone();
                            ((NamePropertyData)keyPropToAdd).Value = FName.FromString(asset, newKey);
                        }
                        else
                        {
                            Console.WriteLine($"    Warning: add_map_entry couldn't determine key type for '{path}'");
                            break;
                        }
                    }
                    
                    var firstNameVal = mapProp.Value.Values.OfType<NamePropertyData>().FirstOrDefault();
                    var firstStrVal = mapProp.Value.Values.OfType<StrPropertyData>().FirstOrDefault();
                    PropertyData valPropToAdd;
                    if (firstNameVal != null)
                    {
                        valPropToAdd = (NamePropertyData)firstNameVal.Clone();
                        ((NamePropertyData)valPropToAdd).Value = FName.FromString(asset, newValue);
                    }
                    else if (firstStrVal != null)
                    {
                        valPropToAdd = (StrPropertyData)firstStrVal.Clone();
                        ((StrPropertyData)valPropToAdd).Value = FString.FromString(newValue);
                    }
                    else
                    {
                        Console.WriteLine($"    Warning: add_map_entry couldn't determine value type for '{path}'");
                        break;
                    }
                    
                    newMap.Add(keyPropToAdd, valPropToAdd);
                    mapProp.Value = newMap;
                    Console.WriteLine($"    Added map entry: {newKey} = {newValue}");
                }
                break;
            }
            
            case "set_or_add_float":
            {
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                var val = patch.GetProperty("value").GetSingle();
                if (prop != null)
                {
                    SetNumericProperty(prop, val);
                }
                else if (container != null)
                {
                    var templateFloat = container.OfType<FloatPropertyData>().FirstOrDefault();
                    if (templateFloat != null)
                    {
                        var newProp = (FloatPropertyData)templateFloat.Clone();
                        newProp.Name = FName.FromString(asset, path.Split('.').Last());
                        newProp.Value = val;
                        container.Add(newProp);
                        Console.WriteLine($"    Added float: {path} = {val}");
                    }
                }
                break;
            }
            
            case "set_or_create_name":
            {
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                var val = patch.GetProperty("value").GetString()!;
                if (prop is NamePropertyData np)
                {
                    np.Value = FName.FromString(asset, val);
                }
                else if (prop is StrPropertyData sp)
                {
                    sp.Value = FString.FromString(val);
                }
                else if (container != null)
                {
                    var templateName = container.OfType<NamePropertyData>().FirstOrDefault();
                    if (templateName != null)
                    {
                        var newProp = (NamePropertyData)templateName.Clone();
                        newProp.Name = FName.FromString(asset, path.Split('.').Last());
                        newProp.Value = FName.FromString(asset, val);
                        container.Add(newProp);
                        Console.WriteLine($"    Created name: {path} = {val}");
                    }
                    else
                    {
                        var leafName = FName.FromString(asset, path.Split('.').Last());
                        var newProp = new NamePropertyData(leafName);
                        newProp.Value = FName.FromString(asset, val);
                        container.Add(newProp);
                        Console.WriteLine($"    Created name (no template): {path} = {val}");
                    }
                }
                else
                {
                    Console.WriteLine($"    Warning: Cannot set '{path}' — no property and no container found");
                }
                break;
            }
            
            case "set_or_create_int":
            {
                var (container, prop) = ResolvePropertyWithContainer(properties, path);
                var val = patch.GetProperty("value").GetInt32();
                if (prop is IntPropertyData ip)
                {
                    ip.Value = val;
                }
                else if (prop != null)
                {
                    SetNumericProperty(prop, val);
                }
                else if (container != null)
                {
                    var templateInt = container.OfType<IntPropertyData>().FirstOrDefault();
                    if (templateInt != null)
                    {
                        var newProp = (IntPropertyData)templateInt.Clone();
                        newProp.Name = FName.FromString(asset, path.Split('.').Last());
                        newProp.Value = val;
                        container.Add(newProp);
                        Console.WriteLine($"    Created int: {path} = {val}");
                    }
                    else
                    {
                        var leafName = FName.FromString(asset, path.Split('.').Last());
                        var newProp = new IntPropertyData(leafName) { Value = val };
                        container.Add(newProp);
                        Console.WriteLine($"    Created int (no template): {path} = {val}");
                    }
                }
                else
                {
                    Console.WriteLine($"    Warning: Cannot set '{path}' — no property and no container found");
                }
                break;
            }
            
            case "set_collision_profile":
            {
                var profileName = patch.GetProperty("profile_name").GetString()!;
                var channelResponses = patch.GetProperty("channels");
                
                var (container, existingProp) = ResolvePropertyWithContainer(properties, path);
                
                var bodyInstance = existingProp as StructPropertyData;
                if (bodyInstance == null && container != null)
                {
                    var leafName = path.Split('.').Last();
                    bodyInstance = new StructPropertyData(FName.FromString(asset, leafName));
                    bodyInstance.StructType = FName.DefineDummy(asset, "BodyInstance");
                    bodyInstance.Value = new List<PropertyData>();
                    container.Add(bodyInstance);
                    Console.WriteLine($"    Created BodyInstance struct at {path}");
                }
                
                if (bodyInstance != null)
                {
                    var bodyProps = new List<PropertyData>(bodyInstance.Value);
                    
                    var profileNameProp = bodyProps.OfType<NamePropertyData>().FirstOrDefault(p => p.Name.Value.Value == "CollisionProfileName");
                    if (profileNameProp == null)
                    {
                        profileNameProp = new NamePropertyData(FName.FromString(asset, "CollisionProfileName"));
                        bodyProps.Add(profileNameProp);
                    }
                    profileNameProp.Value = FName.FromString(asset, profileName);
                    
                    var responsesStruct = bodyProps.OfType<StructPropertyData>().FirstOrDefault(p => p.Name.Value.Value == "CollisionResponses");
                    if (responsesStruct == null)
                    {
                        responsesStruct = new StructPropertyData(FName.FromString(asset, "CollisionResponses"));
                        responsesStruct.StructType = FName.DefineDummy(asset, "CollisionResponse");
                        responsesStruct.Value = new List<PropertyData>();
                        bodyProps.Add(responsesStruct);
                    }
                    
                    var responsesProps = new List<PropertyData>(responsesStruct.Value);
                    
                    var responseToChannels = responsesProps.OfType<StructPropertyData>().FirstOrDefault(p => p.Name.Value.Value == "ResponseToChannels");
                    if (responseToChannels == null)
                    {
                        responseToChannels = new StructPropertyData(FName.FromString(asset, "ResponseToChannels"));
                        responseToChannels.StructType = FName.DefineDummy(asset, "CollisionResponseContainer");
                        responseToChannels.Value = new List<PropertyData>();
                        responsesProps.Add(responseToChannels);
                    }
                    
                    var channelProps = new List<PropertyData>(responseToChannels.Value);
                    foreach (var ch in channelResponses.EnumerateArray())
                    {
                        var channelName = ch.GetProperty("channel").GetString()!;
                        var responseName = ch.GetProperty("response").GetString()!;
                        
                        var existing = channelProps.OfType<EnumPropertyData>().FirstOrDefault(p => p.Name.Value.Value == channelName);
                        if (existing != null)
                        {
                            existing.Value = FName.FromString(asset, responseName);
                        }
                        else
                        {
                            var channelEnum = new EnumPropertyData(FName.FromString(asset, channelName));
                            channelEnum.Value = FName.FromString(asset, responseName);
                            channelEnum.EnumType = FName.DefineDummy(asset, "ECollisionResponse");
                            channelEnum.InnerType = FName.DefineDummy(asset, "ByteProperty");
                            channelProps.Add(channelEnum);
                        }
                    }
                    responseToChannels.Value = channelProps;
                    
                    responsesStruct.Value = responsesProps;
                    bodyInstance.Value = bodyProps;
                    
                    Console.WriteLine($"    Set collision profile: {profileName} with {channelProps.Count} channel responses");
                }
                else
                {
                    Console.WriteLine($"    Warning: Cannot set collision profile at '{path}' — BodyInstance not found and cannot be created");
                }
                break;
            }
            
            default:
                Console.WriteLine($"    Warning: Unknown op '{op}' for path '{path}'");
                break;
        }
    }
    
    /// <summary>Resolve a dot-separated property path to the leaf PropertyData.</summary>
    static PropertyData? ResolveProperty(IList<PropertyData> properties, string path)
    {
        var (_, prop) = ResolvePropertyWithContainer(properties, path);
        return prop;
    }
    
    /// <summary>Resolve a property path, returning both the containing list and the leaf property.</summary>
    static (IList<PropertyData>? container, PropertyData? prop) ResolvePropertyWithContainer(
        IList<PropertyData> properties, string path)
    {
        var parts = path.Split('.');
        IList<PropertyData> current = properties;
        
        for (int i = 0; i < parts.Length; i++)
        {
            PropertyData? found = null;
            var part = parts[i];
            var bracketIdx = part.IndexOf('[');
            
            if (bracketIdx >= 0 && part.EndsWith(']'))
            {
                var propName = part.Substring(0, bracketIdx);
                var indexStr = part.Substring(bracketIdx + 1, part.Length - bracketIdx - 2);
                if (!int.TryParse(indexStr, out var index))
                    return (null, null);
                
                foreach (var prop in current)
                {
                    if (prop.Name.Value.Value == propName && prop is ArrayPropertyData arr)
                    {
                        if (index < 0) return (null, null);
                        if (index >= arr.Value.Length)
                        {
                            if (arr.Value.Length == 0) return (null, null);
                            var grown = new PropertyData[index + 1];
                            Array.Copy(arr.Value, grown, arr.Value.Length);
                            var templateElem = arr.Value[arr.Value.Length - 1];
                            for (int g = arr.Value.Length; g <= index; g++)
                                grown[g] = DeepCloneProperty(templateElem);
                            arr.Value = grown;
                        }
                        found = arr.Value[index];
                        break;
                    }
                }
            }
            else
            {
                foreach (var prop in current)
                {
                    if (prop.Name.Value.Value == part)
                    { found = prop; break; }
                }
            }
            
            if (found == null)
                return i == parts.Length - 1 ? (current, null) : (null, null);
            
            if (i == parts.Length - 1)
                return (current, found);
            
            if (found is StructPropertyData structProp)
                current = structProp.Value;
            else
                return (null, null);
        }
        return (null, null);
    }
    
    // ========================================================================
    // Shared helpers
    // ========================================================================
    
    static void SetNumericProperty(PropertyData prop, float value)
    {
        switch (prop)
        {
            case FloatPropertyData fp: fp.Value = value; break;
            case IntPropertyData ip: ip.Value = (int)value; break;
            case Int64PropertyData i64p: i64p.Value = (long)value; break;
            case DoublePropertyData dp: dp.Value = value; break;
        }
    }
    
    static void SetVector2D(StructPropertyData vecStruct, float x, float y, UAsset asset, string propertyName)
    {
        foreach (var sp in vecStruct.Value)
        {
            if (sp is StructPropertyData innerStruct && sp.Name.Value.Value == propertyName)
            {
                foreach (var inner in innerStruct.Value)
                {
                    if (inner.Name.Value.Value == "X") SetNumericProperty(inner, x);
                    else if (inner.Name.Value.Value == "Y") SetNumericProperty(inner, y);
                }
                return;
            }
            else if (sp is Vector2DPropertyData vec2d)
            {
                vec2d.Value = new FVector2D(x, y);
                return;
            }
        }
        foreach (var sp in vecStruct.Value)
        {
            if (sp.Name.Value.Value == "X") SetNumericProperty(sp, x);
            else if (sp.Name.Value.Value == "Y") SetNumericProperty(sp, y);
        }
    }
    
    static void SetVector(StructPropertyData vecStruct, float x, float y, float z, UAsset asset, string propertyName)
    {
        foreach (var sp in vecStruct.Value)
        {
            if (sp is StructPropertyData innerStruct && sp.Name.Value.Value == propertyName)
            {
                foreach (var inner in innerStruct.Value)
                {
                    if (inner.Name.Value.Value == "X") SetNumericProperty(inner, x);
                    else if (inner.Name.Value.Value == "Y") SetNumericProperty(inner, y);
                    else if (inner.Name.Value.Value == "Z") SetNumericProperty(inner, z);
                }
                return;
            }
            else if (sp is VectorPropertyData vec)
            {
                vec.Value = new FVector(x, y, z);
                return;
            }
        }
        bool found = false;
        foreach (var sp in vecStruct.Value)
        {
            if (sp.Name.Value.Value == "X") { SetNumericProperty(sp, x); found = true; }
            else if (sp.Name.Value.Value == "Y") { SetNumericProperty(sp, y); found = true; }
            else if (sp.Name.Value.Value == "Z") { SetNumericProperty(sp, z); found = true; }
        }
        if (!found)
        {
            vecStruct.Value.Add(new VectorPropertyData(FName.FromString(asset, propertyName))
            {
                Value = new FVector(x, y, z)
            });
        }
    }
    
    static DataTableExport? FindDataTable(UAsset asset)
    {
        foreach (var export in asset.Exports)
        {
            if (export is DataTableExport dt) return dt;
        }
        
        // Try to convert RawExport DataTables (some cooked DataTables fail initial parse)
        foreach (var export in asset.Exports)
        {
            if (export is RawExport rawExp && export.GetExportClassType()?.Value?.Value?.EndsWith("DataTable") == true)
            {
                try
                {
                    var converted = rawExp.ConvertToChildExport<DataTableExport>();
                    var reader = new AssetBinaryReader(new MemoryStream(rawExp.Data ?? []))
                    {
                        Asset = asset
                    };
                    converted.Read(reader, rawExp.Data?.Length ?? 0);
                    var idx = asset.Exports.IndexOf(rawExp);
                    asset.Exports[idx] = converted;
                    Console.WriteLine($"  Converted RawExport DataTable ({converted.Table.Data.Count} rows)");
                    return converted;
                }
                catch (Exception ex)
                {
                    Console.WriteLine($"  Warning: RawExport DataTable conversion failed: {ex.Message}");
                    Console.WriteLine(ex.StackTrace ?? "(no stack)");
                }
            }
        }
        
        Console.WriteLine("Error: No DataTable found in template");
        return null;
    }

    static void PatchMappingsForVersion()
    {
        if (Mappings == null) return;

        string[][] schemaPatches = [
            ["MTVehicleColor", "9"],
            ["MTVehicleColorSlot", "5"],
        ];



        foreach (var patch in schemaPatches)
        {
            var schemaName = patch[0];
            var minPropCount = ushort.Parse(patch[1]);

            if (!Mappings.Schemas.TryGetValue(schemaName, out var schema)) continue;
            if (schema.PropCount >= minPropCount) continue;

            var newProps = new ConcurrentDictionary<int, UsmapProperty>(schema.Properties);
            for (int i = schema.PropCount; i < minPropCount; i++)
            {
                // Use BoolProperty for MTVehicleColorSlot index 5 (likely bUseColorAlpha-like flag)
                var propType = (schemaName == "MTVehicleColorSlot" && i == 5) 
                    ? EPropertyType.BoolProperty 
                    : EPropertyType.ByteProperty;
                newProps[i] = new UsmapProperty(
                    $"Unknown_{i}",
                    (ushort)i,
                    0,
                    1,
                    new UsmapPropertyData(propType)
                );
            }

            var newSchema = new UsmapSchema(
                schema.Name,
                schema.SuperType,
                minPropCount,
                newProps,
                Mappings.AreFNamesCaseInsensitive,
                schema.SuperTypeModulePath
            );

            foreach (var key in Mappings.Schemas.Keys.Where(k => k == schemaName || k.EndsWith("." + schemaName)).ToList())
            {
                Mappings.Schemas[key] = newSchema;
            }

            Console.WriteLine($"  Patched schema {schemaName}: PropCount {schema.PropCount} -> {minPropCount}");
        }
    }
    
    static void SetLocalizationGuid(PropertyData prop, string? displayText = null)
    {
        if (prop is TextPropertyData nameTxt)
        {
            // Custom text has no entry in the game's localisation tables, so a Base
            // (localised-string) history resolves to EMPTY in game - the menu shows a blank
            // label even though the source string sits in the .uexp. Invariant text
            // (HistoryType None + CultureInvariantString) renders verbatim.
            if (displayText != null)
            {
                nameTxt.Flags = ETextFlag.CultureInvariant;
                nameTxt.HistoryType = TextHistoryType.None;
                nameTxt.Namespace = FString.FromString("");
                nameTxt.Value = FString.FromString("");
                nameTxt.CultureInvariantString = FString.FromString(displayText);
                return;
            }
            var guid = Guid.NewGuid().ToString("N").ToUpper();
            nameTxt.Value = FString.FromString(guid.Substring(0, 32));
            nameTxt.HistoryType = TextHistoryType.Base;
        }
    }
    
    static void SetDisplayName(PropertyData prop, JsonElement displayName, UAsset asset)
    {
        if (prop is StructPropertyData name2Struct)
        {
            foreach (var sp in name2Struct.Value)
            {
                if (sp.Name.Value.Value == "Texts" && sp is ArrayPropertyData textsArr)
                {
                    var textList = new List<PropertyData>();
                    foreach (var txt in displayName.EnumerateArray())
                    {
                        var textVal = txt.GetString();
                        var textProp = new TextPropertyData(FName.FromString(asset, "Texts"));
                        textProp.Namespace = FString.FromString("");
                        textProp.Value = FString.FromString(Guid.NewGuid().ToString("N").ToUpper().Substring(0, 32));
                        textProp.CultureInvariantString = FString.FromString(textVal);
                        textProp.HistoryType = TextHistoryType.Base;
                        textList.Add(textProp);
                    }
                    textsArr.Value = textList.ToArray();
                }
            }
        }
    }
    
    static void SetDescriptionFallback(PropertyData prop, string text)
    {
        if (prop is TextPropertyData descTxt)
        {
            descTxt.Namespace = FString.FromString("");
            descTxt.Value = FString.FromString(Guid.NewGuid().ToString("N").ToUpper().Substring(0, 32));
            descTxt.CultureInvariantString = FString.FromString(text);
            descTxt.HistoryType = TextHistoryType.Base;
        }
    }
    

    // --set-array-class-ref: repoint an ObjectProperty inside TArray<FStruct> elements at a
    // class in another package (spawn setting VehicleClass -> /Game/Cars/Models/X.X_C).
    static void SetArrayClassRef(string inPath, string outPath, string exportName,
        string arrayProp, string keyField, string field, string mapJsonPath)
    {
        var asset = new UAsset(inPath, EngineVersion.VER_UE5_5, Mappings);
        NormalExport? target = null;
        foreach (var e in asset.Exports)
        {
            if (e is not NormalExport ne) continue;
            var nm = ne.ObjectName?.Value?.Value ?? "";
            var num = ne.ObjectName?.Number ?? 0;
            var full = num > 0 ? $"{nm}_{num - 1}" : nm;
            if (string.Equals(nm, exportName, StringComparison.OrdinalIgnoreCase) ||
                string.Equals(full, exportName, StringComparison.OrdinalIgnoreCase)) { target = ne; break; }
        }
        if (target == null) { Console.WriteLine($"SETARRAYCLASS_FAIL no export named {exportName}"); return; }

        ArrayPropertyData? arr = null;
        foreach (var p in target.Data)
            if (p is ArrayPropertyData ap && string.Equals(ap.Name?.Value?.Value, arrayProp, StringComparison.OrdinalIgnoreCase))
                arr = ap;
        if (arr == null) { Console.WriteLine($"SETARRAYCLASS_FAIL no array {arrayProp} on {exportName}"); return; }

        var map = new Dictionary<string, string[]>();
        using (var doc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(mapJsonPath)))
            foreach (var kv in doc.RootElement.EnumerateObject())
                map[kv.Name] = kv.Value.EnumerateArray().Select(x => x.GetString() ?? "").ToArray();

        int hits = 0;
        foreach (var el in arr.Value)
        {
            if (el is not StructPropertyData sp) continue;
            string? key = null;
            foreach (var pp in sp.Value)
            {
                if (!string.Equals(pp.Name?.Value?.Value, keyField, StringComparison.OrdinalIgnoreCase)) continue;
                if (pp is NamePropertyData npd) key = npd.Value?.Value?.Value;
                else if (pp is StrPropertyData spd) key = spd.Value?.Value;
            }
            if (key == null || !map.TryGetValue(key, out var refs) || refs.Length < 2) continue;

            var (_, classIdx) = AddImportChain(asset, "/Script/Engine", "BlueprintGeneratedClass", refs[0], refs[1]);
            bool set = false;
            foreach (var pp in sp.Value)
            {
                if (pp is ObjectPropertyData op && string.Equals(op.Name?.Value?.Value, field, StringComparison.OrdinalIgnoreCase))
                {
                    op.Value = FPackageIndex.FromImport(classIdx - 1);
                    set = true;
                }
            }
            if (set) { hits++; Console.WriteLine($"  {key} -> {refs[0]}.{refs[1]} (import {classIdx})"); }
            else Console.WriteLine($"  {key}: field {field} absent, skipped");
        }

        asset.ResolveAncestries();
        asset.Write(outPath);
        Console.WriteLine($"SETARRAYCLASS_OK {hits} elements -> {outPath}");
    }

    // --set-array-bool: flip a BoolProperty inside TArray<FStruct> elements selected by a key
    // field (SpawnSettings[SettingKey=Police].bUseNPCPoliceDensity). Value only: setting IsZero
    // as well makes UAssetAPI write the stale byte back.
    static void SetArrayBool(string inPath, string outPath, string exportName,
        string arrayProp, string keyField, string field, bool value, string only)
    {
        var asset = new UAsset(inPath, EngineVersion.VER_UE5_5, Mappings);
        NormalExport? target = null;
        foreach (var e in asset.Exports)
        {
            if (e is not NormalExport ne) continue;
            var nm = ne.ObjectName?.Value?.Value ?? "";
            var num = ne.ObjectName?.Number ?? 0;
            var full = num > 0 ? $"{nm}_{num - 1}" : nm;
            if (string.Equals(nm, exportName, StringComparison.OrdinalIgnoreCase) ||
                string.Equals(full, exportName, StringComparison.OrdinalIgnoreCase)) { target = ne; break; }
        }
        if (target == null) { Console.WriteLine($"SETARRAYBOOL_FAIL no export named {exportName}"); return; }

        ArrayPropertyData? arr = null;
        foreach (var p in target.Data)
            if (p is ArrayPropertyData ap && string.Equals(ap.Name?.Value?.Value, arrayProp, StringComparison.OrdinalIgnoreCase))
                arr = ap;
        if (arr == null) { Console.WriteLine($"SETARRAYBOOL_FAIL no array {arrayProp}"); return; }

        var wanted = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (!string.IsNullOrWhiteSpace(only))
            foreach (var kv in only.Split(','))
            {
                var bits = kv.Split('=');
                if (bits.Length == 2 && string.Equals(bits[0].Trim(), keyField, StringComparison.OrdinalIgnoreCase))
                    wanted.Add(bits[1].Trim());
            }

        int hits = 0;
        foreach (var el in arr.Value)
        {
            if (el is not StructPropertyData sp) continue;
            string? key = null;
            foreach (var pp in sp.Value)
            {
                if (!string.Equals(pp.Name?.Value?.Value, keyField, StringComparison.OrdinalIgnoreCase)) continue;
                if (pp is NamePropertyData npd) key = npd.Value?.Value?.Value;
                else if (pp is StrPropertyData spd) key = spd.Value?.Value;
            }
            if (key == null) continue;
            if (wanted.Count > 0 && !wanted.Contains(key)) continue;
            foreach (var pp in sp.Value)
            {
                if (pp is BoolPropertyData bp && string.Equals(bp.Name?.Value?.Value, field, StringComparison.OrdinalIgnoreCase))
                {
                    Console.WriteLine($"  {key}.{field}: {bp.Value} -> {value}");
                    bp.Value = value;
                    hits++;
                }
            }
        }

        asset.ResolveAncestries();
        asset.Write(outPath);
        Console.WriteLine($"SETARRAYBOOL_OK {hits} elements -> {outPath}");
    }

    static (int pkgIdx, int assetIdx) AddImportChain(
        UAsset asset, string classPackage, string className,
        string packagePath, string assetName, bool addCdoImport = false)
    {
        var pkgImport = new Import(
            "/Script/CoreUObject", "Package",
            FPackageIndex.FromRawIndex(0), packagePath, false, asset);
        asset.Imports.Add(pkgImport);
        int pkgIdx = asset.Imports.Count;
        
        var assetImport = new Import(
            classPackage, className,
            FPackageIndex.FromImport(pkgIdx - 1), assetName, false, asset);
        asset.Imports.Add(assetImport);
        int assetIdx = asset.Imports.Count;
        
        Console.WriteLine($"  Added imports: Package [{pkgIdx}] = {packagePath}");
        Console.WriteLine($"  Added imports: Asset [{assetIdx}] = {assetName}");
        
        if (addCdoImport)
        {
            // Add Default__*_C CDO import — this forces the engine to load
            // the blueprint package for new (non-overriding) assets
            var cdoName = $"Default__{assetName}";
            var cdoImport = new Import(
                packagePath, assetName,
                FPackageIndex.FromImport(pkgIdx - 1), cdoName, false, asset);
            asset.Imports.Add(cdoImport);
            int cdoIdx = asset.Imports.Count;
            Console.WriteLine($"  Added imports: CDO [{cdoIdx}] = {cdoName}");
        }
        
        return (pkgIdx, assetIdx);
    }
    
    static void SetEnumArray(ArrayPropertyData arr, JsonElement values,
        UAsset asset, string defaultEnumTypeName)
    {
        if (arr.Value.Length == 0) return;
        var templateEnum = (EnumPropertyData)arr.Value[0];
        var enumTypeName = templateEnum.EnumType?.Value?.Value ?? defaultEnumTypeName;
        var list = new List<PropertyData>();
        foreach (var val in values.EnumerateArray())
        {
            var clone = (EnumPropertyData)templateEnum.Clone();
            clone.Value = FName.FromString(asset, $"{enumTypeName}::{val.GetString()!}");
            list.Add(clone);
        }
        arr.Value = list.ToArray();
    }
    
    // ========================================================================
    // Read-only modes (unchanged)
    // ========================================================================
    
    static void ProcessBatch()
    {
        // OUT_DIR env override (flavor trees, e.g. out/server), default "out".
        var outDir = Path.Combine(RootDir!,
            Environment.GetEnvironmentVariable("OUT_DIR") ?? "out");
        var manifestPath = Path.Combine(outDir, "manifest.json");
        if (!File.Exists(manifestPath))
        {
            Console.WriteLine($"Error: No manifest.json in {outDir}");
            return;
        }
        Console.WriteLine($"\nBatch processing assets in {outDir}");
        var manifestJson = File.ReadAllText(manifestPath);
        using var doc = JsonDocument.Parse(manifestJson);
        var extracted = doc.RootElement.GetProperty("extracted");
        int success = 0, failed = 0;
        foreach (var a in extracted.EnumerateArray())
        {
            var name = a.GetProperty("name").GetString()!;
            var uassetFile = a.GetProperty("uasset").GetString()!;
            var uassetPath = Path.Combine(outDir, uassetFile);
            Console.WriteLine($"\n  Processing: {name}");
            try { ProcessSingleFile(uassetPath, outDir); success++; }
            catch (Exception ex) { Console.WriteLine($"    FAILED: {ex.Message}"); failed++; }
        }
        Console.WriteLine($"\n=== Batch complete: {success} succeeded, {failed} failed ===");
    }
    
    static void ProcessBatchMaps()
    {
        var mapsDir = Path.Combine(RootDir!, "out", "maps");
        var manifestPath = Path.Combine(mapsDir, "manifest.json");
        if (!File.Exists(manifestPath))
        {
            Console.WriteLine($"Error: No manifest.json in {mapsDir}");
            return;
        }
        Console.WriteLine($"\nBatch processing .umap files in {mapsDir}");
        var manifestJson = File.ReadAllText(manifestPath);
        using var doc = JsonDocument.Parse(manifestJson);
        var extracted = doc.RootElement.GetProperty("extracted");
        int success = 0, failed = 0;
        foreach (var a in extracted.EnumerateArray())
        {
            var name = a.GetProperty("name").GetString()!;
            var uassetFile = a.GetProperty("uasset").GetString()!;
            var filePath = Path.Combine(mapsDir, uassetFile);
            Console.WriteLine($"\n  Processing map: {name}");
            try { ProcessSingleFile(filePath, mapsDir); success++; }
            catch (Exception ex) { Console.WriteLine($"    FAILED: {ex.Message}"); failed++; }
        }
        Console.WriteLine($"\n=== Batch maps complete: {success} succeeded, {failed} failed ===");
    }
    
    static void ProcessSingleFile(string uassetPath, string outputDir)
    {
        if (!File.Exists(uassetPath))
            throw new FileNotFoundException($"File not found: {uassetPath}");
        
        var baseName = Path.GetFileNameWithoutExtension(uassetPath);
        var outputPath = Path.Combine(outputDir, $"{baseName}_parsed.json");
        
        Console.WriteLine($"    Loading: {Path.GetFileName(uassetPath)}");
        var asset = new UAsset(uassetPath, EngineVersion.VER_UE5_5, Mappings);
        Console.WriteLine($"    Exports: {asset.Exports.Count}, Imports: {asset.Imports.Count}");
        
        var exports = new List<object>();
        object? dataTable = null;
        
        foreach (var export in asset.Exports)
        {
            if (export is DataTableExport dtExport)
            {
                var rows = new List<Dictionary<string, object?>>();
                foreach (var row in dtExport.Table.Data)
                {
                    var rowData = new Dictionary<string, object?>();
                    rowData["RowName"] = row.Name.Value.Value;
                    foreach (var prop in row.Value)
                        rowData[prop.Name.Value.Value] = ExtractPropertyValue(prop, asset);
                    rows.Add(rowData);
                }
                dataTable = new { Type = "DataTable", RowCount = rows.Count, Rows = rows };
                Console.WriteLine($"    DataTable: {rows.Count} rows");
            }
            else if (export is NormalExport normalExport)
            {
                var properties = new Dictionary<string, object?>();
                foreach (var prop in normalExport.Data)
                    properties[prop.Name.Value.Value] = ExtractPropertyValue(prop, asset);
                exports.Add(new {
                    ExportName = export.ObjectName?.Value?.Value,
                    Class = export.GetExportClassType()?.Value?.Value,
                    Properties = properties
                });
                Console.WriteLine($"    NormalExport: {properties.Count} properties");
            }
        }
        
        object result = dataTable ?? (object)new { Type = "Blueprint", ExportCount = exports.Count, Exports = exports };
        var output = new { SourceAsset = Path.GetFileName(uassetPath), ParsedAt = DateTime.UtcNow.ToString("o"), Data = result };
        var options = new JsonSerializerOptions { WriteIndented = true };
        File.WriteAllText(outputPath, JsonSerializer.Serialize(output, options));
        Console.WriteLine($"    Saved: {Path.GetFileName(outputPath)}");
    }
    
    static object? ExtractPropertyValue(PropertyData prop, UAsset asset)
    {
        return prop switch
        {
            BoolPropertyData boolProp => boolProp.Value,
            IntPropertyData intProp => intProp.Value,
            Int64PropertyData int64Prop => int64Prop.Value,
            UInt32PropertyData uint32Prop => uint32Prop.Value,
            UInt64PropertyData uint64Prop => uint64Prop.Value,
            FloatPropertyData floatProp => floatProp.Value,
            DoublePropertyData doubleProp => doubleProp.Value,
            StrPropertyData strProp => strProp.Value?.Value,
            NamePropertyData nameProp => nameProp.Value?.Value?.Value,
            EnumPropertyData enumProp => enumProp.Value?.Value?.Value,
            ObjectPropertyData objProp => ResolveObjectReference(objProp, asset),
            SoftObjectPropertyData softProp => ExtractSoftObjectValue(softProp),
            ArrayPropertyData arrProp => ExtractArrayValue(arrProp, asset),
            StructPropertyData structProp => ExtractStructValue(structProp, asset),
            MapPropertyData mapProp => ExtractMapValue(mapProp, asset),
            TextPropertyData textProp => textProp.Value?.Value,
            BytePropertyData byteProp => byteProp.Value,
            Vector2DPropertyData vec2Prop => new { X = vec2Prop.Value.X, Y = vec2Prop.Value.Y },
            VectorPropertyData vecProp => new { X = vecProp.Value.X, Y = vecProp.Value.Y, Z = vecProp.Value.Z },
            GameplayTagContainerPropertyData tagProp => ExtractGameplayTags(tagProp),
            GuidPropertyData guidProp => guidProp.Value.ToString("N"),
            RichCurveKeyPropertyData curveKeyProp => new
            {
                interp_mode = curveKeyProp.Value.InterpMode.ToString(),
                tangent_mode = curveKeyProp.Value.TangentMode.ToString(),
                tangent_weight_mode = curveKeyProp.Value.TangentWeightMode.ToString(),
                time = curveKeyProp.Value.Time,
                value = curveKeyProp.Value.Value,
                arrive_tangent = curveKeyProp.Value.ArriveTangent,
                arrive_tangent_weight = curveKeyProp.Value.ArriveTangentWeight,
                leave_tangent = curveKeyProp.Value.LeaveTangent,
                leave_tangent_weight = curveKeyProp.Value.LeaveTangentWeight,
            },
            _ => $"<{prop.GetType().Name}>"
        };
    }
    
    static object? ExtractSoftObjectValue(SoftObjectPropertyData softProp)
    {
        var pkg = softProp.Value.AssetPath.PackageName?.Value?.Value;
        var assetName = softProp.Value.AssetPath.AssetName?.Value?.Value;
        var subPath = softProp.Value.SubPathString?.Value;
        return new { package = pkg ?? "", asset = assetName ?? "", subpath = subPath ?? "" };
    }
    
    static object? ResolveObjectReference(ObjectPropertyData objProp, UAsset asset)
    {
        if (objProp.Value == null || objProp.Value.Index == 0) return null;
        var index = objProp.Value.Index;
        if (index < 0)
        {
            var importIdx = -index - 1;
            if (importIdx < asset.Imports.Count)
            {
                var import = asset.Imports[importIdx];
                var objectName = import.ObjectName?.Value?.Value;
                if (!string.IsNullOrEmpty(objectName))
                {
                    return new { Type = "Import", Path = BuildImportPath(asset, importIdx),
                        ObjectName = objectName, ClassName = import.ClassName?.Value?.Value };
                }
            }
        }
        else
        {
            var exportIdx = index - 1;
            if (exportIdx < asset.Exports.Count)
            {
                var export = asset.Exports[exportIdx];
                return new { Type = "Export", Index = exportIdx,
                    ObjectName = export.ObjectName?.Value?.Value,
                    ClassName = export.GetExportClassType()?.Value?.Value };
            }
        }
        return $"UnresolvedRef:{index}";
    }
    
    static string BuildImportPath(UAsset asset, int importIdx)
    {
        var parts = new List<string>();
        var current = importIdx;
        while (current >= 0 && current < asset.Imports.Count)
        {
            var import = asset.Imports[current];
            var name = import.ObjectName?.Value?.Value;
            if (!string.IsNullOrEmpty(name)) parts.Insert(0, name);
            var outerIdx = import.OuterIndex.Index;
            if (outerIdx < 0) current = -outerIdx - 1;
            else break;
        }
        return string.Join("/", parts);
    }
    
    static object? ExtractArrayValue(ArrayPropertyData arrProp, UAsset asset)
    {
        var items = new List<object?>();
        foreach (var item in arrProp.Value) items.Add(ExtractPropertyValue(item, asset));
        return items;
    }
    
    static object? ExtractMapValue(MapPropertyData mapProp, UAsset asset)
    {
        var entries = new List<object>();
        foreach (var kvp in mapProp.Value)
            entries.Add(new { Key = ExtractPropertyValue(kvp.Key, asset), Value = ExtractPropertyValue(kvp.Value, asset) });
        return new { _Type = "Map", KeyType = mapProp.KeyType?.Value?.Value, ValueType = mapProp.ValueType?.Value?.Value, Entries = entries };
    }
    
    static object? ExtractStructValue(StructPropertyData structProp, UAsset asset)
    {
        var result = new Dictionary<string, object?>();
        result["_StructType"] = structProp.StructType?.Value?.Value;
        foreach (var prop in structProp.Value)
            result[prop.Name.Value.Value] = ExtractPropertyValue(prop, asset);
        return result;
    }
    
    static object? ExtractGameplayTags(GameplayTagContainerPropertyData tagProp)
    {
        var tags = new List<string>();
        foreach (var tag in tagProp.Value)
            if (tag?.Value?.Value != null) tags.Add(tag.Value.Value);
        return tags;
    }

    /// <summary>
    /// Repoint an existing cooked StaticMeshComponent export at a new StaticMesh package.
    ///
    /// This is the supported way to give a cloned vanilla Blueprint our geometry:
    /// patch a component the cooked asset ALREADY owns. Never mint a new component
    /// export for it — see the warning on <see cref="AddChildActorComponent"/>.
    ///
    /// Why the imports are added by hand:
    ///   * the mesh lives in a package the template never referenced, so `Package` +
    ///     `StaticMesh` imports must be appended and indexed from the end of
    ///     `asset.Imports` (`-(count)`), which is how UE numbers negative indices;
    ///   * `IsZero` must be cleared on a UE 5.5 `HasUnversioned=True` asset, otherwise
    ///     the unversioned serializer skips the payload and the property reads back as
    ///     its previous (vanilla) value;
    ///   * `CreateBeforeSerializationDependencies` must name the mesh import, or the
    ///     async loading thread can deserialize the component before the mesh package
    ///     exists (EXCEPTION_ACCESS_VIOLATION at SecondsSinceStart=0).
    ///
    /// Note this writes through the export's own `StaticMesh` property, so a
    /// DataTable `Steps[].StaticMeshes` override for that component is NOT needed and
    /// in fact does nothing — a component holding a hardcoded mesh import wins.
    /// </summary>
    static void SetStaticMesh(string targetPath, string exportName, string pkgPath, string assetName)
    {
        if (!Path.IsPathRooted(targetPath)) targetPath = Path.Combine(RootDir, targetPath);
        var asset = new UAsset(targetPath, EngineVersion.VER_UE5_5, Mappings);
        ApplyStaticMesh(asset, exportName, pkgPath, assetName);
        asset.Write(targetPath);
    }

    // Shared mutation core: identical logic for the single-shot CLI operation and
    // every entry of --set-static-meshes. Loading/writing the UAsset is the caller's job.
    static void ApplyStaticMesh(UAsset asset, string exportName, string pkgPath, string assetName)
    {
        NormalExport? smc = null;
        foreach (var exp in asset.Exports)
        {
            if (exp is NormalExport ne && ne.ObjectName.Value.Value == exportName)
            {
                smc = ne;
                break;
            }
        }
        if (smc == null) throw new InvalidOperationException($"{exportName} not found");

        ObjectPropertyData? om = null;
        foreach (var p in smc.Data)
        {
            if (p.Name.Value.Value == "StaticMesh" && p is ObjectPropertyData opd)
            {
                om = opd;
                break;
            }
        }
        if (om == null) throw new InvalidOperationException($"StaticMesh property not found on {exportName}");

        // "None" clears the slot: no imports are added, the object reference is zeroed
        // with IsZero set (required on a HasUnversioned=True UE5.5 asset, otherwise the
        // unversioned serializer skips it and the old mesh reads back), and the old mesh
        // import is removed from CreateBeforeSerializationDependencies.
        bool clearing = string.Equals(pkgPath, "None", StringComparison.OrdinalIgnoreCase)
                     || string.Equals(assetName, "None", StringComparison.OrdinalIgnoreCase);
        if (clearing)
        {
            if (!om.Value.IsNull())
                smc.CreateBeforeSerializationDependencies.Remove(om.Value);
            om.IsZero = true;
            om.Value = new FPackageIndex(0);
            Console.WriteLine($"Cleared {exportName}.StaticMesh = None");
            return;
        }

        // Replacing an existing mesh: drop the stale dependency on the old import so the
        // component does not keep a dangling CreateBeforeSerializationDependencies entry
        // for a mesh it no longer references (e.g. a /Engine/BasicShapes/Cube placeholder).
        if (!om.Value.IsNull())
            smc.CreateBeforeSerializationDependencies.Remove(om.Value);

        var pkgImp = new Import("/Script/CoreUObject", "Package", new FPackageIndex(0), pkgPath, false, asset);
        asset.Imports.Add(pkgImp);
        int pkgImpIdx = -asset.Imports.Count;

        var meshImp = new Import("/Script/Engine", "StaticMesh", new FPackageIndex(pkgImpIdx), assetName, false, asset);
        asset.Imports.Add(meshImp);
        int meshImpIdx = -asset.Imports.Count;

        om.IsZero = false;
        om.Value = new FPackageIndex(meshImpIdx);
        smc.CreateBeforeSerializationDependencies.Add(new FPackageIndex(meshImpIdx));
        Console.WriteLine($"Set {exportName}.StaticMesh = {pkgPath}.{assetName} (Import {meshImpIdx})");
    }

    // --set-static-meshes <targetPath> <opsJsonPath>
    // opsJsonPath holds a JSON array of {export_name, package, asset} entries.
    // Missing/null package or asset means "None" (clear the slot), matching the
    // single-mesh operation. The asset is parsed once and written once.
    static void SetStaticMeshes(string targetPath, string opsJsonPath)
    {
        if (!Path.IsPathRooted(targetPath)) targetPath = Path.Combine(RootDir, targetPath);
        if (!File.Exists(opsJsonPath)) throw new FileNotFoundException($"Ops JSON not found: {opsJsonPath}");
        using var doc = JsonDocument.Parse(File.ReadAllText(opsJsonPath));
        if (doc.RootElement.ValueKind != JsonValueKind.Array)
            throw new JsonException("--set-static-meshes expects a JSON array of operations");
        var asset = new UAsset(targetPath, EngineVersion.VER_UE5_5, Mappings);
        int applied = 0;
        foreach (var op in doc.RootElement.EnumerateArray())
        {
            var exportName = op.TryGetProperty("export_name", out var en) && en.ValueKind == JsonValueKind.String
                ? en.GetString()! : throw new ArgumentException("Missing export_name in ops entry");
            var pkgPath = op.TryGetProperty("package", out var pk) && pk.ValueKind == JsonValueKind.String
                ? pk.GetString()! : "None";
            var assetName = op.TryGetProperty("asset", out var an) && an.ValueKind == JsonValueKind.String
                ? an.GetString()! : "None";
            ApplyStaticMesh(asset, exportName, pkgPath, assetName);
            applied++;
        }
        asset.Write(targetPath);
        Console.WriteLine($"Applied {applied} static-mesh operation(s) to {Path.GetFileName(targetPath)}");
    }

    /// <summary>
    /// Repoint an existing cooked ChildActorComponent export (`ChildActor_GEN_VARIABLE`)
    /// at a new BlueprintGeneratedClass, so the spawn happens through the engine's own
    /// SCS path instead of us fabricating one. This is the supported replacement for
    /// <see cref="AddChildActorComponent"/>.
    ///
    /// Requirements on the template asset (verified donor:
    /// MotorTown/Content/Objects/Housing/Building/ParkingSpace_Small):
    ///   * it must be a UE-cooked Blueprint that already owns a
    ///     `MTServerSpawnedChildActorComponent` export — `Steps[i].ChildActorClass` is
    ///     spawned by the native `AMTBuilding` onto that component type, so a clone of
    ///     `_Common_Prop` (StaticMesh only) loads the sink class and never spawns it;
    ///   * it should be an `MTBuilding` already, so `AreaBoudingBox` / `DeliveryLocator`
    ///     / `InteractionLocator` / `MTInteractable` are present to patch.
    ///
    /// Three details that are load-bearing:
    ///   * `ChildActorClass` needs `IsZero = false` (unversioned asset, previously
    ///     `None`) or the new class reference is silently not written;
    ///   * `ChildActorTemplate` is set to `None` on purpose — the template points at a
    ///     cooked archetype of the OLD child class; leaving it would spawn that class's
    ///     CDO instead of our class. The unused `*_CAT` subobject export is left in
    ///     place so the asset still deserializes cleanly;
    ///   * the class import must be listed in `CreateBeforeSerializationDependencies`,
    ///     otherwise FAsyncLoadingThread deserializes the component ahead of the class
    ///     package and the client crashes at boot (`SecondsSinceStart=0`).
    /// </summary>
    static void SetChildActorClass(string targetPath, string pkgPath, string clsName, string compName = "ChildActor_GEN_VARIABLE")
    {
        if (!Path.IsPathRooted(targetPath)) targetPath = Path.Combine(RootDir, targetPath);
        var asset = new UAsset(targetPath, EngineVersion.VER_UE5_5, Mappings);

        bool clear = string.Equals(pkgPath, "None", StringComparison.OrdinalIgnoreCase)
                  || string.Equals(clsName, "None", StringComparison.OrdinalIgnoreCase);

        int clsImpIdx = 0;
        if (!clear)
        {
            // Add Package + BlueprintGeneratedClass imports for the target ChildActorClass
            var pkgImp = new Import("/Script/CoreUObject", "Package", new FPackageIndex(0), pkgPath, false, asset);
            asset.Imports.Add(pkgImp);
            int pkgImpIdx = -asset.Imports.Count;

            var clsImp = new Import("/Script/Engine", "BlueprintGeneratedClass", new FPackageIndex(pkgImpIdx), clsName, false, asset);
            asset.Imports.Add(clsImp);
            clsImpIdx = -asset.Imports.Count;
        }

        NormalExport? cac = null;
        foreach (var exp in asset.Exports)
        {
            if (exp is NormalExport ne && ne.ObjectName.Value.Value == compName)
            {
                cac = ne;
                break;
            }
        }
        if (cac == null) throw new InvalidOperationException($"{compName} not found");

        FPackageIndex? oldClassRef = null;
        foreach (var p in cac.Data)
        {
            if (p.Name.Value.Value == "ChildActorClass" && p is ObjectPropertyData oc)
            {
                if (!oc.Value.IsNull()) oldClassRef = oc.Value;
                oc.IsZero = clear;
                oc.Value = new FPackageIndex(clsImpIdx);
            }
            else if (p.Name.Value.Value == "ChildActorTemplate" && p is ObjectPropertyData ot)
            {
                ot.Value = new FPackageIndex(0);
            }
        }
        if (oldClassRef != null)
            cac.CreateBeforeSerializationDependencies.Remove(oldClassRef);
        if (!clear)
            cac.CreateBeforeSerializationDependencies.Add(new FPackageIndex(clsImpIdx));
        asset.Write(targetPath);
        Console.WriteLine(clear
            ? $"Cleared {compName}.ChildActorClass = None, ChildActorTemplate = None"
            : $"Set {compName}.ChildActorClass = {pkgPath}.{clsName} (Import {clsImpIdx}), ChildActorTemplate = None");
    }

    // ===========================================================================
    // ⛔ DO NOT USE. Kept only as a documented dead end — see the note below.
    //
    // This routes around the engine by minting a new component into a cooked
    // Blueprint: it appends an FObjectProperty to ClassExport.LoadedProperties,
    // fabricates a `ChildActor_GEN_VARIABLE` NormalExport, and injects a matching
    // SCS_Node. Every one of those three is a place to get the asset subtly wrong,
    // and UE 5.5's UClass::Serialize punishes all three:
    //
    //   * missing EDL dependency → FAsyncLoadingThread EXCEPTION_ACCESS_VIOLATION
    //     at SecondsSinceStart=0 (client dies on launch);
    //   * appending to LoadedProperties without refreshing
    //     Mappings.Schemas[className] via Usmap.GetSchemaFromStructExport → the
    //     Default__<Class> CDO serializes with the stale property count, so every
    //     subsequent pointer is off by one (RootScene→ChildActor, ...) — the build
    //     boots but the mesh is gone and only the child actor shows;
    //   * copying `Extras` from StaticMeshComponent (16-byte LODData) onto a
    //     0-byte component → corrupt tail bytes.
    //
    // Even with schema refresh + EDL + Extras all fixed, UClass::Serialize still
    // crashed FAsyncLoadingThread at boot. The working answer is to clone a vanilla
    // UE-cooked Blueprint that already declares both components and repoint the
    // existing properties (see SetStaticMesh / SetChildActorClass), rather than to
    // synthesize exports. Do not re-attempt this path for a new building.
    // ===========================================================================
    static void AddChildActorComponent(string targetPath, double x, double y, double z)
    {
        if (!Path.IsPathRooted(targetPath)) targetPath = Path.Combine(RootDir, targetPath);
        var asset = new UAsset(targetPath, EngineVersion.VER_UE5_5, Mappings);

        // Locate /Script/MotorTown package import
        int mtPkgIdx = 0;
        for (int i = 0; i < asset.Imports.Count; i++)
        {
            if (asset.Imports[i].ObjectName.Value.Value == "/Script/MotorTown" && asset.Imports[i].ClassName.Value.Value == "Package")
            {
                mtPkgIdx = -(i + 1);
                break;
            }
        }
        if (mtPkgIdx == 0) throw new InvalidOperationException("/Script/MotorTown package import not found");

        // Add MTServerSpawnedChildActorComponent Class + CDO imports
        var clsImport = new Import("/Script/CoreUObject", "Class", new FPackageIndex(mtPkgIdx), "MTServerSpawnedChildActorComponent", false, asset);
        asset.Imports.Add(clsImport);
        int clsImportIdx = -asset.Imports.Count;

        var cdoImport = new Import("/Script/MotorTown", "MTServerSpawnedChildActorComponent", new FPackageIndex(mtPkgIdx), "Default__MTServerSpawnedChildActorComponent", false, asset);
        asset.Imports.Add(cdoImport);
        int cdoImportIdx = -asset.Imports.Count;

        // Locate ClassExport, SimpleConstructionScript, and StaticMesh SCS_Node template
        int classExpIdx = -1, scsExpIdx = -1, tplScsNodeIdx = -1, tplCompIdx = -1;
        for (int i = 0; i < asset.Exports.Count; i++)
        {
            if (asset.Exports[i] is ClassExport) classExpIdx = i;
            else if (asset.Exports[i].ObjectName.Value.Value.StartsWith("SimpleConstructionScript")) scsExpIdx = i;
            else if (asset.Exports[i].ObjectName.Value.Value == "StaticMesh_GEN_VARIABLE") tplCompIdx = i;
        }
        if (tplCompIdx >= 0)
        {
            for (int i = 0; i < asset.Exports.Count; i++)
            {
                if (asset.Exports[i] is NormalExport ne && ne.ObjectName.Value.Value.StartsWith("SCS_Node"))
                {
                    if (ne.Data.Any(p => p.Name.Value.Value == "ComponentTemplate" && p is ObjectPropertyData op && op.Value.Index == tplCompIdx + 1))
                    {
                        tplScsNodeIdx = i;
                        break;
                    }
                }
            }
        }
        if (classExpIdx < 0 || scsExpIdx < 0 || tplScsNodeIdx < 0 || tplCompIdx < 0)
            throw new InvalidOperationException($"Missing required BP exports: class={classExpIdx}, scs={scsExpIdx}, scsNode={tplScsNodeIdx}, comp={tplCompIdx}");

        var classExp = (ClassExport)asset.Exports[classExpIdx];
        var scsExp = (NormalExport)asset.Exports[scsExpIdx];
        var tplComp = (NormalExport)asset.Exports[tplCompIdx];
        var tplScsNode = (NormalExport)asset.Exports[tplScsNodeIdx];

        // 1. Add ChildActor FObjectProperty to ClassExport.LoadedProperties (cloned from StaticMesh FObjectProperty)
        var tplFProp = classExp.LoadedProperties?.OfType<UAssetAPI.FieldTypes.FObjectProperty>()
            .FirstOrDefault(fp => fp.Name.Value.Value == "StaticMesh")
            ?? throw new InvalidOperationException("StaticMesh FObjectProperty not found on ClassExport");
        var newProp = new UAssetAPI.FieldTypes.FObjectProperty
        {
            SerializedType = FName.FromString(asset, "ObjectProperty"),
            Name = FName.FromString(asset, "ChildActor"),
            Flags = tplFProp.Flags,
            ArrayDim = tplFProp.ArrayDim,
            ElementSize = tplFProp.ElementSize,
            PropertyFlags = tplFProp.PropertyFlags,
            RepIndex = tplFProp.RepIndex,
            RepNotifyFunc = FName.FromString(asset, "None"),
            BlueprintReplicationCondition = tplFProp.BlueprintReplicationCondition,
            PropertyClass = new FPackageIndex(clsImportIdx),
        };
        var propsList = classExp.LoadedProperties!.ToList();
        propsList.Add(newProp);
        classExp.LoadedProperties = propsList.ToArray();

        // Refresh cached Usmap schema for this Blueprint class so Default__<Class> CDO serializes with the updated 3-property unversioned header!
        if (Mappings?.Schemas != null)
            Mappings.Schemas[classExp.ObjectName.Value.Value] = UAssetAPI.Unversioned.Usmap.GetSchemaFromStructExport(classExp, Mappings.AreFNamesCaseInsensitive);

        // 2. Add ChildActor_GEN_VARIABLE NormalExport (MTServerSpawnedChildActorComponent has 0-byte Extras, unlike StaticMeshComponent's 16-byte LODData!)
        var childComp = new NormalExport(asset, Array.Empty<byte>())
        {
            ObjectName = FName.FromString(asset, "ChildActor_GEN_VARIABLE"),
            ClassIndex = new FPackageIndex(clsImportIdx),
            SuperIndex = new FPackageIndex(0),
            TemplateIndex = new FPackageIndex(cdoImportIdx),
            OuterIndex = new FPackageIndex(classExpIdx + 1),
            ObjectFlags = tplComp.ObjectFlags,
            bForcedExport = tplComp.bForcedExport,
            bNotForClient = tplComp.bNotForClient,
            bNotForServer = tplComp.bNotForServer,
            bNotAlwaysLoadedForEditorGame = tplComp.bNotAlwaysLoadedForEditorGame,
            bIsAsset = false,
            GeneratePublicHash = tplComp.GeneratePublicHash,
            Data = new List<PropertyData>(),
        };
        if (x != 0.0 || y != 0.0 || z != 0.0)
        {
            childComp.Data.Add(new StructPropertyData(FName.FromString(asset, "RelativeLocation"), FName.FromString(asset, "Vector"))
            {
                PropertyTypeName = MakeTypeName(asset, new FString("StructProperty")),
                Value = new List<PropertyData>
                {
                    new VectorPropertyData(FName.FromString(asset, "RelativeLocation")) { Value = new FVector(x, y, z) }
                }
            });
        }
        // Copy Mobility=Static enum property from tplComp if present
        foreach (var p in tplComp.Data)
        {
            if (p.Name.Value.Value == "Mobility")
            {
                childComp.Data.Add((PropertyData)p.Clone());
                break;
            }
        }
        childComp.SerializationBeforeCreateDependencies.Add(new FPackageIndex(clsImportIdx));
        childComp.SerializationBeforeCreateDependencies.Add(new FPackageIndex(cdoImportIdx));
        childComp.SerializationBeforeSerializationDependencies.Add(new FPackageIndex(classExpIdx + 1));
        childComp.CreateBeforeCreateDependencies.Add(new FPackageIndex(classExpIdx + 1));
        asset.Exports.Add(childComp);
        int childCompExportIdx = asset.Exports.Count; // 1-based FPackageIndex

        // 3. Add SCS_Node_99 NormalExport cloned from StaticMesh's SCS_Node (0-byte Extras!)
        var newScsNode = new NormalExport(asset, Array.Empty<byte>())
        {
            ObjectName = FName.FromString(asset, "SCS_Node_99"),
            ClassIndex = new FPackageIndex(tplScsNode.ClassIndex.Index),
            SuperIndex = new FPackageIndex(0),
            TemplateIndex = new FPackageIndex(tplScsNode.TemplateIndex.Index),
            OuterIndex = new FPackageIndex(scsExpIdx + 1),
            ObjectFlags = tplScsNode.ObjectFlags,
            bForcedExport = tplScsNode.bForcedExport,
            bNotForClient = tplScsNode.bNotForClient,
            bNotForServer = tplScsNode.bNotForServer,
            bNotAlwaysLoadedForEditorGame = tplScsNode.bNotAlwaysLoadedForEditorGame,
            bIsAsset = false,
            GeneratePublicHash = tplScsNode.GeneratePublicHash,
            Data = new List<PropertyData>(),
        };
        foreach (var p in tplScsNode.Data)
        {
            var cp = (PropertyData)p.Clone();
            string pn = cp.Name.Value.Value;
            if (pn == "ComponentClass" && cp is ObjectPropertyData oc) oc.Value = new FPackageIndex(clsImportIdx);
            else if (pn == "ComponentTemplate" && cp is ObjectPropertyData ot) ot.Value = new FPackageIndex(childCompExportIdx);
            else if (pn == "InternalVariableName" && cp is NamePropertyData np) np.Value = FName.FromString(asset, "ChildActor");
            else if (pn == "VariableGuid" && cp is StructPropertyData sp && sp.Value.Count > 0 && sp.Value[0] is GuidPropertyData gp) gp.Value = Guid.NewGuid();
            newScsNode.Data.Add(cp);
        }
        foreach (var d in tplScsNode.SerializationBeforeCreateDependencies)
            newScsNode.SerializationBeforeCreateDependencies.Add(new FPackageIndex(d.Index));
        newScsNode.CreateBeforeSerializationDependencies.Add(new FPackageIndex(clsImportIdx));
        newScsNode.CreateBeforeSerializationDependencies.Add(new FPackageIndex(childCompExportIdx));
        newScsNode.CreateBeforeCreateDependencies.Add(new FPackageIndex(scsExpIdx + 1));
        asset.Exports.Add(newScsNode);
        int newScsNodeExportIdx = asset.Exports.Count; // 1-based FPackageIndex

        // 4. Register SCS_Node_4 in SimpleConstructionScript_0 (RootNodes + AllNodes + EDL deps)
        foreach (var p in scsExp.Data)
        {
            if ((p.Name.Value.Value == "RootNodes" || p.Name.Value.Value == "AllNodes") && p is ArrayPropertyData arr)
            {
                var list = arr.Value.ToList();
                var elem = new ObjectPropertyData(FName.FromString(asset, list.Count.ToString()))
                {
                    Value = new FPackageIndex(newScsNodeExportIdx)
                };
                list.Add(elem);
                arr.Value = list.ToArray();
            }
        }
        scsExp.CreateBeforeSerializationDependencies.Add(new FPackageIndex(newScsNodeExportIdx));
        classExp.SerializationBeforeSerializationDependencies.Add(new FPackageIndex(clsImportIdx));
        classExp.CreateBeforeSerializationDependencies.Add(new FPackageIndex(clsImportIdx));

        asset.Write(targetPath);
        Console.WriteLine($"Added MTServerSpawnedChildActorComponent (ChildActor_GEN_VARIABLE at ({x},{y},{z}), SCS_Node_4) to {targetPath}");
    }

    // DEBUG: Print MTVehicleColorSlot schema info
    static void DebugPrintSchema(string schemaName)
    {
        if (Mappings == null) return;
        if (Mappings.Schemas.TryGetValue(schemaName, out var schema))
        {
            Console.WriteLine($"DEBUG Schema {schemaName}: PropCount={schema.PropCount}, Properties.Count={schema.Properties.Count}");
        foreach (var kvp in schema.Properties)
        {
            Console.WriteLine($"  [{kvp.Key}] {kvp.Value.Name} (SchemaIndex={kvp.Value.SchemaIndex}, Type={kvp.Value.PropertyData?.Type})");
        }
        }
        else
        {
            Console.WriteLine($"DEBUG Schema {schemaName}: NOT FOUND");
        }
    }
}
