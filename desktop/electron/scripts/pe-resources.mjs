// Embeds the JARVIS icon + version info into JARVIS.exe (pure JS — no Wine/rcedit needed on Linux), and verifies.
//   node scripts/pe-resources.mjs set <exe> <icon.ico> <version>
//   node scripts/pe-resources.mjs check <exe> <icon.ico>   → prints icon sizes; exit 1 if the icon is not the JARVIS one
import fs from "node:fs";
import * as PE from "pe-library";
import * as ResEdit from "resedit";

const [cmd, exePath, icoPath, version] = process.argv.slice(2);
const load = (p) => {
  const exe = PE.NtExecutable.from(fs.readFileSync(p), { ignoreCert: true });
  return { exe, res: PE.NtExecutableResource.from(exe) };
};
const ico = ResEdit.Data.IconFile.from(fs.readFileSync(icoPath));
const want = ico.icons.map((i) => `${i.width || 256}x${i.height || 256}`).sort();

if (cmd === "set") {
  const { exe, res } = load(exePath);
  const groups = ResEdit.Resource.IconGroupEntry.fromEntries(res.entries);
  const target = groups[0] || { id: 1, lang: 1033 };
  ResEdit.Resource.IconGroupEntry.replaceIconsForResource(res.entries, target.id, target.lang, ico.icons.map((i) => i.data));
  const [vi] = ResEdit.Resource.VersionInfo.fromEntries(res.entries);
  const [a, b, c] = version.split(".").map(Number);
  vi.setFileVersion(a, b, c, 0, 1033);
  vi.setProductVersion(a, b, c, 0, 1033);
  vi.setStringValues({ lang: 1033, codepage: 1200 }, {
    ProductName: "RAMADAN J.A.R.V.I.S.", FileDescription: "RAMADAN J.A.R.V.I.S.", CompanyName: "Ramadan", InternalName: "JARVIS",
    OriginalFilename: "JARVIS.exe", LegalCopyright: "(c) 2026 Ramadan", FileVersion: version, ProductVersion: version,
  });
  vi.outputToResourceEntries(res.entries);
  res.outputResource(exe);
  fs.writeFileSync(exePath, Buffer.from(exe.generate()));
  console.log(`icon + version ${version} -> ${exePath}`);
} else if (cmd === "check") {
  const { res } = load(exePath);
  const groups = ResEdit.Resource.IconGroupEntry.fromEntries(res.entries);
  const g = groups[0];
  const got = g.icons.map((i) => `${i.width || 256}x${i.height || 256}`).sort();
  // compare actual pixel data of the first group's icons with the .ico file
  const iconData = new Map(res.entries.filter((e) => e.type === 3).map((e) => [e.id, Buffer.from(e.bin)]));
  const same = g.icons.every((i) => ico.icons.some((f) => Buffer.from(f.data.bin ?? f.data.generate()).equals(iconData.get(i.iconID))));
  const [vi] = ResEdit.Resource.VersionInfo.fromEntries(res.entries);
  const strings = vi ? vi.getStringValues({ lang: 1033, codepage: 1200 }) : {};
  console.log(JSON.stringify({ exe: exePath, icon_groups: groups.length, sizes: got, matches_jarvis_icon: same && got.join() === want.join(), product: strings.ProductName || null, version: strings.ProductVersion || null }));
  if (!(same && got.join() === want.join())) process.exit(1);
}
